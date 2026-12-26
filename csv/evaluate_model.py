"""Evaluate the checked-in model artifact on the deterministic training holdout.

Run from any directory with the project Python dependencies installed:
    python csv/evaluate_model.py

This measures agreement with the project's rule-generated labels, not real-world
burnout prediction accuracy.
"""
from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
from sklearn.model_selection import train_test_split

ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = Path(__file__).with_name("student_sleep_patterns.csv")
MODEL_PATH = ROOT / "backend" / "burnout_model.pkl"
FEATURES = [
    "Sleep_Duration",
    "Study_Hours",
    "Screen_Time",
    "Caffeine_Intake",
    "Sleep_Quality",
]
LABELS = ["Low", "Moderate", "High"]


def calculate_risk(row: pd.Series) -> int:
    score = 0
    if row["Sleep_Duration"] < 5.5:
        score += 2
    elif row["Sleep_Duration"] < 7.0:
        score += 1

    if row["Sleep_Quality"] <= 4:
        score += 2
    elif row["Sleep_Quality"] <= 6:
        score += 1

    if row["Temperature_C"] >= 32.0 and row["Sleep_Duration"] < 6.5:
        score += 1

    if row["Study_Hours"] > 6.0 or row["Caffeine_Intake"] >= 3:
        score += 1

    return 2 if score >= 4 else 1 if score >= 2 else 0


def evaluate() -> dict:
    data = pd.read_csv(DATA_PATH)[FEATURES].copy()
    data["Temperature_C"] = np.round(
        np.random.RandomState(42).uniform(26.0, 35.0, size=len(data)), 1
    )
    target = data.apply(calculate_risk, axis=1)
    features = data[FEATURES + ["Temperature_C"]]
    _, X_test, _, y_test = train_test_split(
        features, target, test_size=0.2, random_state=42
    )

    model = joblib.load(MODEL_PATH)
    predictions = model.predict(X_test)
    report = classification_report(
        y_test,
        predictions,
        labels=[0, 1, 2],
        target_names=LABELS,
        zero_division=0,
        output_dict=True,
    )
    return {
        "artifact": str(MODEL_PATH.relative_to(ROOT)),
        "rows": len(data),
        "holdout_rows": len(y_test),
        "holdout": {"test_size": 0.2, "random_state": 42, "stratified": False},
        "model": {
            "type": type(model).__name__,
            "n_estimators": getattr(model, "n_estimators", None),
            "class_weight": getattr(model, "class_weight", None),
            "features": list(getattr(model, "feature_names_in_", features.columns)),
        },
        "metrics": {
            "accuracy": round(float(accuracy_score(y_test, predictions)), 4),
            "macro_f1": round(float(f1_score(y_test, predictions, average="macro")), 4),
            "high_risk_recall": round(float(report["High"]["recall"]), 4),
            "per_class": {
                label: {
                    metric: round(float(report[label][metric]), 4)
                    for metric in ("precision", "recall", "f1-score", "support")
                }
                for label in LABELS
            },
            "confusion_matrix": confusion_matrix(
                y_test, predictions, labels=[0, 1, 2]
            ).tolist(),
        },
        "interpretation": (
            "Scores measure agreement with rule-generated labels from the same "
            "input features; they are not evidence of real-world burnout accuracy."
        ),
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
