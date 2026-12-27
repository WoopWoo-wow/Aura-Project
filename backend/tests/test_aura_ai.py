"""Run from backend/:  python -m pytest tests -q
No internet, Ollama, Gemini, Fish Audio or database needed: they are replaced with fakes.
Set BURNOUT_MODEL_PATH if burnout_model.pkl is not next to main.py.
"""
import json
import os
from pathlib import Path

import pytest
import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aura_ai.api import build_router
from aura_ai.companion import MikuCompanion
from aura_ai.config import AISettings
from aura_ai.context import UserContext, affection_tier
from aura_ai.llm.base import LLMError, LLMProvider
from aura_ai.llm.gemini import GeminiProvider
from aura_ai.llm.openai import OpenAIProvider
from aura_ai.llm.router import AllProvidersFailed, HybridLLM
from aura_ai.ml.knowledge import ComparisonReportParser, PersonaKnowledgeBuilder
from aura_ai.ml.predictor import BurnoutPredictor, CheckinData
from aura_ai.llm.ollama import OllamaProvider
from aura_ai.persona import MikuPersona
from aura_ai.voice.fish import FishAudioVoice, TTSProvider, VoiceError

FIXTURE = Path(__file__).parent / "fixtures" / "model_comparison.txt"
MODEL = AISettings.from_env().model_path
needs_model = pytest.mark.skipif(not MODEL.exists(), reason="burnout_model.pkl not found")

BAD_DAY = CheckinData(5.0, 8.0, 3.0, 4, 3, 33.0)
GOOD_DAY = CheckinData(8.5, 3.0, 2.0, 1, 9, 29.0)


class FakeLLM(LLMProvider):
    def __init__(self, name, kind, reply=None, fail=False):
        self.name, self.kind, self.reply, self.fail, self.calls = name, kind, reply, fail, 0
        self.last_prompt = None
        self.last_system = None
        self.last_options = None
        self.prompts = []

    def generate(self, system, prompt, **kw):
        self.calls += 1
        self.last_system = system
        self.last_prompt = prompt
        self.last_options = kw
        self.prompts.append(prompt)
        if self.fail:
            raise LLMError(f"{self.name} down")
        if isinstance(self.reply, list):
            reply = self.reply.pop(0)
            return reply
        return self.reply

    def is_available(self):
        return not self.fail


class FakeVoice(TTSProvider):
    def __init__(self, fail=False):
        self.fail = fail
        self.deliveries = []

    def synthesize(self, text, delivery="playful"):
        self.deliveries.append(delivery)
        if self.fail:
            raise VoiceError("down")
        return b"ID3fake-mp3"

    def is_configured(self):
        return True


class FakeRepo:
    def get(self, user_id):
        return UserContext(name="Alex", affection_points=7, sleep_debt=4.5)


RECS = "- Sleep by 10 PM tonight.\n- Cut coffee to 2 cups.\n- Screens off 30 minutes early."
SPEECH = json.dumps({"thought": "Too little sleep again.", "say": "Hmph. High risk. Sleep early tonight."})
ANALYSIS = json.dumps({
    "thought": "Your short sleep and recent pattern point to a rough week.",
    "say": "Hmph. Your risk is high, so protect your sleep tonight.",
    "recommendations": ["Aim for your sleep target tonight.", "Take a screen break before bed."],
})


def companion(local, online, voice=None, personal_provider="ollama", fallback_online=None):
    knowledge = ComparisonReportParser().parse(FIXTURE.read_text())
    predictor = BurnoutPredictor(MODEL)
    return MikuCompanion(
        predictor,
        MikuPersona(knowledge),
        HybridLLM(
            local,
            online,
            personal_provider=personal_provider,
            fallback_online=fallback_online,
        ),
        voice,
        FakeRepo(),
    )


