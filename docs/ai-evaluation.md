# AI Evaluation: Burnout Risk Model

## 1. Results (5-fold cross-validation, macro F1)
| Model | F1 |
|---|---|
| Random Forest (chosen) | 0.91 |
| Decision Tree | 0.91 |
| Logistic Regression | 0.81 |
| Baseline (most frequent class) | 0.23 |

Random Forest and Decision Tree tied. We chose Random Forest because it gives class probabilities and is usually more stable.

## 2. Improvement: High-risk recall
| | Accuracy | High-risk recall |
|---|---|---|
| Before | 0.85 | 0.74 |
| With class_weight="balanced" | 0.88 | 0.77 |

Missing a High-risk day is the costliest error, so recall on that class is our target metric.

Top features: sleep duration (0.44), sleep quality (0.29).

## 3. Errors and limitations

**Main error:** In the baseline test split, 8 of 31 High-risk days were predicted as Moderate (High recall 0.74). Class weighting reduced this (0.77), but the model still misses some High days.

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