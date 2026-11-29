"""Retrain the burnout model with a STRATIFIED split, and save it next to a metadata file.

    python train_model_v2.py

Your original train_model.py is untouched. This writes NEW files:
    burnout_model_v2.pkl        the model
    burnout_model_v2.meta.json  feature order, classes, scikit-learn version, training ranges, scores

To use it, add to backend/.env:   BURNOUT_MODEL_PATH=burnout_model_v2.pkl
then run:  python train_persona.py   (so Miku learns the new numbers)

What is different from train_model.py:
  - stratified split: Low / Moderate / High appear in the same proportions in train and test
  - the label comes from RiskExplainer (the same rules Miku explains with), so there is ONE copy of the rules
  - scores are printed next to a baseline and saved, so the numbers in your defense match the saved model
Same data, same features, same Random Forest (100 trees, random_state=42).
"""
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import train_test_split

from aura_ai.config import BACKEND_DIR
from aura_ai.ml.predictor import FEATURE_ORDER, RISK_LABELS, TRAIN_RANGES, CheckinData, RiskExplainer

CSV_CANDIDATES = [BACKEND_DIR / "student_sleep_patterns.csv", BACKEND_DIR.parent / "csv" / "student_sleep_patterns.csv"]
OUT_MODEL = BACKEND_DIR / "burnout_model_v2.pkl"
OUT_META = BACKEND_DIR / "burnout_model_v2.meta.json"


def load_data() -> pd.DataFrame:
    csv = next((c for c in CSV_CANDIDATES if c.exists()), None)
    if csv is None:
        raise SystemExit("student_sleep_patterns.csv not found in backend/ or ../csv/")
    df = pd.read_csv(csv)
    data = df[["Sleep_Duration", "Study_Hours", "Screen_Time", "Caffeine_Intake", "Sleep_Quality"]].copy()
    np.random.seed(42)  # same simulated temperature as train_model.py
    data["Temperature_C"] = np.round(np.random.uniform(26.0, 35.0, size=len(data)), 1)
    return data


def label(row: pd.Series) -> int:
    explainer = RiskExplainer()
    score, _ = explainer.explain(CheckinData(
        row["Sleep_Duration"], row["Study_Hours"], row["Screen_Time"],
        row["Caffeine_Intake"], row["Sleep_Quality"], row["Temperature_C"]))
    return explainer.level_from_score(score)


def main() -> None:
    data = load_data()
    data["Burnout_Risk"] = data.apply(label, axis=1)
    X, y = data[FEATURE_ORDER], data["Burnout_Risk"]
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)

    base = DummyClassifier(strategy="most_frequent").fit(X_tr, y_tr)
    model = RandomForestClassifier(n_estimators=100, random_state=42).fit(X_tr, y_tr)
    pred = model.predict(X_te)
    scores = {
        "baseline_accuracy": round(accuracy_score(y_te, base.predict(X_te)), 3),
        "test_accuracy": round(accuracy_score(y_te, pred), 3),
        "test_macro_f1": round(f1_score(y_te, pred, average="macro"), 3),
        "test_rows": int(len(y_te)),
    }
    joblib.dump(model, OUT_MODEL)
    OUT_META.write_text(json.dumps({
        "features": FEATURE_ORDER,
        "classes": [RISK_LABELS[int(c)] for c in model.classes_],
        "class_counts": {RISK_LABELS[int(k)]: int(v) for k, v in y.value_counts().sort_index().items()},
        "sklearn_version": sklearn.__version__,
        "train_ranges": {k: list(v) for k, v in TRAIN_RANGES.items()},
        "split": "80/20 stratified, random_state=42",
        "scores": scores,
        "limitation": "Labels come from rules on the same inputs and temperature is simulated, so these "
                      "scores show how well the model learns the rules, not real-world burnout.",
    }, indent=2), encoding="utf-8")

    print(f"Classes: {dict(y.value_counts().sort_index())}")
    print(f"Baseline accuracy : {scores['baseline_accuracy']:.3f}")
    print(f"Test accuracy     : {scores['test_accuracy']:.3f}   macro F1: {scores['test_macro_f1']:.3f}")
    print(f"Saved {OUT_MODEL.name} and {OUT_META.name} (scikit-learn {sklearn.__version__})")


if __name__ == "__main__":
    main()