# ---------------------------------------------------------------- knowledge
def test_parser_reads_every_section():
    k = ComparisonReportParser().parse(FIXTURE.read_text())
    assert k.rows == 500 and k.class_counts == {"Low": 91, "Moderate": 255, "High": 154}
    assert k.cv_folds == 5 and len(k.cv_results) == 4
    assert k.cv_results[3]["model"] == "Random Forest (100 trees)" and k.cv_results[3]["f1"] == 0.91
    assert k.best_model == "Random Forest (100 trees)"
    assert k.test_accuracy == 0.85
    assert k.confusion_matrix["High"] == {"Low": 0, "Moderate": 8, "High": 23}
    assert k.test_per_class["Low"]["recall"] == 0.78
    assert list(k.feature_importance)[0] == "Sleep_Duration"
    assert "rules" in " ".join(k.honest_notes)


def test_knowledge_prompt_has_real_numbers_and_limits():
    p = ComparisonReportParser().parse(FIXTURE.read_text()).to_prompt()
    assert "Random Forest" in p and "0.91" in p and "Honest limits" in p


@needs_model
def test_builder_saves_and_reloads(tmp_path):
    b = PersonaKnowledgeBuilder(BurnoutPredictor(MODEL), FIXTURE, tmp_path / "k.json")
    k = b.build()
    assert k.classes == ["Low", "Moderate", "High"] and k.sklearn_version
    assert "Temperature_C" in k.features
    b.save(k)
    assert b.load().cv_results == k.cv_results


# ---------------------------------------------------------------- predictor
@needs_model
def test_predictor_levels_and_explanations():
    p = BurnoutPredictor(MODEL)
    bad, good = p.predict(BAD_DAY), p.predict(GOOD_DAY)
    assert bad.level == 2 and good.level == 0
    assert bad.rule_score == 6 and good.rule_score == 0
    assert abs(sum(bad.probabilities.values()) - 1) < 0.02
    metadata = p.metadata()
    assert metadata["type"] == "RandomForestClassifier"
    assert metadata["n_estimators"] == 100
    assert metadata["class_weight"] is None


@needs_model
def test_out_of_range_inputs_are_flagged():
    pred = BurnoutPredictor(MODEL).predict(CheckinData(2.0, 3.0, 8.0, 1, 5, 30.0))
    assert len(pred.range_warnings) == 2  # sleep 2h and screen 8h were never in the training data


# ---------------------------------------------------------------- hybrid routing
@needs_model
def test_personal_analysis_uses_selected_ollama_provider():
    ollama, gemini = FakeLLM("ollama", "local", ANALYSIS), FakeLLM("gemini", "online", SPEECH)
    r = companion(ollama, gemini).react("u1", BAD_DAY)
    assert r.providers == {"insight": "ollama", "speech": "ollama"} and not r.degraded
    assert ollama.calls == 1 and gemini.calls == 0
    assert len(r.recommendations) == 2 and r.thought and r.say.startswith("Hmph")
    assert ollama.last_options["max_tokens"] == 360


@needs_model
def test_personal_analysis_prefers_selected_gemini_provider():
    ollama = FakeLLM("ollama", "local", ANALYSIS)
    gemini = FakeLLM("gemini", "online", ANALYSIS)
    r = companion(ollama, gemini, personal_provider="gemini").react("u1", BAD_DAY)
    assert r.providers == {"insight": "gemini", "speech": "gemini"} and not r.degraded
    assert gemini.calls == 1 and ollama.calls == 0


@needs_model
def test_checkin_retries_invalid_grounding_with_the_full_prompt():
    ollama = FakeLLM("ollama", "local", ["not JSON", ANALYSIS])
    gemini = FakeLLM("gemini", "online", ANALYSIS)
    r = companion(ollama, gemini).react("u1", BAD_DAY)
    assert r.thought
    assert ollama.calls == 2
    assert ollama.prompts[0] == ollama.prompts[1]


def test_ai_settings_load_openai_provider_environment(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai-key")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-4o-mini")
    settings = AISettings.from_env()

    assert settings.openai_api_key == "test-openai-key"
    assert settings.openai_model == "gpt-4o-mini"


