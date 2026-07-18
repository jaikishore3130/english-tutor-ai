"""
config.py
---------
Centralised configuration for the AI Spoken English Tutor backend.

Everything is loaded from environment variables (see `.env.example`).
No secrets are hard-coded and no authentication layer is required per
the project spec — this app is meant to run locally / on a trusted host.
"""

import os
from dotenv import load_dotenv

# Load variables from a local .env file if present.
load_dotenv()

# --- Gemini Live API -------------------------------------------------------

GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")

# The Gemini 2.5 Flash **native audio dialog** model exposed through the
# Live API. Google occasionally renames preview models, so this is kept
# configurable instead of hard-coded. Update it in your `.env` file if
# Google ships a newer preview/stable tag.
GEMINI_LIVE_MODEL: str = os.getenv(
    "GEMINI_LIVE_MODEL",
    "gemini-2.5-flash-native-audio-preview-12-2025",
)

# Voice used for native audio output. Native-audio models support a wide
# range of HD voices (e.g. "Puck", "Kore", "Charon", "Fenrir", "Aoede").
GEMINI_VOICE_NAME: str = os.getenv("GEMINI_VOICE_NAME", "Aoede")

# --- Audio stream settings ---------------------------------------------------
# These MUST match what the Live API expects:
#   - input to Gemini:  16-bit PCM, mono, 16 kHz
#   - output from Gemini: 16-bit PCM, mono, 24 kHz
INPUT_SAMPLE_RATE_HZ: int = 16_000
OUTPUT_SAMPLE_RATE_HZ: int = 24_000

# --- Server -------------------------------------------------------------
HOST: str = os.getenv("HOST", "0.0.0.0")
PORT: int = int(os.getenv("PORT", "8000"))


def validate_config() -> None:
    """Fail fast (with a friendly message) if required config is missing."""
    if not GEMINI_API_KEY:
        raise RuntimeError(
            "GEMINI_API_KEY is not set. Copy `.env.example` to `.env` and "
            "add your Gemini API key from https://aistudio.google.com/apikey"
        )
