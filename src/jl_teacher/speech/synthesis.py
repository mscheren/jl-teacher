"""Text to speech behind a small protocol: Microsoft Edge voices through edge-tts (fake in tests/fakes.py)."""

import asyncio
import logging
from dataclasses import dataclass
from typing import Protocol

import aiohttp
from edge_tts import Communicate
from edge_tts.exceptions import EdgeTTSException

from jl_teacher.catalogue import Text, UserError

logger = logging.getLogger(__name__)

AUDIO_MIME = "audio/mpeg"
TIMEOUT_SECONDS = 30


@dataclass(frozen=True)
class Voice:
    """A voice the user can choose."""

    id: str
    name: str
    gender: str


# All Japanese voices of Edge TTS (compared with the service in the live tests)
VOICES = (Voice("ja-JP-NanamiNeural", "Nanami", "female"), Voice("ja-JP-KeitaNeural", "Keita", "male"))


class SpeechError(UserError):
    """The speech service failed."""


class SpeechSynthesizer(Protocol):
    """What the app needs from a text to speech service."""

    def synthesize(self, text: str, voice: str, rate: int = 0) -> bytes:
        """Speak a text.

        Args:
            text: The text.
            voice: The id of the voice.
            rate: Difference to the normal speed in percent.

        Returns:
            Audio of the type AUDIO_MIME.
        """


async def _collect(text: str, voice: str, rate: int) -> bytes:
    chunks = Communicate(text, voice, rate=f"{rate:+d}%").stream()
    return b"".join([chunk["data"] async for chunk in chunks if chunk["type"] == "audio"])


class EdgeSynthesizer:
    """Edge TTS. Needs no key, but is not an official API and can change or fail at any time."""

    def synthesize(self, text: str, voice: str, rate: int = 0) -> bytes:
        """Speak a text.

        Args:
            text: The text.
            voice: The id of the voice.
            rate: Difference to the normal speed in percent.

        Returns:
            The audio as MP3.

        Raises:
            SpeechError: If the service fails or does not answer in time.
        """
        try:
            return asyncio.run(asyncio.wait_for(_collect(text, voice, rate), TIMEOUT_SECONDS))
        except (EdgeTTSException, aiohttp.ClientError, OSError) as exc:  # OSError includes TimeoutError
            logger.error("Edge TTS failed (voice %s): %s: %s", voice, type(exc).__name__, exc)
            is_offline = isinstance(exc, aiohttp.ClientConnectorError)
            raise SpeechError(Text("voice.not_reachable") if is_offline else Text("voice.unavailable")) from exc