def test_ai_settings_support_legacy_chat_gpt_environment(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    monkeypatch.setenv("CHAT_GPT_KEY", "legacy-openai-key")
    monkeypatch.setenv("CHAT_GPT_MODEL", "gpt-4o-mini")

    settings = AISettings.from_env()

    assert settings.openai_api_key == "legacy-openai-key"
    assert settings.openai_model == "gpt-4o-mini"


@needs_model
def test_gemini_failure_falls_back_to_openai_before_ollama():
    ollama = FakeLLM("ollama", "local", ANALYSIS)
    gemini = FakeLLM("gemini", "online", fail=True)
    openai = FakeLLM("openai", "online", ANALYSIS)

    result = companion(
        ollama,
        gemini,
        personal_provider="gemini",
        fallback_online=openai,
    ).react("u1", BAD_DAY)

    assert result.providers == {"insight": "openai", "speech": "openai"}
    assert result.degraded is True
    assert gemini.calls == 1 and openai.calls == 1 and ollama.calls == 0


@needs_model
def test_openai_failure_uses_loopback_ollama_as_last_fallback():
    ollama = FakeLLM("ollama", "local", ANALYSIS)
    gemini = FakeLLM("gemini", "online", fail=True)
    openai = FakeLLM("openai", "online", fail=True)

    result = companion(
        ollama,
        gemini,
        personal_provider="gemini",
        fallback_online=openai,
    ).react("u1", BAD_DAY)

    assert result.providers == {"insight": "ollama", "speech": "ollama"}
    assert result.degraded is True
    assert gemini.calls == 1 and openai.calls == 1 and ollama.calls == 1


@needs_model
def test_selected_gemini_failure_falls_back_to_available_local_ollama():
    ollama = FakeLLM("ollama", "local", ANALYSIS)
    gemini = FakeLLM("gemini", "online", fail=True)
    result = companion(ollama, gemini, personal_provider="gemini").react("u1", BAD_DAY)
    assert result.providers == {"insight": "ollama", "speech": "ollama"}
    assert result.degraded is True
    assert gemini.calls == 1 and ollama.calls == 1


@needs_model
def test_personal_analysis_prompt_includes_recent_and_all_time_user_history():
    class HistoryRepo:
        def get(self, user_id):
            return UserContext(
                name="Alex",
                history_stats={"count": 14, "avg_sleep": 6.8, "avg_quality": 6.0,
                               "avg_study": 5.2, "avg_screen": 4.1, "avg_caffeine": 2.0,
                               "avg_risk": 1.1},
                recent_logs=[{
                    "log_date": "2026-12-01", "hours_slept": 5.5, "sleep_quality": 4,
                    "study_hours": 7.0, "screen_time": 6.0, "caffeine_cups": 3, "risk_level": 2,
                }],
            )

    ollama = FakeLLM("ollama", "local", ANALYSIS)
    miku = companion(ollama, FakeLLM("gemini", "online", SPEECH))
    miku.repository = HistoryRepo()
    miku.react("u1", BAD_DAY)
    assert "All-time history (14 check-ins)" in ollama.last_prompt
    assert "2026-12-01: sleep 5.5h" in ollama.last_prompt


@needs_model
def test_ask_uses_expressive_persona_without_forcing_history_into_general_questions():
    ollama = FakeLLM("ollama", "local", ANALYSIS)
    gemini = FakeLLM("gemini", "online", SPEECH)
    companion(ollama, gemini, personal_provider="gemini").ask("u1", "Should I drink milk before bed?")

    assert "be glad when things go well" in gemini.last_system
    assert "Answer naturally and in character" in gemini.last_system
    assert "Should I drink milk before bed?" in gemini.last_prompt
    assert "FACTS" not in gemini.last_prompt
    assert gemini.last_options == {"temperature": 0.8, "json_mode": True}


@needs_model
def test_ask_prompt_includes_saved_checkin_history():
    class HistoryRepo:
        def get(self, user_id):
            return UserContext(
                name="Alex",
                history_stats={"count": 2, "avg_sleep": 6.5, "avg_quality": 5.0,
                               "avg_study": 4.0, "avg_screen": 5.0, "avg_caffeine": 2.0,
                               "avg_risk": 2.0},
                recent_logs=[{
                    "log_date": "2026-12-26", "hours_slept": 6.5, "sleep_quality": 5,
                    "study_hours": 4.0, "screen_time": 5.0, "caffeine_cups": 2, "risk_level": 2,
                }],
            )

    ollama = FakeLLM("ollama", "local", ANALYSIS)
    gemini = FakeLLM("gemini", "online", SPEECH)
    miku = companion(ollama, gemini, personal_provider="gemini")
    miku.repository = HistoryRepo()
    miku.ask("u1", "How have I slept recently?")

    assert "FACTS" in gemini.last_prompt
    assert "All-time history (2 check-ins)" in gemini.last_prompt
    assert "2026-12-26: sleep 6.5h" in gemini.last_prompt
    assert "Last 3 calendar days:" in gemini.last_prompt
    assert "Last 7 calendar days:" in gemini.last_prompt
    assert "not logged" in gemini.last_prompt


def test_analysis_prompt_allows_optional_gentle_movement_recommendations():
    persona = MikuPersona(ComparisonReportParser().parse(FIXTURE.read_text()))
    prompt = persona.analysis_prompt("FACTS\nToday's check-in data.")

    assert "optional gentle general movement" in prompt
    assert "must not assume fitness/activity data" in prompt
    assert "prescribe intensity or duration" in prompt
    assert "2 or 3 distinct" in prompt
    assert "rather than defaulting to earlier bedtime advice" in prompt
    assert "vary the relevant levers" in prompt


def test_ollama_private_analysis_requires_a_loopback_endpoint():
    ollama = OllamaProvider("https://remote.example", "model")
    assert ollama.is_local_endpoint is False
    hybrid = HybridLLM(ollama, FakeLLM("gemini", "online", ANALYSIS))
    with pytest.raises(AllProvidersFailed, match="loopback Ollama"):
        hybrid.local_only("system", "personal facts")


def test_gemini_uses_configured_model_and_output_budget():
    provider = GeminiProvider("test-key", "gemini-flash-latest")
    request = {}

    class Response:
        status_code = 200

        @staticmethod
        def raise_for_status():
            return None

        @staticmethod
        def json():
            return {"candidates": [{"content": {"parts": [{"text": '{"say":"hello"}'}]}}]}

    def fake_post(model, body):
        request["model"] = model
        request["body"] = body
        return Response()

    provider._post = fake_post
    result = provider.generate("system", "prompt", max_tokens=220, json_mode=True)
    assert result == '{"say":"hello"}'
    assert request["model"] == "gemini-flash-latest"
    assert request["body"]["generationConfig"] == {
        "temperature": 0.7,
        "maxOutputTokens": 220,
        "responseMimeType": "application/json",
    }


def test_gemini_retries_transient_server_errors(monkeypatch):
    provider = GeminiProvider("test-key", "gemini-flash-latest")
    statuses = [503, 503, 200]
    delays = []

    class Response:
        def __init__(self, status_code):
            self.status_code = status_code

        @staticmethod
        def raise_for_status():
            return None

        @staticmethod
        def json():
            return {"candidates": [{"content": {"parts": [{"text": '{"say":"hello"}'}]}}]}

    def fake_post(model, body):
        return Response(statuses.pop(0))

    monkeypatch.setattr("aura_ai.llm.gemini.time.sleep", delays.append)
    provider._post = fake_post
    assert provider.generate("system", "prompt") == '{"say":"hello"}'
    assert delays == [0.5, 1.0]


def test_gemini_reports_persistent_service_unavailable(monkeypatch):
    provider = GeminiProvider("test-key", "gemini-flash-latest")
    monkeypatch.setattr("aura_ai.llm.gemini.time.sleep", lambda _: None)

    class Response:
        status_code = 503

    provider._post = lambda model, body: Response()
    with pytest.raises(LLMError, match="temporary server failure \\(HTTP 503\\) after 3 attempts"):
        provider.generate("system", "prompt")


def test_openai_uses_configured_chat_model_and_json_mode(monkeypatch):
    request = {}

    class Response:
        @staticmethod
        def raise_for_status():
            return None

        @staticmethod
        def json():
            return {"choices": [{"message": {"content": '{"say":"hello"}'}}]}

    def fake_post(url, **kwargs):
        request["url"] = url
        request.update(kwargs)
        return Response()

    monkeypatch.setattr("aura_ai.llm.openai.httpx.post", fake_post)
    provider = OpenAIProvider("test-key", "gpt-4o-mini")

    assert provider.generate("system", "prompt", max_tokens=220, json_mode=True) == '{"say":"hello"}'
    assert request["url"] == "https://api.openai.com/v1/chat/completions"
    assert request["headers"]["Authorization"] == "Bearer test-key"
    assert request["json"]["model"] == "gpt-4o-mini"
    assert request["json"]["response_format"] == {"type": "json_object"}
    assert request["json"]["messages"] == [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "prompt"},
    ]


