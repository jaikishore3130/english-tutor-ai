"""
gemini_live_client.py
----------------------
Thin, focused wrapper around the Gemini Live API (google-genai SDK).

Responsibilities of this module ONLY:
  - open/close a Live session against Gemini 2.5 Flash Native Audio Dialog
  - push raw PCM16 microphone audio into the session
  - yield events coming back from Gemini (audio chunks, transcripts, turn
    boundaries, interruption signals)

No FastAPI / WebSocket / browser logic lives here — that keeps this class
reusable and easy to test in isolation.
"""

from __future__ import annotations

import asyncio
import base64
from email.mime import message
import logging
from dataclasses import dataclass
from typing import AsyncGenerator, Optional

from google import genai
from google.genai import types

from . import config
from .system_prompt import TUTOR_SYSTEM_INSTRUCTION

logger = logging.getLogger("english_tutor.gemini")


@dataclass
class GeminiEvent:
    """A single normalized event coming back from the Live API."""

    audio_b64: Optional[str] = None          # base64 PCM16 @ 24kHz, if any
    input_transcript: Optional[str] = None   # learner's speech -> text
    output_transcript: Optional[str] = None  # tutor's speech -> text
    turn_complete: bool = False
    interrupted: bool = False


class GeminiLiveSession:
    """
    Wraps a single Gemini Live API conversation for one connected learner.

    Usage:
        session = GeminiLiveSession()
        await session.connect()
        await session.send_audio_chunk(pcm16_bytes)
        async for event in session.receive_events():
            ...
        await session.close()
    """

    def __init__(self) -> None:
        config.validate_config()
        self._client = genai.Client(api_key=config.GEMINI_API_KEY)
        self._live_session_cm = None  # the async context manager
        self._live_session = None    # the entered session object

    async def connect(self) -> None:
        """Open the bidirectional Live API session with our tutor persona."""
        live_config = types.LiveConnectConfig(
        response_modalities=["AUDIO"],

        system_instruction=types.Content(
            parts=[
                types.Part(text=TUTOR_SYSTEM_INSTRUCTION)
            ]
        ),

        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(
                    voice_name=config.GEMINI_VOICE_NAME
                )
            )
        ),

        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),

        
    )
        self._live_session_cm = self._client.aio.live.connect(
            model=config.GEMINI_LIVE_MODEL,
            config=live_config,
        )
        self._live_session = await self._live_session_cm.__aenter__()
        logger.info("Gemini Live session connected (model=%s)", config.GEMINI_LIVE_MODEL)

    async def send_audio_chunk(self, pcm16_bytes: bytes) -> None:
        """Stream one chunk of raw 16-bit PCM mic audio (16kHz mono) to Gemini."""
        if self._live_session is None:
            raise RuntimeError("Session not connected. Call connect() first.")

        await self._live_session.send_realtime_input(
            audio=types.Blob(
                data=pcm16_bytes,
                mime_type=f"audio/pcm;rate={config.INPUT_SAMPLE_RATE_HZ}",
            )
        )

    async def send_text(self, text: str) -> None:
        """Optional: allow a typed message to join the voice conversation."""
        if self._live_session is None:
            raise RuntimeError("Session not connected. Call connect() first.")
        await self._live_session.send_client_content(
            turns=types.Content(role="user", parts=[types.Part(text=text)]),
            turn_complete=True,
        )

    async def receive_events(self) -> AsyncGenerator[GeminiEvent, None]:
        """
        Async generator that yields normalized GeminiEvent objects for every
        message Gemini sends back (model audio, transcripts, turn signals).
        """
        if self._live_session is None:
            raise RuntimeError("Session not connected. Call connect() first.")

        while True:
            try:
                async for message in self._live_session.receive():

                    event = GeminiEvent()

                    server_content = getattr(message, "server_content", None)
                    if server_content is None:
                        continue

                    model_turn = getattr(server_content, "model_turn", None)

                    if model_turn:
                        for part in model_turn.parts or []:
                            inline = getattr(part, "inline_data", None)
                            if inline and inline.data:
                                event.audio_b64 = base64.b64encode(
                                    inline.data
                                ).decode()

                    input_tx = getattr(server_content, "input_transcription", None)
                    if input_tx and input_tx.text:
                        event.input_transcript = input_tx.text

                    output_tx = getattr(server_content, "output_transcription", None)
                    if output_tx and output_tx.text:
                        event.output_transcript = output_tx.text

                    if getattr(server_content, "interrupted", False):
                        event.interrupted = True

                    if getattr(server_content, "turn_complete", False):
                        event.turn_complete = True

                    yield event

                logger.warning("receive() ended, waiting for more events...")
                await asyncio.sleep(0.1)

            except asyncio.CancelledError:
                raise

            except Exception:
                logger.exception("receive loop error")
                await asyncio.sleep(1)

    async def close(self) -> None:
        """Cleanly tear down the Live API session."""
        if self._live_session_cm is not None:
            try:
                await self._live_session_cm.__aexit__(None, None, None)
            except Exception:  # noqa: BLE001 - best-effort cleanup
                logger.exception("Error while closing Gemini Live session")
        self._live_session = None
        self._live_session_cm = None
        logger.info("Gemini Live session closed")
