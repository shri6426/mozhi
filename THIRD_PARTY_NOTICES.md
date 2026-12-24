# Third-party notices

MOZHI's own source is MIT-licensed (see `LICENSE`). MOZHI bundles or depends on
the following third-party components. Each retains its own license; this file is
an informational summary, not legal advice. License strings below are taken from
the installed package metadata at build time — verify against upstream before
redistributing a bundled installer.

| Component | Version tested | License | Role |
|---|---|---|---|
| [PySide6 / shiboken6](https://pypi.org/project/PySide6/) | 6.12.1 | LGPL-3.0 / commercial (Qt) | Desktop UI toolkit |
| [sounddevice](https://pypi.org/project/sounddevice/) | 0.5.6 | MIT | Microphone capture (PortAudio) |
| [faster-whisper](https://pypi.org/project/faster-whisper/) | 1.2.1 | MIT | Speech recognition adapter |
| [CTranslate2](https://pypi.org/project/ctranslate2/) | 4.9.4 | MIT | Inference engine |
| [ONNX Runtime](https://pypi.org/project/onnxruntime/) | 1.32.0 | MIT | VAD inference |
| [NumPy](https://pypi.org/project/numpy/) | 2.4.4 | BSD-3-Clause | Audio buffers |
| [psutil](https://pypi.org/project/psutil/) | 7.2.2 | BSD-3-Clause | Process info |
| [pywin32](https://pypi.org/project/pywin32/) | 311 | PSF License | Windows clipboard / window APIs |
| [huggingface-hub](https://pypi.org/project/huggingface-hub/) | 2.8.0 | Apache-2.0 | One-time model download |
| [tqdm](https://pypi.org/project/tqdm/) | 4.70.2 | MPL-2.0 AND MIT | Download/transcription progress bars |
| [PyAV](https://pypi.org/project/av/) | 19.1.0 | BSD-3-Clause | Audio decoding (faster-whisper dependency) |
| [tokenizers](https://pypi.org/project/tokenizers/) | 0.23.3 | Apache-2.0 | Whisper tokenizer |
| [Silero VAD](https://github.com/snakers4/silero-vad) | ONNX model | MIT | Voice activity detection |
| [Whisper](https://github.com/openai/whisper) / [Systran faster-whisper models](https://huggingface.co/Systran) | base.en etc. | MIT (model cards) | Speech recognition weights (downloaded on demand) |

## Notes

- **PySide6 (Qt)** is used under its LGPL-3.0 option. A redistributed binary
  installer must comply with LGPL (dynamic linking, ability to relink, license
  text). Source-only distribution via `pip install -e .` needs no extra steps.
- **Whisper models** are not bundled with MOZHI. They are downloaded once from
  Hugging Face by the user's explicit action (onboarding / Models tab) and then
  run fully offline.
- **Silero VAD** (`silero_vad_v6.onnx`) ships inside the `faster-whisper`
  dependency and is included in the frozen Windows bundle; MOZHI does not
  download it separately.
- **Ollama** is optional and not bundled; MOZHI only talks to a loopback
  (`127.0.0.1`) Ollama server when the user enables LLM polish.
