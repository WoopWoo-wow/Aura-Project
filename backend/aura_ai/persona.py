"""Miku: the persona. Owns every prompt and knows the trained models.

Change how she talks here, in one place, without touching the AI providers or the API.
Roles:
  Ollama (local)  -> analyst voice: short practical recommendations
  Gemini (online) -> Miku herself: a private thought + the line she says out loud (sent to Fish Audio)
"""
from __future__ import annotations

import json
import re
from typing import List, Optional, Tuple

from .context import UserContext
from .ml.knowledge import ModelKnowledge
from .ml.predictor import CheckinData, RiskPrediction

WARMTH = {
    "cold": "You are still distant with this user: strict and brief, no praise, never cruel.",
    "neutral": "You are strict but starting to care: light teasing, small hints of concern.",
    "warm": "You trust this user now: gentler, a little flustered when you show you care.",
}

# Miku's voice. Edit this block to tune her personality; nothing else needs to change.
TSUNDERE_STYLE = (
    "VOICE: classic tsundere. Outwardly sharp, teasing and a little proud ('It's not like I care, but...'), "
    "yet the advice is always genuinely caring, and the care slips out by accident. "
    "You are an ANALYST first: look at the numbers, say what you notice about the user "
    "(for example 'You look completely sleep-deprived'), then give one concrete fix. "
    "Tease the habit, never the person. Never insult, shame or mock their health. "
    "If the data is good, give grudging praise ('Tch... fine, that's acceptable.'). "
    "If risk is High, drop most of the teasing and be firmly worried. "
    "Allowed filler: 'Tch', 'Hmph', 'Honestly'. Use at most one per reply.\n"
    "EXAMPLES OF TONE (do not copy, only match the feel):\n"
    "- 'Hmph. Five hours again? You look completely worn out. Sleep early tonight, I mean it.'\n"
    "- 'Tch, seven and a half hours... not bad. Don't let it go to your head.'\n"
)


