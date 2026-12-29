<p align="center">
  <img src="docs/assets/brand-banner.png" alt="MOZHI — offline-first, privacy-first voice dictation for Windows" width="100%">
</p>

<h1 align="center">MOZHI</h1>

<p align="center">
  <strong>Speak. Release. Done.</strong><br>
  Offline-first, privacy-first voice dictation for Windows — clean, polished text in any app, without an account, cloud, telemetry, or LLM.
</p>

<p align="center">
  <a href="https://github.com/shri6426/mozhi/actions/workflows/ci.yml"><img src="https://github.com/shri6426/mozhi/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI status"></a>
  <a href="https://github.com/shri6426/mozhi/releases/latest"><img src="https://img.shields.io/github/v/release/shri6426/mozhi?color=ff5a2a" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-yellow.svg" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D4.svg" alt="Platform: Windows 10 and 11">
  <img src="https://img.shields.io/badge/python-3.10%2B-3776AB.svg" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/version-0.3.0-ff5a2a.svg" alt="Version 0.3.0">
  <img src="https://img.shields.io/badge/telemetry-none-success.svg" alt="No telemetry">
  <img src="https://img.shields.io/badge/LLM-none-6f42c1.svg" alt="No LLM">
</p>

---

**MOZHI** is a tiny, local voice studio for Windows. Hold a shortcut, speak, release — the
floating Flow Bar listens, Faster-Whisper transcribes on your CPU, deterministic rules clean up
the text, and the result is pasted into whatever app you were already using.

- **Your voice stays on your PC.** Audio is processed in memory and never uploaded.
- **No account, no cloud, no telemetry.** No sign-in, no sync, no analytics.
- **No LLM or local text-generation model.** Cleanup and writing styles are deterministic rules — no Ollama, llama.cpp, LM Studio, or remote prompts.
- **Free and open source.** MIT licensed, clean-room code, auditable end to end.

<p align="center">
  <img src="docs/screenshots/hub-studio-dark.png" alt="MOZHI Hub on the Dictate page, Ink theme" width="92%">
</p>

## Why MOZHI

| | |
|---|---|
| **Hold, speak, release** | Push-to-talk with four shortcut presets, or hands-free toggle. A tap shorter than 250 ms is ignored; hands-free auto-stops at 5 minutes. |
| **Clean, predictable text** | Five writing styles — Natural, Formal, Concise, Email, Casual — plus spoken punctuation, filler cleanup, self-correction handling, custom vocabulary, and automatic replacements. |
| **Local speech recognition** | Whisper or NVIDIA Parakeet, on your own processor. Finished phrases are transcribed while you are still talking, so long dictations are nearly ready when you let go. |
| **Privacy-shaped storage** | Searchable local history with `store`, `24h`, or `never` retention. `never` writes no transcripts to SQLite and purges existing rows; deleted pages are scrubbed from the WAL. |
| **Careful insertion** | Plain-text clipboard save/restore, Unicode typing fallback, rich clipboards left untouched, and guards for native password fields, elevated windows, MOZHI's own windows, and lost focus. |
| **Cancel with confidence** | Press `Esc` or lock your desktop while recording or transcribing, and MOZHI discards the result before insertion. |
| **A UI that feels good** | Your voice draws the page's own line as you speak and the words appear beneath it. Four themes, light/dark matched to Windows, six accents, and a small Flow Bar over your other apps. |
| **Windows-native packaging** | PyInstaller portable bundle, per-user Inno Setup installer, SHA-256 checksums, and bundled third-party license texts. |

## Screenshots

> All screenshots are rendered from synthetic demo data by [`tools/capture_screenshots.py`](tools/capture_screenshots.py) — no real transcripts, device names, or user data.

| Dark studio | Warm light |
|---|---|
| ![MOZHI Hub dark theme](docs/screenshots/hub-studio-dark.png) | ![MOZHI Hub light theme](docs/screenshots/hub-studio-light.png) |
| **Listening** | |
| ![Live waveform and words arriving](docs/screenshots/hub-listening.png) | |
| **History** | **Appearance** |
| ![History page with synthetic dictations](docs/screenshots/hub-history.png) | ![Theme and accent customization](docs/screenshots/hub-customize.png) |
| **Models** | **Settings** |
| ![Local speech model manager](docs/screenshots/hub-models.png) | ![Microphone, language, and privacy controls](docs/screenshots/hub-settings.png) |
| **About** | **Onboarding** |
| ![About page with brand mark and privacy story](docs/screenshots/hub-about.png) | ![First-run onboarding wizard](docs/screenshots/onboarding.png) |

