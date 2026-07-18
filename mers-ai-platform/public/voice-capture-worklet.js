class VoiceCaptureProcessor extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.targetSampleRate = options.processorOptions?.targetSampleRate ?? 16000;
    this.chunkSamples = options.processorOptions?.chunkSamples ?? 1600;
    this.sourceBuffer = [];
    this.outputBuffer = [];
    this.nextSourceIndex = 0;
    this.enabled = false;
    this.epoch = 0;

    this.port.onmessage = (event) => {
      if (event.data?.type === "configure" && event.data.targetSampleRate) {
        this.targetSampleRate = event.data.targetSampleRate;
        this.reset(event.data.epoch ?? this.epoch);
      } else if (event.data?.type === "enable") {
        this.reset(event.data.epoch);
        this.enabled = true;
      } else if (event.data?.type === "disable") {
        this.enabled = false;
        this.reset(event.data.epoch);
      } else if (event.data?.type === "reset") {
        this.enabled = false;
        this.reset(event.data.epoch);
      }
    };
  }

  reset(epoch) {
    this.epoch = Number.isInteger(epoch) ? epoch : this.epoch + 1;
    this.sourceBuffer = [];
    this.outputBuffer = [];
    this.nextSourceIndex = 0;
  }

  process(inputs) {
    const input = inputs[0]?.[0];
    if (!this.enabled || !input) return true;
    const frameEpoch = this.epoch;

    for (let index = 0; index < input.length; index += 1) {
      this.sourceBuffer.push(input[index]);
    }

    const ratio = sampleRate / this.targetSampleRate;
    while (this.nextSourceIndex + 1 < this.sourceBuffer.length) {
      const lowerIndex = Math.floor(this.nextSourceIndex);
      const fraction = this.nextSourceIndex - lowerIndex;
      const sample =
        this.sourceBuffer[lowerIndex] * (1 - fraction) +
        this.sourceBuffer[lowerIndex + 1] * fraction;
      this.outputBuffer.push(sample);
      this.nextSourceIndex += ratio;
    }

    const consumed = Math.floor(this.nextSourceIndex);
    if (consumed > 0) {
      this.sourceBuffer = this.sourceBuffer.slice(consumed);
      this.nextSourceIndex -= consumed;
    }

    while (
      this.enabled &&
      this.epoch === frameEpoch &&
      this.outputBuffer.length >= this.chunkSamples
    ) {
      const samples = this.outputBuffer.splice(0, this.chunkSamples);
      const pcm = new Int16Array(samples.length);
      for (let index = 0; index < samples.length; index += 1) {
        const value = Math.max(-1, Math.min(1, samples[index]));
        pcm[index] = value < 0 ? value * 0x8000 : value * 0x7fff;
      }
      this.port.postMessage(
        { type: "audio", epoch: frameEpoch, buffer: pcm.buffer },
        [pcm.buffer]
      );
    }

    return true;
  }
}

registerProcessor("voice-capture", VoiceCaptureProcessor);