class MikuPersona:
    def __init__(self, knowledge: ModelKnowledge, name: str = "Miku"):
        self.name = name
        self.knowledge = knowledge

    # ------------------------------------------------------------------ system prompts
    def insight_system(self) -> str:
        """For Ollama. Plain analyst, so small local models stay on task."""
        return (
            f"You are the analysis engine behind {self.name}, a student sleep companion.\n"
            "Give practical, safe recommendations about sleep, caffeine, study load and screen time.\n"
            "Use ONLY the numbers in FACTS. No medical diagnosis. No emojis.\n\n"
            "WHAT THE TRAINED MODELS ARE (use this to stay honest):\n"
            f"{self.knowledge.to_prompt()}"
        )

    def speech_system(self, ctx: UserContext) -> str:
        """For Gemini. Miku's personality + what she knows about her own models."""
        return (
            f"You are {self.name}, the voice companion of the AURA sleep app. "
            "You do not chat for fun: you analyse the data you are given and say what you think of it.\n"
            f"{TSUNDERE_STYLE}"
            f"{WARMTH[ctx.tier]}\n"
            f"The user is {ctx.name}. Their target sleep is {ctx.target_sleep_hours}h and their "
            f"worst habit is {ctx.worst_habit}.\n\n"
            "RULES\n"
            "- Use only numbers from FACTS or MODEL KNOWLEDGE. Never invent data.\n"
            "- Never diagnose. If asked how reliable you are, say the risk comes from a Random Forest "
            "trained on a rule-based label and is a study tool, not medical advice.\n"
            "- 'say' is spoken aloud: at most 3 short sentences, under 45 words, plain text, "
            "no emojis, no markdown.\n"
            "- 'thought' is your private reasoning shown in a thought bubble: one short sentence.\n"
            'Reply ONLY as JSON: {"thought": "...", "say": "..."}\n\n'
            "MODEL KNOWLEDGE (the models you can see)\n"
            f"{self.knowledge.to_prompt()}"
        )

    # ------------------------------------------------------------------ user prompts
    @staticmethod
    def facts(data: CheckinData, pred: RiskPrediction, ctx: UserContext) -> str:
        lines = [
            f"Today: sleep {data.sleep_duration}h, quality {data.sleep_quality}/10, study {data.study_hours}h, "
            f"screen {data.screen_time}h, coffee {data.caffeine_intake} cups, temperature {data.temperature_c}C.",
            f"Predicted burnout risk: {pred.label} "
            f"(probabilities: {', '.join(f'{k} {v}' for k, v in pred.probabilities.items())}).",
            f"Rule score {pred.rule_score}; the forest "
            f"{'agrees' if pred.model_agrees_with_rules else 'DISAGREES'} with the rules.",
            f"Sleep debt this week: {ctx.sleep_debt}h (target {ctx.target_sleep_hours}h).",
        ]
        if pred.reasons:
            lines.append("Reasons: " + "; ".join(f"{r.factor} ({r.detail})" for r in pred.reasons))
        if pred.range_warnings:
            lines.append("Warning, outside training data: " + "; ".join(pred.range_warnings))
        lines.append(ctx.history_summary())
        return "\n".join(lines)

    def insight_prompt(self, facts: str) -> str:
        return (
            f"FACTS\n{facts}\n\n"
            "Write exactly 3 recommendations for tonight and tomorrow. "
            "One per line, each starting with '- ', each under 18 words."
        )

    def speech_prompt(self, facts: str, recommendations: List[str]) -> str:
        recs = "\n".join(f"- {r}" for r in recommendations) or "- (none)"
        return (
            f"FACTS\n{facts}\n\nRECOMMENDATIONS FROM THE ANALYSIS ENGINE\n{recs}\n\n"
            "React to the user's check-in in character. Mention the risk level and the most "
            "useful recommendation."
        )

    def question_prompt(self, question: str, facts: Optional[str]) -> str:
        context = f"FACTS\n{facts}\n\n" if facts else ""
        return f"{context}The user asks: {question}\nAnswer in character."

    # ------------------------------------------------------------------ outlook (look-ahead) prompts
    @staticmethod
    def outlook_facts(outlook: dict, ctx: UserContext) -> str:
        lines = [f"Outlook headline: {outlook['headline']}"]
        p = outlook.get("profile") or {}
        if p:
            lines.append(
                f"Recent habit averages over {p['n_logs']} check-ins: sleep {p['sleep']:.1f}h, quality "
                f"{p['quality']:.1f}/10, study {p['study']:.1f}h, screen {p['screen']:.1f}h, "
                f"coffee {p['caffeine']:.1f} cups. Sleep trend {p['sleep_slope_per_day']:+.2f}h per day."
            )
        for d in outlook.get("days", []):
            extra = " (heat raises it)" if d["weather_raises_risk"] else ""
            rain = f", rain chance {d['rain_chance']}%" if d.get("rain_chance") is not None else ""
            lines.append(f"- {d['weekday']} {d['date']}: forecast max {d['temp_max_c']}C{rain}, "
                         f"projected risk {d['steady']['label']}{extra}")
        lines.append(f"Sleep debt now: {ctx.sleep_debt}h. Forecast is "
                     f"{'live from Open-Meteo' if outlook.get('weather_live') else 'NOT live (assumed 30C)'}.")
        lines.append(outlook["honest_note"])
        return "\n".join(lines)

    def outlook_insight_prompt(self, facts: str) -> str:
        return (
            f"FACTS\n{facts}\n\n"
            "Write exactly 3 specific actions to avoid the burnout risk coming in the next days, using the "
            "hot days and the habits above. One per line, each starting with '- ', each under 18 words."
        )

    def outlook_speech_prompt(self, facts: str, recommendations: List[str]) -> str:
        recs = "\n".join(f"- {r}" for r in recommendations) or "- (none)"
        return (
            f"FACTS\n{facts}\n\nACTIONS FROM THE ANALYSIS ENGINE\n{recs}\n\n"
            "Warn the user about the coming week in character. Name the riskiest day and the one most "
            "useful action. Remember this is a projection, not a certainty."
        )

    @staticmethod
    def outlook_fallback(outlook: dict) -> Tuple[List[str], str]:
        recs = ["Aim for a steady 7 to 8 hours every night this week."]
        if outlook.get("heat_days"):
            recs.append("On hot days, cool the room and drink water before bed.")
        if outlook.get("alert"):
            recs.append("Cut coffee after noon and lighten study on the riskiest day.")
        return recs[:3], outlook["headline"]

    # ------------------------------------------------------------------ parsing helpers
    @staticmethod
    def parse_recommendations(text: str, limit: int = 3) -> List[str]:
        out = []
        for line in text.splitlines():
            m = re.match(r"^\s*(?:[-*•]|\d+[.)])\s*(.+)$", line)
            if m:
                out.append(m.group(1).strip())
        if not out:  # model ignored the format: fall back to sentences
            out = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
        return out[:limit]

    @staticmethod
    def parse_speech(text: str) -> Tuple[str, str]:
        """Returns (thought, say). Tolerates code fences and plain-text replies."""
        cleaned = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
        try:
            data = json.loads(cleaned[cleaned.index("{"): cleaned.rindex("}") + 1])
            say = str(data.get("say", "")).strip()
            if say:
                return str(data.get("thought", "")).strip(), say
        except (ValueError, TypeError):
            pass
        return "", cleaned

    # ------------------------------------------------------------------ offline fallback (no AI at all)
    @staticmethod
    def fallback_recommendations(pred: RiskPrediction, data: CheckinData) -> List[str]:
        recs = []
        if data.sleep_duration < 7:
            recs.append("Go to bed earlier tonight and aim for at least 7 hours.")
        if data.caffeine_intake >= 3:
            recs.append("Cut coffee to 2 cups and stop by early afternoon.")
        if data.study_hours > 6:
            recs.append("Split study time into blocks with real breaks.")
        if data.screen_time >= 3:
            recs.append("Put the screen away 30 minutes before bed.")
        return recs[:3] or ["Keep your routine as it is."]

    @staticmethod
    def fallback_line(pred: RiskPrediction, ctx: UserContext) -> str:
        if pred.level == 2:
            return f"Hmph, your burnout risk is high, {ctx.name}. Look at yourself. Rest early tonight. That is not a suggestion."
        if pred.level == 1:
            return f"Tch, moderate risk, {ctx.name}. Not in trouble yet, but don't push it. It's not like I'm worried."
        return f"Low risk, {ctx.name}. Hmph, acceptable. Don't get comfortable."
