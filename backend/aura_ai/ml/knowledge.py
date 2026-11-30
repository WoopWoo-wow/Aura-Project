"""What Miku knows about the trained models.

"Training" Miku here means grounding: we read the evidence your scripts already produce
(model_comparison.txt + the saved burnout_model.pkl) and pack it into miku_knowledge.json.
The persona puts that pack into every prompt, so her insights quote real numbers and are honest
about limits. No LLM weights are changed.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from .predictor import BurnoutPredictor

LABEL_RULES = [
    "Sleep under 5.5h adds 2 points, under 7h adds 1.",
    "Sleep quality 4 or lower adds 2 points, 6 or lower adds 1.",
    "Temperature 32C or more with sleep under 6.5h adds 1 (heat).",
    "Study over 6h or 3+ coffees adds 1 (workload).",
    "Score 4+ is High risk, 2 to 3 is Moderate, below 2 is Low.",
]

HONEST_NOTES = [
    "The risk label is built from these rules, so the models learn the rules, not real clinical burnout.",
    "The temperature column in training is simulated (random 26 to 35C); live temperature is used in the app.",
    "The Kaggle notebook found no strong direct relationship between the raw inputs and sleep quality.",
    "This is a study tool, not medical advice.",
]


@dataclass
class ModelKnowledge:
    deployed_model: str = "Random Forest (100 trees)"
    sklearn_version: Optional[str] = None
    classes: List[str] = field(default_factory=list)
    features: List[str] = field(default_factory=list)
    rows: Optional[int] = None
    class_counts: Dict[str, int] = field(default_factory=dict)
    cv_folds: Optional[int] = None
    cv_results: List[dict] = field(default_factory=list)
    best_model: Optional[str] = None
    test_accuracy: Optional[float] = None
    test_per_class: Dict[str, dict] = field(default_factory=dict)
    confusion_matrix: Dict[str, Dict[str, int]] = field(default_factory=dict)
    feature_importance: Dict[str, float] = field(default_factory=dict)
    label_rules: List[str] = field(default_factory=lambda: list(LABEL_RULES))
    honest_notes: List[str] = field(default_factory=lambda: list(HONEST_NOTES))

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "ModelKnowledge":
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**known)

    def to_prompt(self) -> str:
        """Compact text block that goes into the LLM system prompts."""
        lines = [f"Deployed model: {self.deployed_model}."]
        if self.rows:
            counts = ", ".join(f"{k}={v}" for k, v in self.class_counts.items())
            lines.append(f"Trained on {self.rows} student rows ({counts}).")
        if self.cv_results:
            lines.append(f"{self.cv_folds}-fold cross-validation (macro F1):")
            for r in self.cv_results:
                lines.append(f"  - {r['model']}: accuracy {r['accuracy']:.2f}, F1 {r['f1']:.2f}")
        if self.test_accuracy is not None:
            lines.append(f"Held-out test accuracy: {self.test_accuracy:.2f}.")
            for label, m in self.test_per_class.items():
                lines.append(f"  - {label}: precision {m['precision']:.2f}, recall {m['recall']:.2f}")
        if self.feature_importance:
            top = ", ".join(f"{k} {v:.2f}" for k, v in list(self.feature_importance.items())[:6])
            lines.append(f"Feature importance: {top}.")
        lines.append("How the risk label is made: " + " ".join(self.label_rules))
        lines.append("Honest limits: " + " ".join(self.honest_notes))
        return "\n".join(lines)


class ComparisonReportParser:
    """Reads the text file written by compare_models.py."""

    CV_ROW = re.compile(r"^(?P<name>.+?)\s+(?P<acc>\d\.\d+)\s+(?P<prec>\d\.\d+)\s+(?P<rec>\d\.\d+)\s+(?P<f1>\d\.\d+)\s*$")
    CONF_ROW = re.compile(r"^(Low|Moderate|High)\s+(\d+)\s+(\d+)\s+(\d+)\s*$")
    CLASS_ROW = re.compile(r"^\s*(Low|Moderate|High)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+(\d+)\s*$")
    IMPORTANCE_ROW = re.compile(r"^\s{2}(\w+)\s+(\d\.\d+)\s*$")
    LABELS = ["Low", "Moderate", "High"]

    def parse(self, text: str) -> ModelKnowledge:
        k = ModelKnowledge()
        in_importance = False
        for raw in text.splitlines():
            line = raw.rstrip()
            if m := re.match(r"^Class counts:\s*(.+)$", line):
                k.class_counts = {a: int(b) for a, b in re.findall(r"(\w+)=(\d+)", m.group(1))}
            elif m := re.match(r"^Rows:\s*(\d+)", line):
                k.rows = int(m.group(1))
            elif m := re.match(r"^(\d+)-fold cross-validation", line):
                k.cv_folds = int(m.group(1))
            elif m := re.match(r"^Best model by F1:\s*(.+)$", line):
                k.best_model = m.group(1).strip()
            elif line.startswith("Random Forest feature importance"):
                in_importance = True
            elif in_importance and (m := self.IMPORTANCE_ROW.match(line)):
                k.feature_importance[m.group(1)] = float(m.group(2))
            elif m := self.CONF_ROW.match(line):
                row = dict(zip(self.LABELS, map(int, m.groups()[1:])))
                k.confusion_matrix[m.group(1)] = row
            elif m := self.CLASS_ROW.match(line):
                k.test_per_class[m.group(1)] = {
                    "precision": float(m.group(2)), "recall": float(m.group(3)),
                    "f1": float(m.group(4)), "support": int(m.group(5)),
                }
            elif m := re.match(r"^\s*accuracy\s+([\d.]+)\s+(\d+)\s*$", line):
                k.test_accuracy = float(m.group(1))
            elif (m := self.CV_ROW.match(line)) and not line.startswith(("Precision", "Model")):
                k.cv_results.append({
                    "model": m.group("name").strip(),
                    "accuracy": float(m.group("acc")), "precision": float(m.group("prec")),
                    "recall": float(m.group("rec")), "f1": float(m.group("f1")),
                })
        return k


class PersonaKnowledgeBuilder:
    """Builds, saves and loads miku_knowledge.json. Run it again after you retrain."""

    def __init__(self, predictor: BurnoutPredictor, comparison_path: Path, knowledge_path: Path):
        self.predictor = predictor
        self.comparison_path = Path(comparison_path)
        self.knowledge_path = Path(knowledge_path)
        self.parser = ComparisonReportParser()

    def build(self) -> ModelKnowledge:
        if self.comparison_path.exists():
            k = self.parser.parse(self.comparison_path.read_text(encoding="utf-8"))
        else:
            k = ModelKnowledge()
            k.honest_notes.append("model_comparison.txt was not found, so no scores are available.")
        try:
            meta = self.predictor.metadata()
            k.sklearn_version = meta["sklearn_version_trained"]
            k.classes = meta["classes"]
            k.features = meta["features"]
            # live importances from the actual deployed .pkl beat the text file
            k.feature_importance = self.predictor.feature_importance()
        except FileNotFoundError:
            k.honest_notes.append("burnout_model.pkl was not found, so live importances are missing.")
        return k

    def save(self, k: ModelKnowledge) -> Path:
        self.knowledge_path.write_text(json.dumps(k.to_dict(), indent=2), encoding="utf-8")
        return self.knowledge_path

    def load(self) -> Optional[ModelKnowledge]:
        if not self.knowledge_path.exists():
            return None
        return ModelKnowledge.from_dict(json.loads(self.knowledge_path.read_text(encoding="utf-8")))

    def load_or_build(self) -> ModelKnowledge:
        return self.load() or self.build()