def test_openai_reports_missing_key_without_sending_request(monkeypatch):
    monkeypatch.setattr(
        "aura_ai.llm.openai.httpx.post",
        lambda *_args, **_kwargs: pytest.fail("A request should not be sent without a key"),
    )

    with pytest.raises(LLMError, match="OPENAI_API_KEY is not set"):
        OpenAIProvider("", "gpt-4o-mini").generate("system", "prompt")


def test_openai_retries_transient_errors_with_the_same_body(monkeypatch):
    statuses = [503, 429, 200]
    bodies = []

    class Response:
        def __init__(self, status_code):
            self.status_code = status_code
            self.headers = {"Retry-After": "0"}

        def raise_for_status(self):
            if self.status_code >= 400:
                raise httpx.HTTPStatusError("error", request=None, response=self)

        def json(self):
            return {"choices": [{"message": {"content": '{"say":"hello"}'}}]}

    def fake_post(_url, **kwargs):
        bodies.append(kwargs["json"])
        return Response(statuses.pop(0))

    monkeypatch.setattr("aura_ai.llm.openai.httpx.post", fake_post)
    monkeypatch.setattr("aura_ai.llm.openai.time.sleep", lambda _seconds: None)
    provider = OpenAIProvider("test-key", "gpt-4o-mini")
    assert provider.generate("system", "prompt") == '{"say":"hello"}'
    assert bodies[0] == bodies[1] == bodies[2]


