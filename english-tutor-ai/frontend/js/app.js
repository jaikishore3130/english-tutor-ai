/**
 * app.js
 * ------
 * Browser-side glue for the AI Spoken English Tutor.
 *
 *  - Opens a WebSocket to our FastAPI backend (/ws), which itself proxies to
 *    the Gemini Live API (native audio in, native audio out).
 *  - Captures microphone audio at 16kHz mono PCM16 via an AudioWorklet and
 *    streams it to the backend as base64 JSON frames.
 *  - Receives 24kHz mono PCM16 audio back from the backend and plays it
 *    through the Web Audio API, queued so playback is gapless.
 *  - Displays optional live transcripts for both sides of the conversation.
 *
 * No external STT/TTS is used anywhere in this file — audio only ever
 * travels as raw PCM between the browser and our backend, which forwards it
 * to Gemini's native audio pipeline untouched.
 */

const INPUT_SAMPLE_RATE = 16000;
const OUTPUT_SAMPLE_RATE = 24000;

const statusDot = document.getElementById("status-dot");
const statusText = document.getElementById("status-text");
const micButton = document.getElementById("mic-button");
const micOrb = document.getElementById("mic-orb");
const inputTranscriptEl = document.getElementById("input-transcript");
const outputTranscriptEl = document.getElementById("output-transcript");

let socket = null;
let isRecording = false;

let captureContext = null; // 16kHz AudioContext for the mic
let micStream = null;
let captureNode = null;

let playbackContext = null; // 24kHz AudioContext for Gemini's voice
let nextPlaybackTime = 0;
let scheduledSources = [];

function setStatus(online, label) {
  statusDot.classList.toggle("status-dot--online", online);
  statusDot.classList.toggle("status-dot--offline", !online);
  statusText.textContent = label;
}

function connectSocket() {
  const protocol = location.protocol === "https:" ? "wss" : "ws";
  socket = new WebSocket(`${protocol}://${location.host}/ws`);

  socket.addEventListener("open", () => {
    setStatus(false, "Warming up Maya…");
  });

  socket.addEventListener("message", (event) => {
    const message = JSON.parse(event.data);
    handleServerMessage(message);
  });

  let intentionalClose = false;

  socket.addEventListener("close", () => {
    if (intentionalClose) return;

    setStatus(false, "Connection lost");

    setTimeout(() => {
      connectSocket();
    }, 3000);
  });
  socket.addEventListener("error", () => {
    intentionalClose = true;
    socket.close();
  });
}

function handleServerMessage(message) {
  switch (message.type) {
    case "ready":
      setStatus(true, "Ready — tap the button and start talking!");
      micButton.disabled = false;
      break;

    case "audio":
      playAudioChunk(message.data);
      micOrb.classList.add("speaking");
      break;

    case "input_transcript":
      inputTranscriptEl.textContent = message.data;
      break;

    case "output_transcript":
      outputTranscriptEl.textContent = message.data;
      break;

    case "turn_complete":
      micOrb.classList.remove("speaking");
      break;

    case "interrupted":
      // Learner started talking again — stop whatever Maya was saying.
      stopScheduledPlayback();
      micOrb.classList.remove("speaking");
      break;

    case "error":
      setStatus(false, message.message || "Something went wrong.");
      break;

    default:
      console.warn("Unhandled message type from server:", message.type);
  }
}

// ---------------------------------------------------------------------
// Microphone capture (browser -> backend -> Gemini)
// ---------------------------------------------------------------------

async function startRecording() {
  if (isRecording) return;

  micStream = await navigator.mediaDevices.getUserMedia({
    audio: {
      channelCount: 1,
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
    },
  });

  captureContext = new AudioContext({ sampleRate: INPUT_SAMPLE_RATE });
  await captureContext.audioWorklet.addModule("/static/js/pcm-capture-processor.js");

  const source = captureContext.createMediaStreamSource(micStream);
  captureNode = new AudioWorkletNode(captureContext, "pcm-capture-processor");

  captureNode.port.onmessage = (event) => {
    if (!socket || socket.readyState !== WebSocket.OPEN) return;
    const base64 = arrayBufferToBase64(event.data);
    socket.send(JSON.stringify({ type: "audio", data: base64 }));
  };

  source.connect(captureNode);
  // We don't need to hear our own mic, so we don't connect captureNode to
  // captureContext.destination.

  isRecording = true;
  micButton.textContent = "Stop Talking";
  micButton.classList.add("recording");
  micOrb.classList.add("listening");
  setStatus(true, "Listening…");
}

function stopRecording() {
  if (captureNode) {
    captureNode.port.onmessage = null;
    captureNode.disconnect();
    captureNode = null;
  }
  if (micStream) {
    micStream.getTracks().forEach((track) => track.stop());
    micStream = null;
  }
  if (captureContext) {
    captureContext.close();
    captureContext = null;
  }
  isRecording = false;
  micButton.textContent = "Start Talking";
  micButton.classList.remove("recording");
  micOrb.classList.remove("listening");
  if (socket && socket.readyState === WebSocket.OPEN) {
    setStatus(true, "Paused. Tap to talk again.");
  }
}

micButton.addEventListener("click", () => {
  if (isRecording) {
    stopRecording();
  } else {
    startRecording().catch((err) => {
      console.error(err);
      setStatus(false, "Microphone access denied.");
    });
  }
});

// ---------------------------------------------------------------------
// Playback (Gemini -> backend -> browser)
// ---------------------------------------------------------------------

function ensurePlaybackContext() {
  if (!playbackContext) {
    playbackContext = new AudioContext({ sampleRate: OUTPUT_SAMPLE_RATE });
    nextPlaybackTime = playbackContext.currentTime;
  }
  return playbackContext;
}

function playAudioChunk(base64Pcm) {
  const ctx = ensurePlaybackContext();
  const pcmBytes = base64ToArrayBuffer(base64Pcm);
  const int16 = new Int16Array(pcmBytes);

  const float32 = new Float32Array(int16.length);
  for (let i = 0; i < int16.length; i++) {
    float32[i] = int16[i] / 0x8000;
  }

  const audioBuffer = ctx.createBuffer(1, float32.length, OUTPUT_SAMPLE_RATE);
  audioBuffer.copyToChannel(float32, 0);

  const source = ctx.createBufferSource();
  source.buffer = audioBuffer;
  source.connect(ctx.destination);

  const startAt = Math.max(nextPlaybackTime, ctx.currentTime);
  source.start(startAt);
  nextPlaybackTime = startAt + audioBuffer.duration;

  scheduledSources.push(source);
  source.onended = () => {
    scheduledSources = scheduledSources.filter((s) => s !== source);
  };
}

function stopScheduledPlayback() {
  scheduledSources.forEach((source) => {
    try {
      source.stop();
    } catch (err) {
      // already stopped — ignore
    }
  });
  scheduledSources = [];
  if (playbackContext) {
    nextPlaybackTime = playbackContext.currentTime;
  }
}

// ---------------------------------------------------------------------
// Small helpers
// ---------------------------------------------------------------------

function arrayBufferToBase64(buffer) {
  let binary = "";
  const bytes = new Uint8Array(buffer);
  const chunkSize = 0x8000;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunkSize));
  }
  return btoa(binary);
}

function base64ToArrayBuffer(base64) {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes.buffer;
}

// ---------------------------------------------------------------------
// Boot
// ---------------------------------------------------------------------

connectSocket();
