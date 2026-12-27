# Contributing to MOZHI

Thanks for your interest in improving MOZHI. This project is an offline-first,
privacy-first Windows dictation app, and contributions of all sizes are welcome:
bug reports, documentation fixes, tests, UI polish, and focused features.

## Ground rules

1. **Be respectful.** Read and follow the [Code of Conduct](CODE_OF_CONDUCT.md).
2. **Keep it clean-room.** Do not copy code, assets, branding, prompts, or other
   protected material from proprietary dictation products or other projects
   unless the material is clearly licensed for reuse and properly attributed.
3. **Protect privacy.** Do not add telemetry, analytics, accounts, or cloud
   dependencies. Audio must never leave the machine, diagnostic logs must never
   include transcript text, clipboard contents, or window titles, and editing
   must stay deterministic and offline with no LLM/text-generation integration.
4. **No secrets or personal data.** Never commit API keys, tokens, personal
   paths, email addresses, names from your own dictionary, logs, databases,
   models, or audio recordings.

## Development setup

Requirements: Windows 10/11 and Python 3.10+ (developed on Python 3.14; CI runs Python 3.12
and 3.14).

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python -m mozhi
```

The first run downloads the Whisper model into `%LOCALAPPDATA%\MOZHI\models`.
Tests do not require a microphone, model download, or network access.

## Running tests

```powershell
python -m compileall -q mozhi packaging tests tools
python tests/test_core.py
python -m mozhi --self-test
```

You can also run the test functions with pytest:

```powershell
pytest tests/test_core.py
```

Please add or update a test in `tests/test_core.py` whenever you fix a bug or
change behavior in the rules engine, state machine, hotkeys, insertion logic,
storage layer, CLI/packaging helpers, session-lock handling, or diagnostics.
Tests must not require a microphone, network access, real clipboard contents, or
personal files.

To regenerate README screenshots after a UI change, run
`python tools/capture_screenshots.py`. It renders synthetic demo data off-screen
with injected device names and never touches the microphone, clipboard, hotkeys,
network, or `%LOCALAPPDATA%\MOZHI`.

To check a local frozen build or Windows installer, see
[`docs/RELEASING.md`](docs/RELEASING.md) and run `MOZHI.exe --self-test`.

## Where things live

| Area | Path |
|---|---|
| Composition root, model manager | `mozhi/app.py` |
| Orchestrator state machine, events, errors | `mozhi/core/` |
| Microphone capture and devices | `mozhi/audio/` |
| Whisper wrapper and model catalog (Silero VAD comes bundled with faster-whisper) | `mozhi/speech/` |
| Cleanup rules, writing styles, deterministic formatter | `mozhi/editing/` |
| Global hotkey hook and presets | `mozhi/hotkeys/` |
| Clipboard/typing insertion | `mozhi/insert/` |
| Win32 bindings, paths, diagnostics | `mozhi/platform/` |
| SQLite schema, repositories, retention | `mozhi/storage/` |
| Hub, onboarding, Flow Bar, tray, theme | `mozhi/ui/` |
| PyInstaller/Inno Setup packaging, license collection, brand assets | `packaging/` |
| Privacy, architecture, FAQ, release docs, screenshots | `docs/` |
| Synthetic screenshot generator | `tools/capture_screenshots.py` |
| Tests | `tests/test_core.py` |

## Coding guidelines

- Match the existing style: `from __future__ import annotations`, type hints on
  public functions, dataclasses for config/state, and clear module docstrings.
- Keep the low-level keyboard hook callback fast and non-blocking. Pipeline and
  UI work belongs on the pipeline worker or Qt main thread.
- Never log transcript text, clipboard contents, window titles, or raw audio.
- Preserve the raw transcript; cleanup and style transformations must be
  deterministic and toggleable where practical.
- Do not add Ollama, LLM, or local text-generation integrations; editing must
  remain deterministic and offline.
- Avoid adding dependencies unless they are necessary, maintained, and
  license-compatible with MIT distribution. When adding or updating a
  dependency, run `python packaging/collect_licenses.py` to refresh
  `packaging/licenses/`, and update `THIRD_PARTY_NOTICES.md` (including any
  vendored license file needed under `packaging/licenses/extra/`).
- Keep branding and docs assets reproducible with `packaging/make_brand_assets.py`
  and `tools/capture_screenshots.py`; do not commit real user screenshots,
  device names, transcripts, or logs.
- Keep UI text neutral and free of personal information.

## Submitting a pull request

1. Open an issue first for large or behavior-changing work so the approach can
   be discussed.
2. Keep pull requests focused; separate refactors from behavior changes when
   possible.
3. Update `README.md`, relevant `docs/`, and `CHANGELOG.md` when user-facing
   behavior or setup changes.
4. Confirm `python tests/test_core.py` and `python -m mozhi --self-test` pass,
   and describe any manual testing (especially for hotkeys, microphone capture,
   text insertion, or packaging).
5. Complete the pull-request checklist.

Maintainers cutting a release should follow [`docs/RELEASING.md`](docs/RELEASING.md).

## Reporting bugs and requesting features

Use the GitHub issue templates. For bug reports, include your Windows version,
Python version, MOZHI version, microphone/model details, and relevant
privacy-safe lines from `%LOCALAPPDATA%\MOZHI\logs\mozhi.log`. Remove any
personal information before posting.

**Do not report security vulnerabilities in public issues.** See
[SECURITY.md](SECURITY.md).

## License

By contributing, you agree that your contributions are licensed under the
[MIT License](LICENSE), the same license as the rest of the project. No
contributor license agreement is required.
