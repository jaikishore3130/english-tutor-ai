/**
 * pcm-capture-processor.js
 * ------------------------
 * Runs on the audio rendering thread. Takes the raw Float32 microphone
 * samples (already at 16kHz because the capturing AudioContext is created
 * with { sampleRate: 16000 }) and converts them to 16-bit PCM, batching a
 * few render quanta together before posting to the main thread so we don't
 * spam postMessage on every ~2.9ms callback.
 */
class PCMCaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this._buffer = [];
    this._samplesPerBatch = 2048; // ~128ms at 16kHz
  }

  _flush() {
    if (this._buffer.length === 0) return;

    const totalLength = this._buffer.reduce((sum, chunk) => sum + chunk.length, 0);
    const merged = new Float32Array(totalLength);
    let offset = 0;
    for (const chunk of this._buffer) {
      merged.set(chunk, offset);
      offset += chunk.length;
    }
    this._buffer = [];

    const int16 = new Int16Array(merged.length);
    for (let i = 0; i < merged.length; i++) {
      const clamped = Math.max(-1, Math.min(1, merged[i]));
      int16[i] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;
    }

    this.port.postMessage(int16.buffer, [int16.buffer]);
  }

  process(inputs) {
    const channelData = inputs[0] && inputs[0][0];
    if (channelData) {
      this._buffer.push(new Float32Array(channelData));
      const bufferedSamples = this._buffer.reduce((sum, c) => sum + c.length, 0);
      if (bufferedSamples >= this._samplesPerBatch) {
        this._flush();
      }
    }
    return true; // keep processor alive
  }
}

registerProcessor("pcm-capture-processor", PCMCaptureProcessor);
