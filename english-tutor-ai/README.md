# 🗣️ Maya — AI Spoken English Tutor

A real-time, voice-only English conversation tutor built on the **Gemini 2.5
Flash Native Audio Dialog (Live API)**. You speak into your microphone,
Gemini's native audio model listens and replies with natural spoken audio —
no separate speech-to-text or text-to-speech services anywhere in the
pipeline.

## How it works

```
Browser (mic)                FastAPI backend                Gemini Live API
┌───────────────┐  16kHz PCM  ┌──────────────────┐  Live API  ┌────────────────┐
│ AudioWorklet   │───WebSocket──▶ /ws endpoint    │───session──▶ 2.5 Flash      │
│ captures mic   │             │ (main.py)        │            │ Native Audio   │
│                │◀───WebSocket──│ bridges audio  │◀───audio───│ Dialog         │
│ Web Audio API  │  24kHz PCM  │ both directions  │            │                │
│ plays reply    │             └──────────────────┘            └────────────────┘
└───────────────┘
```

- **Input**: your browser captures microphone audio at 16kHz mono PCM16 via
  an `AudioWorklet` and streams it over a WebSocket.
- **Backend**: FastAPI forwards that raw PCM straight into a Gemini Live API
  session (`google-genai` SDK), and streams Gemini's native audio replies
  straight back out — it never transcodes through any other STT/TTS service.
- **Output**: the browser plays Gemini's 24kHz PCM audio back with the Web
  Audio API, queued for gapless playback, and stops immediately if you
  interrupt (barge-in).
- **Memory**: everything the tutor "remembers" (your name, topics, mistakes
  already corrected) lives only inside that one Gemini Live session. Refresh
  the page or restart the server and it's a clean slate — there's no
  database, vector store, or embeddings anywhere.

## Project layout

```
english-tutor-ai/
├── backend/
│   ├── main.py               # FastAPI app + WebSocket bridge
│   ├── gemini_live_client.py # Gemini Live API session wrapper
│   ├── system_prompt.py      # Tutor persona & teaching rules
│   └── config.py             # Env-driven configuration
├── frontend/
│   ├── index.html
│   ├── css/style.css
│   └── js/
│       ├── app.js                    # WebSocket + mic + playback logic
│       └── pcm-capture-processor.js  # AudioWorklet: Float32 -> PCM16
├── requirements.txt
├── .env.example
└── README.md
```

## Prerequisites

- Python 3.10+
- A Gemini API key with access to the Live API native-audio models, from
  https://aistudio.google.com/apikey
- A modern browser (Chrome or Edge recommended — both support
  `AudioWorklet` and configurable `AudioContext` sample rates).

## Setup

```bash
cd english-tutor-ai

# 1. Create a virtual environment (optional but recommended)
python3 -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure your API key
cp .env.example .env
# then edit .env and paste in your GEMINI_API_KEY
```

## Run

```bash
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

Then open **http://localhost:8000** in your browser, allow microphone
access, and tap **Start Talking**.

> Because browsers require a "secure context" for `getUserMedia`,
> `localhost` works out of the box. If you deploy this to a real domain,
> serve it over HTTPS.

## Notes on the Gemini model name

Google periodically renames its Live API preview models (e.g.
`gemini-2.5-flash-native-audio-preview-12-2025`). If you get a "model not
found" error, check the current native-audio dialog model name at
https://ai.google.dev/gemini-api/docs/models and update
`GEMINI_LIVE_MODEL` in your `.env` file — no code changes needed.

## Design decisions & constraints honored

- ✅ Gemini 2.5 Flash **Native Audio Dialog** Live API only — no other Gemini
  text models are called anywhere.
- ✅ Native audio in, native audio out — no external STT/TTS.
- ✅ No Docker — just a Python virtualenv and `uvicorn`.
- ✅ No authentication layer.
- ✅ No database, vector database, or embeddings — session memory lives only
  inside the live Gemini connection for as long as the WebSocket is open.
- ✅ Modular codebase: persona/prompt, config, Gemini session handling, and
  the WebSocket bridge are each isolated in their own file.

## Customizing the tutor

All teaching style, tone, and pedagogy rules live in a single file:
`backend/system_prompt.py`. Tweak the `TUTOR_SYSTEM_INSTRUCTION` string to
change how corrections are given, adjust difficulty pacing, or give the
tutor a different name/personality — no other file needs to change.
