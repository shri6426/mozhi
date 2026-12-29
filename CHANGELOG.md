# Changelog

All notable changes to MOZHI are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.3.0] - 2026-12-29

### Fixed

- **Model downloads from the app always reported failure.** Files were saved outside the folder
  layout that MOZHI checks, so onboarding and the Models page could never finish.
- Pressing the shortcut before a model is ready now says so instead of recording and failing.
- Whisper's fallback checks never ran because only one temperature was configured, so looping
  text could be inserted. Runs of stray punctuation after a sentence are removed too.
- Vocabulary terms were sent to Whisper twice.

### Changed

- Redesigned Hub, onboarding, and Flow Bar. The Flow Bar waveform now shows real microphone levels.
- Shortcut choice moved from Customize (now Appearance) to Settings.
- The model is run once at startup, so the first dictation is no longer the slowest.
- Processor threads match physical cores.

### Added

- Live transcription: finished phrases are transcribed while you talk (Settings, Speech).
- Parakeet English speech model.
- Match Windows light and dark mode; 20 more languages in the picker, including Tamil.
- Download progress.
- `tools/release_notes.py` renders GitHub Release bodies from the matching `CHANGELOG.md`
  section with download, checksum, attestation, and install instructions; the release workflow
  uses it in the publish job.

## [0.2.0] - 2026-12-27

### Added

- App-wide visual polish: consistent page header lockups, branded tray icon and menu, centered
  idle Flow Bar dot, shared Flow Bar sizing/labels, History and Dictionary empty states, disabled
  and hover states for buttons/table actions, themed combo chevrons and checkmarks, local
  history time/method formatting, checkable preview state controls, and dark-text contrast on
  bright accents.
- Rewritten onboarding wizard (step dots, model notes, checkable style chips, finish hero) that
  defaults to `base.en` and accepts injected synthetic device lists.
- Rebranded About page with brand mark hero, feature pills, How It Works and Privacy cards, and
  stack/license summary.
- Real Windows session-lock/shutdown watcher (`mozhi/ui/session_watch.py`) registered through WTS
  session notifications and a Qt native event filter.
- Synthetic demo screenshot generator (`tools/capture_screenshots.py`) and brand/social assets
  (`docs/assets/`, `packaging/make_brand_assets.py`).
- Documentation set: `docs/PRIVACY.md`, `docs/ARCHITECTURE.md`, `docs/FAQ.md`,
  `docs/RELEASING.md`, and a restructured `README.md` with badges, screenshot gallery, model
  table, privacy summary, and architecture diagram.
- Third-party license collection (`packaging/collect_licenses.py`,
  `packaging/licenses/`) with full license texts bundled in the portable app and installer,
  including LGPL-3.0 for Qt/PySide6 and vendored extras for CTranslate2 and tokenizers.
- Build-time guards that fail if bundled license texts are missing or removed LLM modules
  (`llm.py` / `prompts.py`) reappear in the frozen app.
- CI and release hardening: `actions/checkout@v7`, `actions/setup-python@v7`, pip check,
  compileall and source self-test in CI; two-job release workflow with read-only build job,
  tag/version validation, SLSA provenance attestation (`actions/attest@v4`), pinned Inno Setup
  6.7.3, and a write-scoped publish job.
- Grouped Dependabot updates and issue-template contact links for private security reporting and
  the FAQ.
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

- Model downloads now use `faster_whisper.utils.download_model` only (no throwaway
  `WhisperModel` construction); the active transcriber is warmed only when its model matches, and
  the Models page no longer claims a model is active if a dictation started mid-download.
- `is_downloaded()` now requires a complete snapshot: non-empty `model.bin`, `config.json`,
  `tokenizer.json`, and a `vocabulary.txt`/`vocabulary.json` file.
- Retention is enforced at startup and immediately when the setting changes; `save_with_retention`
  centralizes history writes, skips SQLite entirely for `never`, and checkpoints/truncates the WAL
  after deletions. Clear all is disabled when history is empty.
- Shortcut preset changes made during an active hold or hands-free session are deferred and
  applied once the orchestrator returns to idle; `HotkeyService.set_chords` refuses mid-session
  changes so a key-up is never dropped.
- Native password-target detection now checks both the foreground window and its focused child
  control via `GetGUIThreadInfo`; temporary paste clips are always marked private even when
  clipboard restore is disabled, and automatic no-target copies are private too.
- Cancellation latches only during a live cancellable session, so a desktop lock while idle no
  longer cancels the next dictation; cancellation is re-checked immediately before insertion.
- History search escapes `%` and `_` as literals; dictionary and snippet upserts return the
  authoritative row id.
- DPI awareness now uses the Per-Monitor V2 context pointer with fallback; single-instance mutex
  handling uses a 64-bit-safe HANDLE, `use_last_error`, and `ERROR_ALREADY_EXISTS`.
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

- Unused `UPDATE_FAILED` error entry and stale documentation references to removed VAD-only or
  auto-update behavior.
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