def test_hybrid_status_exposes_openai_fallback_provider():
    llm = HybridLLM(
        FakeLLM("ollama", "local", ANALYSIS),
        FakeLLM("gemini", "online", ANALYSIS),
        personal_provider="gemini",
        fallback_online=FakeLLM("openai", "online", ANALYSIS),
    )

    status = llm.status()

    assert status["personal_analysis_provider"] == "gemini"
    assert status["personal_analysis_fallbacks"] == ["openai", "ollama"]
    assert status["openai"] == {"kind": "online", "available": True}


@needs_model
def test_personal_analysis_does_not_send_history_to_online_fallback():
    ollama, gemini = FakeLLM("ollama", "local", fail=True), FakeLLM("gemini", "online", ANALYSIS)
    with pytest.raises(AllProvidersFailed):
        companion(ollama, gemini).react("u1", BAD_DAY)
    assert ollama.calls == 1 and gemini.calls == 0


@needs_model
def test_gemini_failure_reports_rate_limit_when_local_fallback_is_unavailable():
    ollama = FakeLLM("ollama", "local", fail=True)
    gemini = FakeLLM("gemini", "online", fail=True)
    with pytest.raises(AllProvidersFailed, match="gemini down"):
        companion(ollama, gemini, personal_provider="gemini").react("u1", BAD_DAY)
    assert gemini.calls == 1 and ollama.calls == 0


@needs_model
def test_local_ai_offline_fails_instead_of_answering_with_a_template():
    with pytest.raises(AllProvidersFailed) as exc_info:
        companion(FakeLLM("ollama", "local", fail=True), FakeLLM("gemini", "online", ANALYSIS)).react("u1", BAD_DAY)
    assert "ollama down" in str(exc_info.value)


@needs_model
def test_invalid_ai_analysis_fails_without_scripted_fallback():
    miku = companion(FakeLLM("ollama", "local", "not JSON"), FakeLLM("gemini", "online", ANALYSIS))

    with pytest.raises(ValueError, match="invalid analysis"):
        miku.react("u1", BAD_DAY)


