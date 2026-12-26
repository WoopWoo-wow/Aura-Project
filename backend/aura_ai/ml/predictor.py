"""OOP wrapper around burnout_model.pkl.

It does the same thing as run_model() + explain_risk() in main.py, but as classes and without
importing main.py (which needs DATABASE_URL at import time). The label rules are mirrored from
train_model.py, so keep them in sync if you ever change the rules there.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import joblib
import pandas as pd

# Same column order as train_model.py: features + ["Temperature_C"]
FEATURE_ORDER = [
    "Sleep_Duration", "Study_Hours", "Screen_Time", "Caffeine_Intake", "Sleep_Quality", "Temperature_C",
]
RISK_LABELS = {0: "Low", 1: "Moderate", 2: "High"}

# Min/max seen in student_sleep_patterns.csv (temperature is the simulated 26-35 range).
# Inputs outside these ranges are things the forest has never seen.
TRAIN_RANGES: Dict[str, Tuple[float, float]] = {
    "Sleep_Duration": (4.0, 9.0),
    "Study_Hours": (0.1, 12.0),
    "Screen_Time": (1.0, 4.0),
    "Caffeine_Intake": (0, 5),
    "Sleep_Quality": (1, 10),
    "Temperature_C": (26.0, 35.0),
}


@dataclass(frozen=True)
class CheckinData:
    sleep_duration: float
    study_hours: float
    screen_time: float
    caffeine_intake: int
    sleep_quality: int
    temperature_c: float

    def as_row(self) -> Dict[str, float]:
        return {
            "Sleep_Duration": self.sleep_duration,
            "Study_Hours": self.study_hours,
            "Screen_Time": self.screen_time,
            "Caffeine_Intake": self.caffeine_intake,
            "Sleep_Quality": self.sleep_quality,
            "Temperature_C": self.temperature_c,
        }

    def to_frame(self) -> pd.DataFrame:
        return pd.DataFrame([self.as_row()])[FEATURE_ORDER]


@dataclass(frozen=True)
class Reason:
    factor: str
    detail: str
    points: int


class RiskExplainer:
    """Plain-language reasons. Mirrors the label rules in train_model.py."""

    def explain(self, d: CheckinData) -> Tuple[int, List[Reason]]:
        reasons: List[Reason] = []
        if d.sleep_duration < 5.5:
            reasons.append(Reason("Sleep duration", f"{d.sleep_duration}h is under 5.5h", 2))
        elif d.sleep_duration < 7.0:
            reasons.append(Reason("Sleep duration", f"{d.sleep_duration}h is under 7h", 1))

        if d.sleep_quality <= 4:
            reasons.append(Reason("Sleep quality", f"{d.sleep_quality}/10 is 4 or lower", 2))
        elif d.sleep_quality <= 6:
            reasons.append(Reason("Sleep quality", f"{d.sleep_quality}/10 is 6 or lower", 1))

        if d.temperature_c >= 32.0 and d.sleep_duration < 6.5:
            reasons.append(Reason("Heat", f"{d.temperature_c} C with short sleep", 1))

        load = []
        if d.study_hours > 6.0:
            load.append(f"{d.study_hours}h of study")
        if d.caffeine_intake >= 3:
            load.append(f"{d.caffeine_intake} cups of coffee")
        if load:
            reasons.append(Reason("Workload", " and ".join(load), 1))

        return sum(r.points for r in reasons), reasons

    @staticmethod
    def level_from_score(score: int) -> int:
        return 2 if score >= 4 else 1 if score >= 2 else 0


@dataclass
class RiskPrediction:
    level: int
    label: str
    probabilities: Dict[str, float]
    rule_score: int
    rule_level: int
    reasons: List[Reason] = field(default_factory=list)
    range_warnings: List[str] = field(default_factory=list)

    @property
    def model_agrees_with_rules(self) -> bool:
        return self.level == self.rule_level

    def to_dict(self) -> dict:
        d = asdict(self)
        d["model_agrees_with_rules"] = self.model_agrees_with_rules
        return d


class BurnoutPredictor:
    """Loads the Random Forest once and turns a CheckinData into a RiskPrediction."""

    def __init__(self, model_path: Path, explainer: Optional[RiskExplainer] = None):
        self.model_path = Path(model_path)
        self.explainer = explainer or RiskExplainer()
        self._model = None

    @property
    def model(self):
        if self._model is None:
            if not self.model_path.exists():
                raise FileNotFoundError(f"burnout model not found at {self.model_path}")
            self._model = joblib.load(self.model_path)
        return self._model

    def range_warnings(self, d: CheckinData) -> List[str]:
        warnings = []
        for col, value in d.as_row().items():
            low, high = TRAIN_RANGES[col]
            if value < low or value > high:
                warnings.append(f"{col}={value} is outside the training range {low} to {high}")
        return warnings

    def predict(self, d: CheckinData) -> RiskPrediction:
        frame = d.to_frame()
        level = int(self.model.predict(frame)[0])
        probs = dict(zip(self.model.classes_, self.model.predict_proba(frame)[0]))
        score, reasons = self.explainer.explain(d)
        return RiskPrediction(
            level=level,
            label=RISK_LABELS[level],
            probabilities={RISK_LABELS[int(k)]: round(float(v), 2) for k, v in probs.items()},
            rule_score=score,
            rule_level=self.explainer.level_from_score(score),
            reasons=reasons,
            range_warnings=self.range_warnings(d),
        )

    def feature_importance(self) -> Dict[str, float]:
        names = list(getattr(self.model, "feature_names_in_", FEATURE_ORDER))
        pairs = sorted(zip(names, self.model.feature_importances_), key=lambda t: -t[1])
        return {n: round(float(v), 3) for n, v in pairs}

    def metadata(self) -> dict:
        m = self.model
        state = m.__getstate__() if hasattr(m, "__getstate__") else {}
        return {
            "type": type(m).__name__,
            "n_estimators": getattr(m, "n_estimators", None),
            "class_weight": getattr(m, "class_weight", None),
            "classes": [RISK_LABELS[int(c)] for c in m.classes_],
            "features": list(getattr(m, "feature_names_in_", FEATURE_ORDER)),
            "sklearn_version_trained": state.get("_sklearn_version"),
        }
