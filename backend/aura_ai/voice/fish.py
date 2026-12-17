"""Miku's voice through Fish Audio text-to-speech."""
from __future__ import annotations

import re
from abc import ABC, abstractmethod
from typing import Literal

import httpx

TTS_URL = "https://api.fish.audio/v1/tts"
MAX_CHARS = 400
VoiceDelivery = Literal["playful", "concerned", "worried"]


class VoiceError(RuntimeError):
    pass


class TTSProvider(ABC):
    mime: str = "audio/mpeg"

    @abstractmethod
    def synthesize(self, text: str, delivery: VoiceDelivery = "playful") -> bytes: ...

    @abstractmethod
    def is_configured(self) -> bool: ...


class FishAudioVoice(TTSProvider):
    def __init__(self, api_key: str, voice_id: str, model: str = "s3-pro",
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
        text = re.sub(r"\r\n?", "\n", text)
        text = re.sub(r"[*_`#>~]", "", text)
        paragraphs = [
            re.sub(r"\s+", " ", part).strip()
            for part in re.split(r"\n\s*\n", text)
            if part.strip()
        ]
        text = "\n\n".join(paragraphs)
        return text[:MAX_CHARS]

    def _directed_text(self, text: str, delivery: VoiceDelivery) -> str:
        old_model = self.model.lower() == "s1"
        tags = {
            "playful": "(proud)" if old_model else "[bright, youthful synthetic character voice; playful, lightly teasing but caring]",
            "concerned": "(empathetic)" if old_model else "[bright, youthful synthetic character voice; concerned and reassuring]",
            "worried": "(worried)" if old_model else "[youthful synthetic character voice; worried, empathetic and steady]",
        }
        pause = "(break)" if old_model else "[break]"
        return f" {pause} ".join(
            f"{tags[delivery]} {part}"
            for part in self.clean(text).split("\n\n")
        )

    def synthesize(self, text: str, delivery: VoiceDelivery = "playful") -> bytes:
        if not self.is_configured():
            raise VoiceError("Fish Audio is not configured (FISH_API_KEY / FISH_VOICE_ID)")
        if not self.clean(text):
            raise VoiceError("nothing to say")
        text = self._directed_text(text, delivery)
        try:
            r = httpx.post(
                TTS_URL,
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json",
                         "model": self.model},
                json={
                    "text": text,
                    "reference_id": self.voice_id,
                    "format": self.format,
                    "normalize": True,
                    "latency": "normal",
                    "temperature": 0.8,
                    "prosody": {"speed": {"playful": 1.05, "concerned": 0.98, "worried": 0.94}[delivery]},
                },
                timeout=self.timeout,
            )
            r.raise_for_status()
        except Exception as e:
            raise VoiceError(f"fish audio: {type(e).__name__}: {e}") from e
        if not r.content:
            raise VoiceError("fish audio: empty audio")
        return r.content
