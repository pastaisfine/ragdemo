class VoicePlaybackProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.playbackId = null;
    this.chunks = [];
    this.offset = 0;
    this.ended = false;
    this.drained = false;

    this.port.onmessage = (event) => {
      const message = event.data;
      if (message?.type === "start") {
        this.playbackId = message.playbackId;
        this.chunks = [];
        this.offset = 0;
        this.ended = false;
        this.drained = false;
      } else if (message?.type === "audio" && message.buffer && this.playbackId) {
        this.chunks.push(new Int16Array(message.buffer));
      } else if (message?.type === "end" && message.playbackId === this.playbackId) {
        this.ended = true;
      } else if (message?.type === "cancel") {
        this.playbackId = null;
        this.chunks = [];
        this.offset = 0;
        this.ended = false;
        this.drained = false;
      }
    };
  }

  process(_inputs, outputs) {
    const output = outputs[0]?.[0];
    if (!output) return true;
    output.fill(0);

    let outputIndex = 0;
    while (outputIndex < output.length && this.chunks.length) {
      const chunk = this.chunks[0];
      const available = chunk.length - this.offset;
      const count = Math.min(output.length - outputIndex, available);
      for (let index = 0; index < count; index += 1) {
        output[outputIndex + index] = chunk[this.offset + index] / 0x8000;
      }
      outputIndex += count;
      this.offset += count;
      if (this.offset >= chunk.length) {
        this.chunks.shift();
        this.offset = 0;
      }
    }

    if (
      this.playbackId &&
      this.ended &&
      !this.drained &&
      this.chunks.length === 0
    ) {
      this.drained = true;
      this.port.postMessage({ type: "drained", playbackId: this.playbackId });
    }
    return true;
  }
}

registerProcessor("voice-playback", VoicePlaybackProcessor);
