"""Miku's voice through Fish Audio text-to-speech."""
from __future__ import annotations

import re
from abc import ABC, abstractmethod

import httpx

TTS_URL = "https://api.fish.audio/v1/tts"
MAX_CHARS = 400


class VoiceError(RuntimeError):
    pass


class TTSProvider(ABC):
    mime: str = "audio/mpeg"

    @abstractmethod
    def synthesize(self, text: str) -> bytes: ...

    @abstractmethod
    def is_configured(self) -> bool: ...


class FishAudioVoice(TTSProvider):
    def __init__(self, api_key: str, voice_id: str, model: str = "s1",
                 audio_format: str = "mp3", timeout: float = 30.0):
        self.api_key = api_key
        self.voice_id = voice_id
        self.model = model
        self.format = audio_format
        self.timeout = httpx.Timeout(timeout, connect=4.0)
        self.mime = "audio/wav" if audio_format == "wav" else "audio/mpeg"

    def is_configured(self) -> bool:
        return bool(self.api_key and self.voice_id)

    @staticmethod
    def clean(text: str) -> str:
        """Strip markdown/emoji-ish noise so the voice does not read symbols aloud."""
        text = re.sub(r"[*_`#>~]", "", text)
        text = re.sub(r"\s+", " ", text).strip()
        return text[:MAX_CHARS]

    def synthesize(self, text: str) -> bytes:
        if not self.is_configured():
            raise VoiceError("Fish Audio is not configured (FISH_API_KEY / FISH_VOICE_ID)")
        text = self.clean(text)
        if not text:
            raise VoiceError("nothing to say")
        try:
            r = httpx.post(
                TTS_URL,
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json",
                         "model": self.model},
                json={"text": text, "reference_id": self.voice_id, "format": self.format,
                      "normalize": True, "latency": "normal"},
                timeout=self.timeout,
            )
            r.raise_for_status()
        except Exception as e:
            raise VoiceError(f"fish audio: {type(e).__name__}: {e}") from e
        if not r.content:
            raise VoiceError("fish audio: empty audio")
        return r.content
