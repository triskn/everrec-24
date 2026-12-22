# Components and credits

- [Silero VAD](https://github.com/snakers4/silero-vad) 6.2.0 detects voice. [Silero license](../src/Silero-LICENSE).
- [ONNX Runtime](https://github.com/microsoft/onnxruntime) 1.20.1 runs the detector on the Pocket CPU. The setup tool verifies the Linux ARM64 wheel and keeps its LICENSE and ThirdPartyNotices files on Pocket.
- [Lucide](https://lucide.dev/) 0.468.0 supplies inline icons. [Icon license and attribution](lucide-license.txt).
- [FFmpeg](https://ffmpeg.org/) and the PulseAudio-compatible utilities are expected on Pocket. The repository does not ship those binaries.
- TiinyOS provides the model endpoints. This repository contains no Qwen model weights or Tiiny API keys.

The [package lock](../src/lock.json) records the two distribution URLs and checksums. Each third-party notice applies to its own component.
