from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import recall_score, accuracy_score
from train_model_v2 import load_data, label, FEATURE_ORDER

data = load_data()
data["Burnout_Risk"] = data.apply(label, axis=1)
X, y = data[FEATURE_ORDER], data["Burnout_Risk"]
X_tr, X_te, y_tr, y_te = train_test_split(
    X, y, test_size=0.2, random_state=42, stratify=y)

for name, cw in [("baseline", None), ("balanced", "balanced")]:
    m = RandomForestClassifier(n_estimators=100, random_state=42,
                               class_weight=cw).fit(X_tr, y_tr)
    p = m.predict(X_te)
    print(name, "accuracy", round(accuracy_score(y_te, p), 3),
          "recall [Low, Mod, High]", recall_score(y_te, p, average=None).round(2))