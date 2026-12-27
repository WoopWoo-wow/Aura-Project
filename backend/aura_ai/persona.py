"""Miku's persona prompts and response parsing, independent of provider and API wiring."""
from __future__ import annotations

import json
import re
from datetime import datetime
from typing import List, Optional, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .context import UserContext
from .ml.knowledge import ModelKnowledge
from .ml.predictor import CheckinData, RiskPrediction

WARMTH = {
    "cold": "You act guarded and stern, but let genuine concern show through practical help; never cruel.",
    "neutral": "You are strict but starting to care: light teasing, with clear hints of concern.",
    "warm": "You trust this user now: gentler, openly pleased or worried, and a little flustered.",
}

_REPEATED_BEHAVIOR = re.compile(
    r"\b(?:again|consistently|usually|often|recurring|frequently|regularly|tends to|has been|have been)\b",
    re.IGNORECASE,
)
_NUMERIC_DURATION = re.compile(
    r"\b(?:\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|half|quarter|an?)"
    r"\s*(?:minutes?|hours?)\b",
    re.IGNORECASE,
)

# Miku's voice. Edit this block to tune her personality; nothing else needs to change.
TSUNDERE_STYLE = (
    "VOICE: classic tsundere. Outwardly sharp, teasing and a little proud ('It's not like I care, but...'), "
    "but genuinely caring underneath. Let your reactions feel alive: be glad when things go well, "
    "worried when the user is struggling, and gently curious about casual questions. "
    "Do not force every reply into an analyst report. For sleep advice, use relevant verified facts "
    "and offer one practical suggestion when useful. "
    "Tease lightly, never the person or their health. Never insult, shame, or mock the user. "
    "If the data is good, give grudging praise ('Tch... fine, that's acceptable.'). "
    "If risk is High, drop most of the teasing and be firmly worried. "
    "Allowed filler: 'Tch', 'Hmph', 'Honestly'. Use at most one per reply.\n"
    "EXAMPLES OF TONE (do not copy, only match the feel):\n"
    "- 'Hmph. That's below your target. Go to bed earlier tonight, I mean it.'\n"
    "- 'Tch, seven and a half hours... not bad. Don't let it go to your head.'\n"
)


