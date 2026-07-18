"""
main.py
-------
FastAPI application entry point.

Responsibilities:
  - Serve the static frontend (HTML/CSS/JS).
  - Expose a single WebSocket endpoint (`/ws`) that bridges the learner's
    browser to a Gemini Live API native-audio session, one session per
    connected browser tab.

No authentication, no database, no Docker — per the project spec. Session
memory lives only in the Gemini Live connection itself and disappears the
moment the WebSocket closes.
"""

import asyncio
import base64
import json
import logging
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import config
from .gemini_live_client import GeminiLiveSession

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")
logger = logging.getLogger("english_tutor.main")

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

app = FastAPI(title="AI Spoken English Tutor")

# Serve /css/*, /js/* etc. as static assets.
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.get("/")
async def index() -> FileResponse:
    """Serve the single-page learner UI."""
    return FileResponse(FRONTEND_DIR / "index.html")


async def _forward_browser_to_gemini(websocket: WebSocket, session: GeminiLiveSession) -> None:
    """Read messages from the browser and push audio/text into Gemini."""
    logger.info("Browser->Gemini started")
    while True:
        raw = await websocket.receive_text()
        try:
            message = json.loads(raw)
        except json.JSONDecodeError:
            logger.warning("Ignoring non-JSON client message")
            continue

        msg_type = message.get("type")
        

        if msg_type == "audio":
            pcm_bytes = base64.b64decode(message["data"])
            await session.send_audio_chunk(pcm_bytes)

        elif msg_type == "text":
            text = message.get("data", "").strip()
            if text:
                await session.send_text(text)

        elif msg_type == "end":
            # Learner explicitly ended the session from the UI.
            logger.info("Browser->Gemini ending")
            break

        else:
            logger.warning("Unknown message type from client: %s", msg_type)


async def _forward_gemini_to_browser(websocket: WebSocket, session: GeminiLiveSession) -> None:
    """Read events from Gemini and forward them to the browser as JSON."""
    logger.info("Gemini->Browser started")
    async for event in session.receive_events():
        if event.audio_b64:
            await websocket.send_text(json.dumps({"type": "audio", "data": event.audio_b64}))

        if event.input_transcript:
            await websocket.send_text(
                json.dumps({"type": "input_transcript", "data": event.input_transcript})
            )

        if event.output_transcript:
            await websocket.send_text(
                json.dumps({"type": "output_transcript", "data": event.output_transcript})
            )

        if event.interrupted:
            await websocket.send_text(json.dumps({"type": "interrupted"}))

        if event.turn_complete:
            await websocket.send_text(json.dumps({"type": "turn_complete"}))
    logger.info("Gemini->Browser ended")


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    """
    One WebSocket connection == one learner == one Gemini Live session.

    Session memory is scoped entirely to the lifetime of this connection,
    per the "no database / session-only memory" requirement.
    """
    await websocket.accept()
    logger.info("Browser connected")

    session = GeminiLiveSession()

    try:
        await session.connect()
        await websocket.send_text(json.dumps({"type": "ready"}))

        # Run the two directions of the bridge concurrently. If either side
        # finishes (disconnect, explicit "end", or an error), tear both down.
        browser_to_gemini = asyncio.create_task(
        _forward_browser_to_gemini(websocket, session)
    )

        gemini_to_browser = asyncio.create_task(
            _forward_gemini_to_browser(websocket, session)
        )

        try:
            await browser_to_gemini
        finally:
            gemini_to_browser.cancel()
            try:
                await gemini_to_browser
            except asyncio.CancelledError:
                pass
        

    except WebSocketDisconnect:
        logger.info("Browser disconnected")
    except Exception:  # noqa: BLE001
        logger.exception("Unexpected error in websocket session")
        try:
            await websocket.send_text(
                json.dumps({"type": "error", "message": "Something went wrong. Please reconnect."})
            )
        except Exception:  # noqa: BLE001
            pass
    finally:
        await session.close()
        try:
            await websocket.close()
        except Exception:  # noqa: BLE001
            pass
        logger.info("Session cleaned up")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host=config.HOST, port=config.PORT, reload=True)
