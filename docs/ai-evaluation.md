# AI Evaluation: Burnout Risk Model

## 1. Model comparison (exploratory 5-fold cross-validation)
| Model | F1 |
|---|---|
| Random Forest (chosen) | 0.91 |
| Decision Tree | 0.91 |
| Logistic Regression | 0.81 |
| Baseline (most frequent class) | 0.23 |

These are results from the exploratory comparison in `csv/compare_models.py`; the Random
Forest and Decision Tree tied. The Random Forest was selected because it provides class
probabilities. These comparison results are not the evaluation of the deployed artifact.

## 2. Deployed artifact evaluation

The checked-in artifact is a 100-tree `RandomForestClassifier` with `class_weight=None`.
The earlier “balanced class weight” figures (accuracy 0.88, High recall 0.77) describe a
separate experiment and are not attributed to the deployed artifact.

Current artifact, deterministic 100-row holdout: accuracy **0.88**, macro F1 **0.875**, and
High-risk recall **0.8684**. The confusion matrix (actual rows, predicted columns; Low,
Moderate, High) is `[[14, 4, 0], [1, 41, 2], [0, 5, 33]]`.

Reproduce the current artifact's deterministic, non-stratified 20% holdout metrics from the
repository root:

```powershell
python csv\evaluate_model.py
```

This loads `backend/burnout_model.pkl`, recreates the data preparation and rule-generated
labels from `csv/train_model.py`, and reports accuracy, macro F1, per-class precision/recall,
High-risk recall, and the confusion matrix. Re-run it whenever the dataset, label rules, or
model artifact changes. The numbers measure how well this model reproduces the project's
labels; they do not measure real-world burnout prediction.

The comparison script's all-data Random Forest feature importance was sleep duration (0.44)
and sleep quality (0.29). Treat this as exploratory global importance, not a causal
explanation for an individual prediction.

## 3. Errors and limitations

**Current artifact errors:** On the documented holdout, 5 of 38 High-risk examples were
predicted Moderate and 4 of 18 Low examples were predicted Moderate. The separate
class-weight experiment is not the checked-in artifact.

**Limitations (stated honestly):**
- The dataset (500 rows of student sleep data) has no real burnout column. The risk label comes from rules in `train_model.py`, so the model learns those rules, not real burnout.
- The temperature in the training data is simulated.
- We tested a sleep-quality predictor and rejected it. It had a negative R2, because the dataset columns are unrelated to each other.
- The demo account data is synthetic.
- The risk level and Miku's advice are not medical advice. The project supports SDG 3 (good health and well-being), but it is not a clinical tool.

## 4. Miku (language AI) behaviour and checks

**What Miku does:** She does not predict anything herself. The Random Forest produces the outcome (risk, outlook, insights), and Miku summarizes it and gives recommendations in her tsundere voice. She works from the logged-in user's data passed by the backend and never queries the database directly.

**Checks we ran:**
- Her replies used the user's name, sleep target, sleep debt and the forecast heat, matching the model's outcome.
- The current personalized-analysis route tries Gemini, then OpenAI, then loopback Ollama.
  If all providers fail, the API reports an error rather than generating a scripted response.
- Automated tests cover degraded responses when the selected provider fails and the fallback
  providers are unavailable.
- AI calls are rate limited to 20 per user per minute.
- The Gemini key is stored only in the backend `.env`.

**Limitations:** Gemini is an online service, so replies can be slow or unavailable. Her advice is general wellness guidance, not medical advice.