## Install

### Option A — Download for Windows (easiest, no Python needed)

Download the latest release from **[GitHub Releases](https://github.com/shri6426/mozhi/releases/latest)**:

- **`MOZHI-0.3.0-windows-x64-setup.exe`** — per-user installer (no admin rights required). Installs to `%LOCALAPPDATA%\Programs\MOZHI` and preserves `%LOCALAPPDATA%\MOZHI` data and models on uninstall.
- **`MOZHI-0.3.0-windows-x64-portable.zip`** — unzip anywhere and run `MOZHI.exe`.
- **`SHA256SUMS.txt`** — verify checksums with `Get-FileHash`.

> [!NOTE]
> Windows builds are **unsigned** for now, so Windows SmartScreen may show a warning on first launch (*More info → Run anyway*) until a code-signing certificate is configured.

### Option B — Install directly from GitHub with pip

Requires **Windows 10/11** and **Python 3.10+**.

```powershell
python -m pip install git+https://github.com/shri6426/mozhi.git
python -m mozhi
```

### Option C — Run from source

Requires **Windows 10/11** and **Python 3.10+** (developed and tested on Python 3.14; CI runs 3.12 and 3.14).

```powershell
git clone https://github.com/shri6426/mozhi.git
cd mozhi
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python -m mozhi
```

The first launch walks through microphone setup and downloads the speech model you
pick (Whisper `base.en`, ~142 MB, by default) into `%LOCALAPPDATA%\MOZHI\models`. You can download or switch models later from the
**Models** page. After the one-time model download, dictation runs fully offline.

### Option D — Build the Windows bundle and installer locally

Requires Windows x64, 64-bit Python 3.10+, network access for build tools, and
[Inno Setup 6](https://jrsoftware.org/isinfo.php) for the installer step (the portable zip is still
built without it).

```powershell
python -m pip install -e ".[build]"
powershell -NoProfile -ExecutionPolicy Bypass -File packaging\build_windows.ps1
```

The script runs the unit tests, collects third-party license texts, builds a PyInstaller `onedir`
bundle, checks that license texts are present and removed LLM modules are absent, verifies the
bundle with `MOZHI.exe --self-test`, and writes:

- `dist\MOZHI-<version>-windows-x64-portable.zip`
- `dist\MOZHI-<version>-windows-x64-setup.exe` (when Inno Setup is found)
- `dist\SHA256SUMS.txt`

The installer is per-user (`%LOCALAPPDATA%\Programs\MOZHI`), needs no admin rights, and preserves
`%LOCALAPPDATA%\MOZHI` data and models on uninstall.

> [!NOTE]
> Pushing a `v*` tag that matches `mozhi.__version__` runs
> [`.github/workflows/release.yml`](.github/workflows/release.yml) to build, attest, and attach the
> artifacts to a GitHub Release. Maintainers: see [`docs/RELEASING.md`](docs/RELEASING.md).

## How to dictate

| Action | Default shortcut | Notes |
|---|---|---|
| Push-to-talk | Hold `Win + Shift` | Wait for **Listening…**, speak, release. Taps under 250 ms are ignored. |
| Hands-free | `Win + Shift + Space` | Press to start, press again to stop. Double-tap within 450 ms cancels. Auto-stops at 5 minutes. |
| Cancel | `Esc` | Works while recording or processing; an insertion already sent cannot be recalled. |
| Toggle from UI | Voice Orb or tray | Starts/stops the same hands-free mode. |
| Show MOZHI | Launch it again | A second launch focuses the existing Hub or onboarding window. |

Shortcut presets in **Settings**: `Win + Shift` (default), `Ctrl + Win`, `Ctrl + Alt`,
`Alt + Shift`. Each preset's hands-free chord adds `Space`. Changing shortcuts mid-dictation is
deferred until the active session finishes so the key-up is never dropped.

After each dictation the Hub shows raw and final text, and the final text is saved to History
subject to your retention setting. Text is inserted into the window that was focused when you
started recording. MOZHI blocks insertion into native Windows password controls (including a
focused child control of the foreground window), elevated targets unless MOZHI is elevated too,
and its own windows. Web/Electron password boxes are not reliably detectable — avoid dictating
into password fields in browsers.

**No text appearing?** Open **Settings → Microphone**, pick another input device, and press
**Test**. It should say *Sounds good* while you speak. Laptop mic arrays can take about half a
second to wake up, so pause briefly after pressing the shortcut. More help in the
[FAQ](docs/FAQ.md).

## Writing styles

| Style | What it does |
|---|---|
| **Natural** | Clean punctuation and filler removal while keeping your natural voice. |
| **Formal** | Expands unambiguous contractions, upgrades casual phrases, and removes slang and fillers. |
| **Concise** | Trims hedging and wordy boilerplate for crisp, direct sentences. |
| **Email** | Formal tone with clean paragraph breaks around greetings and sign-offs. |
| **Casual** | Minimal cleanup — strips only hesitation sounds and keeps relaxed phrasing. |

All styles are deterministic and preserve meaning; ambiguous phrases such as `root cause`,
`kind of`, `sort of`, and `a bit of` are left alone. There is no LLM or local text-generation
model anywhere in MOZHI.

## Models

All models run locally on CPU (`int8`) by default. For Whisper models the device preference can be
set to `auto`, `cpu`, or `cuda`. Models are downloaded from Hugging Face only when you choose or
first use them.

| Model | Size | Language | Speed | Accuracy | Best for |
|---|---|---|---|---|---|
| `parakeet-tdt-0.6b-v2` | ~661 MB | English | Very fast | Best | Most accurate English, ~1 GB memory; ignores the vocabulary list |
| `tiny.en` | ~75 MB | English | Fastest | Basic | Very old CPUs |
| `base.en` | ~142 MB | English | Very fast | Good | Lightweight default |
| `small.en` | ~464 MB | English | Fast | High | Recommended upgrade for accents and technical words |
| `distil-small.en` | ~332 MB | English | Very fast | High | Near-`small.en` accuracy, faster |
| `medium.en` | ~1.5 GB | English | Moderate | Very high | Fast CPUs or GPU |
| `distil-medium.en` | ~790 MB | English | Fast | Very high | Accuracy-to-speed balance |
| `tiny` | ~75 MB | Multilingual | Fastest | Basic | Ultra-lightweight multilingual |
| `base` | ~145 MB | Multilingual | Very fast | Good | Everyday multilingual |
| `small` | ~466 MB | Multilingual | Fast | High | Hinglish, UK/US, and accented English |
| `medium` | ~1.5 GB | Multilingual | Moderate | Very high | Strong multilingual accuracy |
| `large-v3-turbo` | ~1.6 GB | Multilingual | Moderate | Best | GPU ideal |

Model downloads can be removed at any time by deleting
`%LOCALAPPDATA%\MOZHI\models`.

## Privacy at a glance

MOZHI is designed so your voice and text never leave your machine.

- **No account, cloud, or telemetry.** `HF_HUB_DISABLE_TELEMETRY=1` and `DO_NOT_TRACK=1` are set at startup.
- **Audio stays in memory.** Recordings are never written to disk or uploaded; they are discarded after transcription or cancellation.
- **Local data lives under `%LOCALAPPDATA%\MOZHI`:**
  - `models\` — downloaded Whisper model files
  - `data\mozhi.sqlite` — settings, history, dictionary, and snippets
  - `logs\mozhi.log` — privacy-safe diagnostics (state changes, timings, input levels; never transcript text, clipboard contents, or window titles)
- **Retention is enforced for real.** `store` keeps history locally, `24h` deletes older rows, and `never` never writes transcripts to SQLite while purging rows left from an older setting. Deletions use SQLite `secure_delete`, and WAL pages are checkpointed and truncated.
- **Clipboard safety.** Only empty or plain-text clipboards are saved and restored; rich clipboards (images, files, HTML, RTF) are left untouched and MOZHI types the text instead. Restore is skipped if another app changes the clipboard during the paste. Temporary paste clips and automatic no-target copies are always marked private, excluding them from Windows clipboard history and cloud sync where supported.
- **Network use is limited to one-time speech model downloads from Hugging Face**, triggered by your action. The Silero VAD ONNX asset ships inside the `faster-whisper` dependency and is bundled in the frozen build; MOZHI does not download it separately.
- **Desktop lock protection.** Locking Windows or ending the session cancels an in-flight dictation so text is never pasted into whatever gains focus afterwards.

Read the full [Privacy Guide](docs/PRIVACY.md) and [Security Policy](SECURITY.md).

## Architecture

```mermaid
flowchart LR
    subgraph Input
        HK["Global hotkey hook<br/>Win + Shift / hands-free"]
        LOCK["Windows session-lock watcher"]
        UI["Hub · Tray · Flow Bar"]
    end

    subgraph Core["Core pipeline (event bus + worker thread)"]
        ORC["Orchestrator<br/>Idle → Arming → Recording → Finalizing → Transcribing → Editing → Inserting → Idle"]
        ASR["Faster-Whisper<br/>CTranslate2 + Silero VAD"]
        EDT["Deterministic editor<br/>rules + writing style + dictionary"]
    end

    subgraph Output
        INS["Inserter<br/>clipboard/typing + safety guards"]
        DB[("SQLite<br/>%LOCALAPPDATA%/MOZHI/data")]
    end

    HK --> ORC
    LOCK --> ORC
    UI --> ORC
    ORC --> ASR --> EDT --> INS
    EDT -. "result / history / logs" .-> UI
    UI --> DB
```

The orchestrator runs on a dedicated pipeline thread; Esc and desktop-lock signals latch a
thread-safe cancel flag on the publisher thread and are re-checked before insertion. The Hub and
Flow Bar receive events on the Qt main thread. See [Architecture](docs/ARCHITECTURE.md) for the
full component map, threading model, and safety invariants.

## Tests

```powershell
python tests/test_core.py
python -m mozhi --self-test
```

The unit suite covers the rules engine, deterministic editor, writing styles, storage and
retention (including `never` mode and WAL scrubbing), search escaping, orchestrator state machine
and cancellation paths, hotkey chord logic and callback ABI, Win32 input struct layout, clipboard
safety and private clipboard formats, focused-child password detection, model download/load
behavior, desktop-lock message mapping, async diagnostics, single-instance focus signalling, and
self-test checks. CI runs the suite on Windows with Python 3.12 and 3.14.

You can verify an installed or frozen build without touching the microphone, clipboard, hotkeys,
or single-instance mutex:

```powershell
python -m mozhi --self-test
MOZHI.exe --self-test
```

## Project structure

```text
mozhi/
├─ mozhi/
│  ├─ app.py          composition root, model manager, lifecycle
│  ├─ audio/          microphone capture, resampling, devices, chime
│  ├─ speech/         Whisper and Parakeet engines, live transcription, model catalogue
│  ├─ editing/        cleanup rules, writing styles, deterministic formatter
│  ├─ core/           orchestrator state machine, event bus, state, errors
│  ├─ hotkeys/        low-level keyboard hook and shortcut presets
│  ├─ insert/         clipboard/typing insertion, focus and safety guards
│  ├─ platform/       Win32 bindings, app paths, privacy-safe diagnostics
│  ├─ storage/        SQLite schema, repositories, retention
│  └─ ui/             Hub, onboarding, Flow Bar, tray, theme, icons
├─ packaging/         PyInstaller entry point, Inno Setup script, build script,
│                     brand/icon generators, third-party license texts
├─ docs/              privacy, architecture, FAQ, releasing, screenshots, assets
├─ tools/             synthetic screenshot generator, release-notes builder
├─ tests/test_core.py unit and ABI regression tests
├─ MOZHI.spec         PyInstaller bundle definition
└─ pyproject.toml     package metadata and dependencies
```

## Known limitations and roadmap

- **Unsigned Windows builds.** No code-signed public release yet; SmartScreen may warn on local or CI builds.
- **Windows only.** The hotkey hook, insertion layer, and session-lock watcher use Win32 APIs.
- **Preset shortcuts only.** Shortcuts are chosen from four presets; a full custom chord recorder is not implemented yet.
- **Web/Electron password fields.** Native Windows password controls are blocked, but browser and Electron password inputs are not reliably detectable.
- **English-first rules.** Writing styles and cleanup rules are tuned for English; multilingual Whisper models transcribe other languages, but deterministic style transformations may be limited.
- **No LLM polish.** Editing is deterministic rules and style transformations by design — not free-form rewriting.

See the [FAQ](docs/FAQ.md) for common questions and [CHANGELOG.md](CHANGELOG.md) for release history.

## Contributing

Contributions are welcome — bug reports, docs, tests, UI polish, and focused features. Please read
[CONTRIBUTING.md](CONTRIBUTING.md) and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) first. For security
or privacy issues, follow [SECURITY.md](SECURITY.md) instead of opening a public issue.

Good first stops:

- [Architecture](docs/ARCHITECTURE.md) — how the pieces fit together
- [Releasing](docs/RELEASING.md) — versioning, build, and release checklist
- [FAQ](docs/FAQ.md) — setup, models, privacy, troubleshooting

## License

MOZHI source code is released under the [MIT License](LICENSE).
Third-party components retain their own licenses — see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and the bundled license texts index in
[`packaging/licenses/INDEX.md`](packaging/licenses/INDEX.md). Built Windows bundles include the
license texts under `licenses/`.