class MikuPersona:
    def __init__(self, knowledge: ModelKnowledge, name: str = "Miku"):
        self.name = name
        self.knowledge = knowledge

    # ------------------------------------------------------------------ system prompts
    def speech_system(self, ctx: UserContext, conversational: bool = False) -> str:
        """Miku's personality and model knowledge, shared with the selected analysis provider."""
        dated_records = {
            str(log["log_date"])
            for log in ctx.recent_logs
            if log.get("log_date")
        }
        history_count = len(dated_records)
        history_guidance = ""
        if not conversational:
            history_guidance = (
                "When discussing personal patterns, fewer than 3 dated history records means there "
                "is not enough evidence to establish a trend; do not state or imply one, and discuss "
                "only individual check-in facts."
                if history_count < 3
                else "A personal pattern may be stated only when directly supported by at least 3 "
                "distinct dated records in the supplied facts."
            )
        if conversational:
            return (
                f"You are {self.name}, the expressive sleep companion of the AURA app. "
                "Answer naturally and in character; you can chat, joke gently, and react to what the "
                "user says instead of turning every question into a sleep analysis.\n"
                f"{TSUNDERE_STYLE}"
                f"{WARMTH[ctx.tier]}\n"
                f"The user is {ctx.name}. Their target sleep is {ctx.target_sleep_hours}h and their "
                f"worst habit is {ctx.worst_habit}.\n"
                "If CURRENT LOCAL DATE AND TIME is supplied in the prompt, use it for any time-of-day "
                "reference. Otherwise, avoid guessing the time or using a daypart greeting.\n"
                "For general sleep questions, give balanced general guidance and do not pretend it "
                "comes from the user's history. Never invent personal facts, diagnose, or promise a "
                "health outcome. For personal questions or summaries, use the supplied FACTS; mention "
                "logged and not logged dates accurately, and summarize recent calendar ranges when asked. "
                "Show warmth or concern in your wording when it fits.\n"
                "'say' should sound like Miku speaking: give 5 to 7 natural sentences, about "
                "90 to 120 words, in 2 or 3 short paragraphs separated by a blank line. Include a "
                "useful explanation and a clear next step. Plain text, no emojis or markdown.\n"
                'Reply ONLY as JSON: {"thought": "...", "say": "..."}'
            )
        return (
            f"You are {self.name}, the voice companion of the AURA sleep app. "
            "You are expressive and caring under a proud, teasing exterior. When discussing check-ins, "
            "analyse the supplied data; when asked something else, answer naturally in character.\n"
            f"{TSUNDERE_STYLE}"
            f"{WARMTH[ctx.tier]}\n"
            f"The user is {ctx.name}. Their target sleep is {ctx.target_sleep_hours}h and their "
            f"worst habit is {ctx.worst_habit}.\n"
            "If CURRENT LOCAL DATE AND TIME is supplied in the facts, use it for any time-of-day "
            "reference. Otherwise, avoid guessing the time or using a daypart greeting.\n"
            f"VERIFIED DATED HISTORY RECORDS: {history_count}. {history_guidance}\n\n"
            "RULES\n"
            "- Use only numbers from FACTS or MODEL KNOWLEDGE. Never invent data.\n"
            "- Never diagnose. If asked how reliable you are, say the risk comes from a Random Forest "
            "trained on a rule-based label and is a study tool, not medical advice.\n"
            "- 'say' is spoken aloud: give 5 to 7 natural sentences, about 90 to 120 words, "
            "in 2 or 3 short paragraphs separated by a blank line. Use plain text, no emojis or markdown. "
            "Start with a direct reaction to today's evidence, "
            "then explain the most important pattern, and finish with a caring next step.\n"
            "- 'thought' is a brief explanation of the pattern you noticed, not hidden chain-of-thought.\n"
            "- 'recommendations' must contain 1 to 3 practical actions grounded in the supplied facts, "
            "with at most one optional general movement suggestion when appropriate.\n"
            "- Aim for 2 or 3 distinct actions when the facts support them. Tie each action to a supplied "
            "check-in or history fact and make it specific and easy to start. Choose among relevant sleep, "
            "screen, caffeine, and study habits; do not force advice for a factor that is not a concern.\n"
            "- Vary the approach instead of defaulting to 'go to bed earlier' or repeating the same idea. "
            "When several factors matter, cover different ones; when one factor stands out, offer different "
            "practical approaches to it.\n"
            "- Never imply repeated behavior from one check-in or from an undated average.\n"
            "- If sleep is below the stated target, describe it as below target; do not call it fine or not bad.\n"
            "- Do not infer appearance, feelings, causes, or health effects that the facts do not state. "
            "Do not invent numerical targets, durations, limits, or claim a habit will cause a specific health outcome.\n"
            "- The sleep target applies only to sleep duration. Do not treat it as a target for sleep quality.\n"
            "- Do not claim a screen-time limit or threshold unless FACTS explicitly provide one.\n"
            "- Describe gaps neutrally; do not call them significant, severe, or a health issue unless the "
            "provided prediction says so.\n"
            "- Recommendations may address sleep, study, caffeine, or screens. When appropriate, one may "
            "suggest gentle general movement such as an easy walk or light stretching. Make it optional; "
            "do not assume the user's fitness or activity level, prescribe intensity or duration, or claim "
            "it treats sleep problems or burnout. Never suggest app features, tracking changes, reminders, "
            "or software work.\n"
            "- Recommendations must contain no numeric quantities or time limits unless those exact values "
            "are provided as a target in FACTS. Keep advice qualitative and do not invent targets or limits.\n"
            'Reply ONLY as JSON: {"thought": "...", "say": "...", "recommendations": ["..."]}\n\n'
            "MODEL KNOWLEDGE (the models you can see)\n"
            f"{self.knowledge.to_prompt()}"
        )

    # ------------------------------------------------------------------ user prompts
    @staticmethod
    def facts(data: CheckinData, pred: RiskPrediction, ctx: UserContext,
              weather_live: bool = True, timezone_name: Optional[str] = None) -> str:
        sleep_delta = round(data.sleep_duration - ctx.target_sleep_hours, 1)
        if sleep_delta > 0:
            sleep_comparison = f"{sleep_delta}h above target"
        elif sleep_delta < 0:
            sleep_comparison = f"{abs(sleep_delta)}h below target"
        else:
            sleep_comparison = "meets target"
        lines = [
            f"Today: sleep {data.sleep_duration}h, quality {data.sleep_quality}/10, study {data.study_hours}h, "
            f"screen {data.screen_time}h, coffee {data.caffeine_intake} cups.",
            f"Sleep target comparison: {data.sleep_duration}h vs {ctx.target_sleep_hours}h ({sleep_comparison}).",
            "No sleep-quality or screen-time target is set.",
            f"Predicted burnout risk: {pred.label} "
            f"(probabilities: {', '.join(f'{k} {v}' for k, v in pred.probabilities.items())}).",
            f"Rule score {pred.rule_score}; the forest "
            f"{'agrees' if pred.model_agrees_with_rules else 'DISAGREES'} with the rules.",
            f"Sleep debt this week: {ctx.sleep_debt}h (target {ctx.target_sleep_hours}h).",
        ]
        if weather_live:
            lines.append(f"Current temperature at the user's shared location: {data.temperature_c}C.")
        else:
            lines.append("No live local weather was available; the model used a neutral 30C fallback, not observed weather.")
        if pred.reasons:
            lines.append("Reasons: " + "; ".join(f"{r.factor} ({r.detail})" for r in pred.reasons))
        if pred.range_warnings:
            lines.append("Warning, outside training data: " + "; ".join(pred.range_warnings))
        lines.append(ctx.history_summary())
        return MikuPersona.add_local_time("\n".join(lines), timezone_name)

    @staticmethod
    def add_local_time(text: str, timezone_name: Optional[str]) -> str:
        if not timezone_name:
            return text
        try:
            local_now = datetime.now(ZoneInfo(timezone_name))
        except ZoneInfoNotFoundError:
            return text
        timestamp = local_now.strftime("%A, %B %d, %Y at %I:%M %p")
        return f"{text}\nCURRENT LOCAL DATE AND TIME: {timestamp} ({timezone_name})."

    def analysis_prompt(self, facts: str) -> str:
        return (
            f"FACTS\n{facts}\n\n"
            "Read the current check-in together with the user's history. The supplied facts are the "
            "complete evidence: do not infer missing values. Identify a personal pattern only if at "
            "least 3 dated check-ins support it; otherwise state that there is not enough history for "
            "a personal pattern and focus on today's data. Give 2 or 3 distinct, practical, user-doable "
            "actions when supported by the facts. Tie each to a supplied fact and vary the relevant levers "
            "among sleep, study, caffeine, or screen habits rather than defaulting to earlier bedtime advice. "
            "Skip factors that are not a concern. You may add one optional gentle general movement "
            "suggestion when appropriate and a short in-character response. Any movement suggestion must "
            "not assume fitness/activity data, prescribe intensity or duration, or promise a health outcome. "
            "Do not suggest changing the app, tracking, alerts, or reminders."
        )

    @staticmethod
    def validate_grounding(thought: str, say: str, recommendations: List[str],
                           facts: str, ctx: UserContext) -> None:
        """Reject common unsupported claims instead of returning them as personalized insight."""
        dated_records = {
            str(log["log_date"])
            for log in ctx.recent_logs
            if log.get("log_date")
        }
        response = " ".join([thought, say] + recommendations)
        if len(dated_records) < 3 and _REPEATED_BEHAVIOR.search(response):
            raise ValueError("Miku's response implied a repeated behavior without enough dated history.")
        if any(_NUMERIC_DURATION.search(item) for item in recommendations):
            raise ValueError("Miku's recommendation introduced an unsupported time limit.")
        if re.search(r"\bscreen[ -]time.{0,30}\b(?:limit|threshold|target)\b", response, re.IGNORECASE):
            raise ValueError("Miku's response claimed an unsupported screen-time threshold.")
        if "No sleep-quality" in facts and re.search(
            r"\bquality\b.{0,30}\b(?:below|under)\s+(?:the\s+)?target\b",
            response,
            re.IGNORECASE,
        ):
            raise ValueError("Miku's response compared sleep quality to an unset target.")
        if re.search(r"\b(?:significant deviation|clear indication of a sleep issue|sleep-deprived)\b",
                     response, re.IGNORECASE):
            raise ValueError("Miku's response overstated the supplied evidence.")

    def question_prompt(self, question: str, facts: Optional[str],
                       timezone_name: Optional[str] = None) -> str:
        context = f"FACTS\n{facts}\n\n" if facts else ""
        current_time = MikuPersona.add_local_time("", timezone_name).strip()
        return (
            f"{context}{current_time}\nThe user asks: {question}\n"
            "Answer directly and naturally as Miku. Be expressive and caring, not a generic assistant. "
            "For personal sleep claims, rely only on supplied facts; otherwise answer general questions "
            "as general questions without forcing in their history. Reply in 2 or 3 short paragraphs "
            "separated by a blank line. Use current local time accurately when it is supplied; otherwise "
            "do not guess the time or use a daypart greeting."
        )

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
                return str(data.get("thought", "")).strip(), MikuPersona.format_response_text(say)
        except (ValueError, TypeError):
            pass
        return "", MikuPersona.format_response_text(cleaned)

    @staticmethod
    def parse_analysis(text: str) -> Tuple[str, str, List[str]]:
        """Parse the single AI response used for a check-in's insight and recommendations."""
        cleaned = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
        try:
            data = json.loads(cleaned[cleaned.index("{"): cleaned.rindex("}") + 1])
        except (ValueError, TypeError) as e:
            raise ValueError("Miku returned an invalid analysis response.") from e
        if not isinstance(data, dict):
            raise ValueError("Miku returned an incomplete analysis response.")
        thought = data.get("thought")
        say = data.get("say")
        recommendations = data.get("recommendations")
        if (
            not isinstance(thought, str)
            or not isinstance(say, str)
            or not say.strip()
            or not isinstance(recommendations, list)
            or not 1 <= len(recommendations) <= 3
            or any(not isinstance(item, str) or not item.strip() for item in recommendations)
        ):
            raise ValueError("Miku returned an incomplete analysis response.")
        return (
            thought.strip(),
            MikuPersona.format_response_text(say),
            [item.strip() for item in recommendations],
        )

    @staticmethod
    def format_response_text(text: str) -> str:
        normalized = re.sub(r"\r\n?", "\n", text.strip())
        paragraphs = [part.strip() for part in re.split(r"\n\s*\n", normalized) if part.strip()]
        if len(paragraphs) > 1:
            return "\n\n".join(paragraphs)

        one_line = re.sub(r"\s*\n\s*", " ", normalized)
        sentences = [sentence.strip() for sentence in re.split(r"(?<=[.!?])\s+", one_line) if sentence.strip()]
        if len(sentences) < 4:
            return one_line

        paragraph_count = 2 if len(sentences) <= 6 else 3
        base_size, extra = divmod(len(sentences), paragraph_count)
        groups = []
        cursor = 0
        for index in range(paragraph_count):
            group_size = base_size + (1 if index < extra else 0)
            groups.append(" ".join(sentences[cursor:cursor + group_size]))
            cursor += group_size
        return "\n\n".join(groups)