@needs_model
def test_voice_attached_and_voice_failure_is_not_fatal():
    voice = FakeVoice()
    ok = companion(FakeLLM("o", "local", ANALYSIS), FakeLLM("g", "online", SPEECH), voice)
    response = ok.react("u1", BAD_DAY, speak=True)
    assert response.audio_base64
    assert voice.deliveries == [ok._voice_delivery(response.prediction["label"])]
    bad = companion(FakeLLM("o", "local", ANALYSIS), FakeLLM("g", "online", SPEECH), FakeVoice(fail=True))
    r = bad.react("u1", BAD_DAY, speak=True)
    assert r.audio_base64 is None and r.providers["voice"] == "unavailable" and r.say and not r.degraded


# ---------------------------------------------------------------- persona parsing, voice, tiers
def test_persona_parsers_are_tolerant():
    assert MikuPersona.parse_speech('```json\n{"thought":"t","say":"hi"}\n```') == ("t", "hi")
    assert MikuPersona.parse_speech("just plain words") == ("", "just plain words")
    _, formatted = MikuPersona.parse_speech(
        '{"say":"First sentence. Second sentence. Third sentence. Fourth sentence. Fifth sentence."}'
    )
    assert formatted == "First sentence. Second sentence. Third sentence.\n\nFourth sentence. Fifth sentence."
    assert MikuPersona.parse_recommendations("1. a\n2) b\n* c\n- d") == ["a", "b", "c"]
    assert MikuPersona.parse_analysis(ANALYSIS)[2] == [
        "Aim for your sleep target tonight.",
        "Take a screen break before bed.",
    ]
    with pytest.raises(ValueError, match="invalid analysis"):
        MikuPersona.parse_analysis("not JSON")


def test_persona_prompt_uses_local_time_and_requests_paragraphs():
    persona = MikuPersona(ComparisonReportParser().parse(FIXTURE.read_text()))
    prompt = persona.question_prompt("How was my day?", None, timezone_name="Asia/Manila")
    assert "CURRENT LOCAL DATE AND TIME:" in prompt
    assert "Asia/Manila" in prompt
    assert "2 or 3 short paragraphs" in prompt


def test_persona_system_requires_three_dated_records_for_patterns():
    persona = MikuPersona(ComparisonReportParser().parse(FIXTURE.read_text()))
    one_record = persona.speech_system(UserContext(recent_logs=[
        {"log_date": "2026-12-01"},
        {"log_date": "2026-12-01"},
    ]))
    assert "VERIFIED DATED HISTORY RECORDS: 1." in one_record
    assert "not enough evidence to establish a trend" in one_record

    three_records = persona.speech_system(UserContext(recent_logs=[
        {"log_date": "2026-12-01"},
        {"log_date": "2026-12-02"},
        {"log_date": "2026-12-03"},
    ]))
    assert "VERIFIED DATED HISTORY RECORDS: 3." in three_records
    assert "at least 3 distinct dated records" in three_records


def test_persona_rejects_unsupported_history_and_numeric_advice():
    facts = "Sleep target comparison: 5.5h vs 8h (2.5h below target). No sleep-quality or screen-time target is set."
    with pytest.raises(ValueError, match="repeated behavior"):
        MikuPersona.validate_grounding(
            "You have been sleeping poorly.", "", [], facts, UserContext()
        )
    with pytest.raises(ValueError, match="time limit"):
        MikuPersona.validate_grounding(
            "", "", ["Avoid screens for an hour before bed."], facts, UserContext()
        )
    with pytest.raises(ValueError, match="screen-time threshold"):
        MikuPersona.validate_grounding(
            "", "Your screen time is near its limit.", [], facts, UserContext()
        )


def test_fish_text_cleaning_and_config():
    assert FishAudioVoice.clean("**Hi** `there`  #now") == "Hi there now"
    assert FishAudioVoice.clean("First paragraph.\n\nSecond paragraph.") == "First paragraph.\n\nSecond paragraph."
    assert not FishAudioVoice("", "").is_configured()
    with pytest.raises(VoiceError):
        FishAudioVoice("", "").synthesize("hello")


