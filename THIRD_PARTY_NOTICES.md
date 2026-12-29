# Third-party notices

MOZHI's own source code is MIT-licensed (see [`LICENSE`](LICENSE)). MOZHI depends on and bundles
third-party components that retain their own licenses. This file is an informational summary, not
legal advice.

Windows bundles produced by `packaging/build_windows.ps1` include the full collected license texts
under `_internal/licenses/` (portable bundle) and `licenses/` (installer), with an index at
[`packaging/licenses/INDEX.md`](packaging/licenses/INDEX.md). The collector,
[`packaging/collect_licenses.py`](packaging/collect_licenses.py), regenerates that directory from
the installed build environment.

## Direct and notable runtime components

Versions below are from the tested local build environment (Python 3.14, Windows x64); the exact
resolved transitive set is recorded in `packaging/licenses/INDEX.md`.

| Component | Version tested | License | Role |
|---|---|---|---|
| [PySide6](https://pypi.org/project/PySide6/) / [shiboken6](https://pypi.org/project/shiboken6/) (`PySide6`, `PySide6-Essentials`, `PySide6-Addons`, `shiboken6`) | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only (used under LGPL-3.0) | Desktop UI toolkit |
| [sounddevice](https://pypi.org/project/sounddevice/) | 0.5.6 | MIT | Microphone capture (PortAudio) |
| [faster-whisper](https://pypi.org/project/faster-whisper/) | 1.2.1 | MIT | Speech recognition adapter |
| [CTranslate2](https://pypi.org/project/ctranslate2/) | 4.9.4 | MIT | Inference engine |
| [ONNX Runtime](https://pypi.org/project/onnxruntime/) | 1.32.0 | MIT (plus `ThirdPartyNotices.txt`) | VAD / ONNX model runtime |
| [NumPy](https://pypi.org/project/numpy/) | 2.4.4 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | Audio buffers |
| [psutil](https://pypi.org/project/psutil/) | 7.2.2 | BSD-3-Clause | Process info |
| [pywin32](https://pypi.org/project/pywin32/) | 311 | PSF License (bundled license files include LGPL-2.1 text) | Windows clipboard / window APIs |
| [huggingface-hub](https://pypi.org/project/huggingface-hub/) | 2.8.0 | Apache-2.0 | One-time model download |
| [tqdm](https://pypi.org/project/tqdm/) | 4.70.2 | MPL-2.0 AND MIT | Download/transcription progress bars |
| [PyAV](https://pypi.org/project/av/) | 19.1.0 | BSD-3-Clause | Audio decoding (faster-whisper dependency) |
| [tokenizers](https://pypi.org/project/tokenizers/) | 0.23.3 | Apache-2.0 | Whisper tokenizer |
| [Silero VAD](https://github.com/snakers4/silero-vad) | `silero_vad_v6.onnx` (bundled via faster-whisper) | MIT | Voice activity detection |
| [Whisper](https://github.com/openai/whisper) / [Systran faster-whisper models](https://huggingface.co/Systran) | `base.en` etc. | MIT (model cards) | Speech recognition weights (downloaded on demand, not bundled) |

### Transitive dependencies

The runtime dependency closure also includes: `anyio` 4.13.0 (MIT), `cffi` 2.1.1 (MIT-0),
`click` 8.5.1 (BSD-3-Clause), `colorama` 0.4.6 (BSD-3-Clause), `filelock` 4.7.0 (MIT),
`flatbuffers` 26.12.11 (Apache-2.0), `fsspec` 2026.9.0 (BSD-3-Clause), `h11` 0.16.0 (MIT),
`hf-xet` 1.8.2 (Apache-2.0), `httpcore2` 2.18.1 (BSD-3-Clause), `httpx2` 2.18.1 (BSD-3-Clause),
`idna` 3.22 (BSD-3-Clause), `packaging` 26.4 (Apache-2.0 OR BSD-2-Clause), `protobuf` 7.37.1
(BSD-3-Clause), `pycparser` 3.12 (BSD-3-Clause), `PyYAML` 6.0.3 (MIT), `truststore` 0.10.5
(MIT), and `typing-extensions` 4.15.0 (PSF-2.0). Some installed PySide6 add-on distributions
(`PySide6-Addons`, `PySide6-WebEngine`, `PySide6-PDF`) share Qt's LGPL/GPL/commercial licensing;
only modules actually imported by MOZHI are loaded at runtime. See
`packaging/licenses/INDEX.md` for the generated list and license file references.

## Qt / PySide6 LGPL-3.0 compliance notes

- PySide6, shiboken6, and the bundled Qt libraries are used under the **LGPL-3.0** option. The
  full license text ships as `packaging/licenses/LGPL-3.0.txt` and is copied into the portable
  bundle and installer.
- Qt libraries are dynamically linked as separate DLLs under `_internal/PySide6` (and Qt plugins
  under the PySide6/Qt plugin directories in the frozen app). Users can replace those DLLs with
  compatible builds to relink MOZHI with a modified Qt, as permitted by LGPL-3.0.
- MOZHI does not modify Qt or PySide6. Corresponding source for Qt and PySide6 is available from
  [qt.io](https://www.qt.io/) and [PySide6 upstream](https://code.qt.io/cgit/pyside/pyside-setup.git/).
- Qt is a trademark of The Qt Company Ltd.

## Model and asset notes

- **Whisper models** are not bundled with MOZHI source or installers. They are downloaded once
  from Hugging Face when the user chooses or first uses a model, then run fully offline.
- **Parakeet TDT 0.6B v2** by NVIDIA (CC-BY-4.0, https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2),
  in the int8 ONNX export published by the sherpa-onnx project. Downloaded only if the user picks it.
- **Silero VAD** (`silero_vad_v6.onnx`) ships inside the `faster-whisper` dependency and is
  included in the frozen Windows bundle; MOZHI does not download it separately.
- **Fonts** used in documentation/brand images are Microsoft Windows system fonts (Segoe UI,
  Segoe UI Semibold, Segoe UI Black, Consolas, Bahnschrift) used only to render MOZHI's own
  generated images; no font files are redistributed.
- MOZHI does not bundle, depend on, or call Ollama or any other LLM / text-generation runtime.
