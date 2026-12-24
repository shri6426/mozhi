# Changelog

All notable changes to MOZHI are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Open-source project files: contributing guide, code of conduct, security
  policy, issue and pull-request templates, CI workflow, and Dependabot config.
- Package metadata for MIT licensing, supported Python versions, bundled UI SVG
  assets, and project URLs.
- Top-level crash handler in `main()`: startup failures now show a visible
  error dialog (with traceback) instead of crashing silently.
- Clear "Install from GitHub" instructions in `README.md` (editable checkout
  and `pip install git+https://...`).
- Windows packaging: `MOZHI.spec`, `packaging/mozhi_entry.py`,
  `packaging/MOZHI.iss` (per-user Inno Setup installer),
  `packaging/build_windows.ps1` (portable zip, installer, SHA-256 sums), a
  `build` optional dependency, and a tag-triggered `release.yml` workflow.
- CLI flags: `python -m mozhi --version`, `--help`, and `--self-test` (also
  available in the frozen `MOZHI.exe`) for smoke-testing packaged builds.
- Launching MOZHI while it is already running now signals the first instance to
  show/raise its Hub (or active onboarding dialog) and exits.
- Clipboard safety: temporary paste clips are marked with Windows registered
  formats that exclude them from clipboard history and cloud clipboard sync
  where supported.
- `[project.optional-dependencies]` build extra and README instructions for
  building an unsigned local Windows installer.
- Branded MOZHI app icon (`mozhi/ui/mozhi.ico`, generated from the Hub
  `BrandMark` design) wired into the Hub window, PyInstaller executable, and
  Inno Setup installer.

### Changed

- Replaced local-machine setup paths and personal example names in the UI and
  documentation with portable, generic examples.
- Added `[project.urls]` to `pyproject.toml`.
- Onboarding now defaults to `base.en` (~140 MB), matching the README and
  app default, instead of `small.en`; the note still recommends `small.en` for
  stronger accuracy.
- Formal/concise styles no longer rewrite ambiguous phrases such as
  `root cause`, `kind of`, `sort of`, `a bit of`, or emphatic `literally`.
  Only unambiguous reductions (`cuz`, `'cause`, ...) expand to `because`, and
  discourse fillers are removed only when comma-set-off.
- Password-field claims now refer to native Windows password controls;
  web/Electron password boxes are explicitly documented as not reliably
  detectable.
- README and UI copy now explain the plain-text-only clipboard save/restore
  policy and the new local installer build path.
- Diagnostic logging now enqueues lines in memory and writes them on a
  dedicated daemon thread, so the low-level keyboard hook never blocks on disk
  I/O.

### Fixed

- Moved `[project.urls]` to the end of the `[project]` metadata so
  `keywords`, `classifiers`, and `dependencies` remain valid project fields.
  This fixes the CI install step failing on a fresh `pip install -e .`.
- Spoken-punctuation rules no longer corrupt ordinary prose such as
  `The training period was hard.`, `This is a comma-separated list.`, or
  `We are launching a new line of products.`
- Clipboard insertion no longer destroys rich/non-text clipboards (images,
  files, HTML, RTF): those clipboards are left untouched and text is typed
  instead; restore is skipped if another app changes the clipboard during the
  paste.
- Pressing `Esc` or locking the desktop while transcription/editing is in
  progress now aborts the pipeline and prevents the result from being inserted;
  previously the event waited behind the busy worker and was ignored after the
  text was already inserted.
- Windowed/frozen launches guard against `sys.stdout` / `sys.stderr` being
  `None`, preventing background-thread diagnostic prints from raising.
- Removed the unused standalone `mozhi.speech.vad.SileroVad` helper and its
  unused app instance; transcription already uses Faster-Whisper's bundled
  Silero VAD asset. README, SECURITY, and third-party notices now describe that
  accurately instead of claiming a separate GitHub VAD download.

### Removed

- Optional Ollama / local-LLM polish (`mozhi/editing/llm.py`, prompt templates,
  the Hub "Local AI Polish" settings panel, `LLM_UNAVAILABLE`, and `llm_*`
  settings defaults). Editing is now deterministic and offline with no LLM or
  local text-generation model; legacy `llm_*` rows in existing databases are
  ignored.

## [0.1.0] - 2026-12-24

### Added

- Initial public open-source release of MOZHI, an offline-first,
  privacy-first Windows dictation app.
- Push-to-talk (`Win + Shift` default), hands-free mode, Esc cancel, and
  selectable shortcut presets.
- Local Faster-Whisper transcription with Silero VAD, audio preprocessing,
  hotwords, beam search, and hallucination guard.
- Deterministic transcript cleanup, writing styles, custom vocabulary, and
  automatic replacement rules.
- Hub UI with Dictate, History, Dictionary, Customize, Models, Settings, and
  About pages, plus onboarding, tray controls, themes/accents, and Flow Bar.
- Clipboard/typing insertion with focus capture, clipboard restore, and
  password/elevation guards.
- Optional loopback-only Ollama polish and local SQLite history with retention
  controls.
- MIT License and third-party notices.

### Changed

- Renamed the application from its early working name to MOZHI, with a one-time
  migration of local data and models.