@pytest.mark.parametrize(
    ("model", "delivery", "expected_tag", "expected_pause", "expected_speed"),
    [
        ("s1", "playful", "(proud)", "(break)", 1.05),
        (
            "s3-pro",
            "worried",
            "[youthful synthetic character voice; worried, empathetic and steady]",
            "[break]",
            0.94,
        ),
    ],
)
def test_fish_voice_adds_model_compatible_delivery_and_pauses(
    monkeypatch, model, delivery, expected_tag, expected_pause, expected_speed
):
    request = {}

    class Response:
        content = b"audio"

        @staticmethod
        def raise_for_status():
            return None

    def fake_post(url, **kwargs):
        request.update(kwargs)
        return Response()

    monkeypatch.setattr("aura_ai.voice.fish.httpx.post", fake_post)
    voice = FishAudioVoice("key", "voice-id", model=model)

    assert voice.synthesize("Tch, fine.\n\nI am still here.", delivery) == b"audio"
    speech = request["json"]["text"]
    assert speech.count(expected_tag) == 2
    assert expected_pause in speech
    assert request["json"]["temperature"] == 0.8
    assert request["json"]["prosody"]["speed"] == expected_speed


def test_affection_tier_matches_main_py():
    assert [affection_tier(p) for p in (0, 4, 5, 14, 15)] == ["cold", "cold", "neutral", "neutral", "warm"]


# ---------------------------------------------------------------- API
@needs_model
def test_api_routes():
    comp = companion(FakeLLM("o", "local", ANALYSIS), FakeLLM("g", "online", SPEECH), FakeVoice())
    app = FastAPI()
    def temperature(latitude=None, longitude=None):
        return (33.0, True) if latitude is not None and longitude is not None else (30.0, False)

    app.include_router(build_router(comp, lambda: "u1", temperature))
    c = TestClient(app)
    body = {"sleep_duration": 5, "study_hours": 8, "screen_time": 3, "caffeine_intake": 4, "sleep_quality": 3}
    r = c.post("/api/miku/react", json={**body, "speak": True, "latitude": 7.1, "longitude": 125.6}).json()
    assert r["prediction"]["label"] == "High" and r["audio_base64"] and r["temperature_c"] == 33.0
    no_location = c.post("/api/miku/react", json=body).json()
    assert no_location["temperature_c"] is None and no_location["weather_live"] is False
    assert c.post("/api/miku/react", json={**body, "latitude": 7.1}).status_code == 422
    assert c.post("/api/miku/ask", json={"question": "which model are you?"}).json()["say"]
    assert c.post("/api/miku/speak", json={"text": "hello"}).content == b"ID3fake-mp3"
    assert c.get("/api/miku/knowledge").json()["best_model"] == "Random Forest (100 trees)"
    assert c.get("/api/miku/status").json()["voice"]["configured"] is True
    assert c.post("/api/miku/react", json={**body, "sleep_quality": 99}).status_code == 422


@needs_model
def test_api_returns_provider_error_when_ai_is_offline():
    comp = companion(FakeLLM("ollama", "local", fail=True), FakeLLM("gemini", "online", fail=True))
    app = FastAPI()
    app.include_router(build_router(comp, lambda: "u1", lambda latitude=None, longitude=None: (33.0, True)))
    client = TestClient(app)
    body = {"sleep_duration": 5, "study_hours": 8, "screen_time": 3,
            "caffeine_intake": 4, "sleep_quality": 3}

    response = client.post("/api/miku/react", json=body)
    assert response.status_code == 503
    assert "ollama down" in response.json()["detail"]


@needs_model
def test_api_reports_invalid_ai_output_instead_of_returning_scripted_analysis():
    comp = companion(FakeLLM("ollama", "local", "not JSON"), FakeLLM("gemini", "online", ANALYSIS))
    app = FastAPI()
    app.include_router(build_router(comp, lambda: "u1", lambda latitude=None, longitude=None: (33.0, True)))
    client = TestClient(app)
    body = {"sleep_duration": 5, "study_hours": 8, "screen_time": 3,
            "caffeine_intake": 4, "sleep_quality": 3}

    response = client.post("/api/miku/react", json=body)

    assert response.status_code == 502
    assert response.json()["detail"] == "Miku's AI response did not meet the data-grounding rules. Please try again."
