"""Teach Miku about your trained models. Run after train_model.py and compare_models.py:

    python train_persona.py

Reads model_comparison.txt and burnout_model.pkl, then writes miku_knowledge.json.
This is grounding, not fine-tuning: Miku quotes these facts in her insights.
"""
import json

from aura_ai.config import AISettings
from aura_ai.factory import make_knowledge_builder


def main() -> None:
    settings = AISettings.from_env()
    builder = make_knowledge_builder(settings)
    knowledge = builder.build()
    path = builder.save(knowledge)
    print(f"Saved Miku's model knowledge to {path}\n")
    print(knowledge.to_prompt())
    print("\n(full JSON saved; restart the API so Miku reloads it)")
    if not knowledge.cv_results:
        print("\nWARNING: no cross-validation scores found. Run compare_models.py first.")
    if not settings.gemini_api_key:
        print("NOTE: GEMINI_API_KEY is not set yet.")
    print(json.dumps({"deployed": knowledge.deployed_model, "sklearn": knowledge.sklearn_version}))


if __name__ == "__main__":
    main()
