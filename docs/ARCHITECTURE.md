# MOZHI Architecture

MOZHI is a single-process Windows desktop app built with Python and PySide6. It keeps the
latency-critical dictation pipeline off the Qt UI thread, uses a small in-process event bus to
connect input hooks and UI, and deliberately keeps editing deterministic and offline.

## Design principles

1. **Local first.** Audio and transcripts never leave the machine. Network access exists only for
   on-demand Whisper model downloads.
2. **Deterministic editing.** Cleanup and writing styles are rule-based. There is no LLM or
   local text-generation integration.
3. **Safe insertion by default.** Refuse rather than paste into password fields, elevated windows,
   or MOZHI's own UI. Never destroy rich clipboard contents.
4. **Cancellation is a first-class path.** `Esc` and desktop lock must be able to stop an in-flight
   dictation before insertion, even while the worker thread is busy transcribing.
5. **Privacy-shaped diagnostics and storage.** Logs never contain transcript, clipboard, or window
   title text; retention modes are enforced at write time, not just on read.

## High-level map

```mermaid
flowchart TB
    subgraph UI["Qt main thread (UI)"]
        HUB["HubWindow<br/>Dictate · History · Dictionary · Customize · Models · Settings · About"]
        FLOW["FlowBar<br/>floating status pill + waveform"]
        TRAY["TrayIcon<br/>menu + brand mark"]
        ONB["OnboardingWizard<br/>first run"]
        WATCH["SessionLockWatcher<br/>WM_WTSSESSION_CHANGE / WM_ENDSESSION"]
    end

    subgraph INPUT["Input services"]
        HK["HotkeyService<br/>WH_KEYBOARD_LL hook thread"]
    end

    subgraph CORE["Pipeline (mozhi-pipeline worker thread)"]
        ORC["Orchestrator<br/>session state machine"]
        CAP["AudioCapture<br/>sounddevice / PortAudio"]
        TR["FasterWhisperTranscriber<br/>CTranslate2 + Silero VAD"]
        ED["TextEditor<br/>rules + styles + dictionary/snippets"]
        INS["Inserter<br/>clipboard paste / Unicode typing"]
    end

    subgraph INFRA["Infrastructure"]
        BUS["EventBus"]
        DB[("SQLite<br/>mozhi.sqlite")]
        DIAG["DiagLog<br/>daemon writer thread"]
        MM["ModelManager<br/>mozhi-model worker thread"]
    end

    HK --> BUS
    WATCH --> BUS
    HUB <--> BUS
    FLOW <--> BUS
    TRAY <--> BUS
    BUS --> ORC
    BUS --> DIAG
    ORC --> CAP
    ORC --> TR
    ORC --> ED
    ORC --> INS
    HUB --> DB
    MM --> DIAG
```

## Threading model

| Thread / loop | Owner | Responsibilities |
|---|---|---|
| Qt main thread | `QApplication` | All widgets, timers (show-event poll, deferred hotkey apply), theme changes, onboarding dialog, model callbacks marshalled via queued signals. |
| Pipeline worker (`mozhi-pipeline`) | `Orchestrator._loop` | Consumes queued commands (`ptt_down`, `ptt_up`, `handsfree_toggle`, `esc`, lock, stop) and runs capture → transcribe → edit → insert serially. |
| Keyboard hook (`WH_KEYBOARD_LL`) | `HotkeyService` | Low-level key events, chord matching, tap guard, hands-free double-tap window. Publishes events; never blocks on pipeline, disk, or network. |
| Model worker (`mozhi-model`) | `ModelManager._loop` | Serialises model downloads and warm-up off the UI thread. |
| Diagnostics writer | `DiagLog` | Queue in memory, write on a dedicated daemon thread. |
| Qt native event filter | `SessionLockWatcher` | Observes top-level window messages for WTS session lock and `WM_ENDSESSION`; publishes `session_desktop_lock`. |

The pipeline is intentionally single-session: new trigger events that arrive while a dictation
is processing are not allowed to clobber the active session; the hook layer queues/ignores
appropriately and UI controls expose state.

## Event bus

`mozhi/core/bus.py` is a tiny synchronous publish/subscribe bus. Subscribers must be fast and
must not raise; the bus isolates subscriber exceptions.

| Event | Producer | Consumers |
|---|---|---|
| `ptt_down`, `ptt_up`, `ptt_tap` | `HotkeyService` | Orchestrator worker queue |
| `handsfree_toggle` | `HotkeyService`, UI/tray, soft-limit timer | Orchestrator worker queue |
| `esc` | `HotkeyService` | Orchestrator control handler |
| `session_desktop_lock` | `SessionLockWatcher` | Orchestrator control handler |
| `status` | Orchestrator | Hub, Flow Bar, tray, chimes, hotkey service |
| `dictation_done` | Orchestrator | Hub, tray notifications |
| `nospeech`, `error`, `insert_failed` | Orchestrator | Hub / tray |
| `partial`, `download_progress` | Live session, `ModelManager` | Hub |
| `recording_started`, `handsfree` | Orchestrator | UI / tray |
| `capture_stats` | Orchestrator | Diagnostics |

UI classes expose Qt signals (`status_changed`, `dictation_finished`, `error_raised`,
`no_speech`) so cross-thread events reach widgets as queued Qt invocations.

## Session state machine

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> ARMING: ptt_down / handsfree start
    ARMING --> RECORDING: capture.start() ok
    ARMING --> IDLE: mic failure (MIC_UNAVAILABLE)
    RECORDING --> FINALIZING: ptt_up / handsfree stop / soft limit
    RECORDING --> CANCELLED: ptt_tap / quick hands-free off
    FINALIZING --> TRANSCRIBING: capture.stop() ok
    FINALIZING --> IDLE: mic lost (MIC_LOST)
    TRANSCRIBING --> NOSPEECH: empty transcript
    TRANSCRIBING --> EDITING: transcript available
    TRANSCRIBING --> IDLE: ASR error
    EDITING --> INSERTING: deterministic text ready
    INSERTING --> IDLE: result published
    RECORDING --> CANCELLED: Esc / desktop lock
    FINALIZING --> CANCELLED: Esc / desktop lock
    TRANSCRIBING --> CANCELLED: Esc / desktop lock
    EDITING --> CANCELLED: Esc / desktop lock
    NOSPEECH --> IDLE
    CANCELLED --> IDLE
```

`Session` is a lightweight state holder; the orchestrator's handlers own all transitions. An
unexpected exception in a handler is caught by the worker loop, which reports `INTERNAL` and
resets to idle.

### Cancellation invariants

- `esc` and `session_desktop_lock` handlers run on the publisher thread and are **non-blocking**.
  They set `_cancel_requested` only when the session is in a cancellable state; a lock while idle
  never poisons the next dictation.
- `_begin_session()` clears the flag so every new session starts uncancelled.
- The worker checks `_abort_if_cancelled()` before transcription, after transcription, after
  editing, and immediately before calling the inserter. A cancel during transcription therefore
  never pastes stale text into whatever gains focus later.
- Cancellation during recording calls `capture.cancel()` and never inserts.
- An insertion already handed to the target app cannot be recalled.

## Pipeline components

### Audio capture (`mozhi/audio/`)

- `AudioCapture` wraps `sounddevice` at 16 kHz mono `int16`, buffers in memory with a sample cap
  matching the hands-free soft limit, exposes `level()` for the Flow Bar, and supports
  `start()`, `stop()`, `cancel()`.
- `devices.py` enumerates input devices and resolves the OS default; the UI's selected mic index
  is persisted as a setting.
- `chime.py` plays optional, non-blocking start/stop cues.
- Capture errors become `MIC_UNAVAILABLE` (start) or `MIC_LOST` (stop), never a crash.

### Speech recognition (`mozhi/speech/`)

- `FasterWhisperTranscriber` lazily loads a `WhisperModel` (CPU `int8` by default; device
  preference `auto`/`cpu`/`cuda`) and uses Faster-Whisper's bundled Silero VAD.
- Audio preprocessing normalizes quiet microphone input and boosts level before transcription.
- `LiveSession` (`live.py`) transcribes at natural pauses while recording. It *commits* a phrase
  once about 7 s is waiting, and *previews* shorter ones in case the user is finished. It never
  consumes the recording: any failure falls back to transcribing the whole clip.
- `ParakeetModel` (`parakeet.py`) runs NVIDIA Parakeet TDT on ONNX Runtime with NumPy features. It
  reuses the existing `onnxruntime` package so only one copy of the DLL is ever loaded.
- Do not shorten Whisper's 30 s encoder window to save time. It was measured and makes the text
  loop.
- Transcription uses beam search, dictionary terms as `hotwords`, a hallucination/empty
  output guard, and a second more sensitive pass when the first pass looks quiet or empty.
- `models.py` holds the model catalogue, remote repo mapping, cache path computation
  (`%LOCALAPPDATA%\MOZHI\models\models--<repo>`), and `is_downloaded()`, which requires a complete
  snapshot: non-empty `model.bin`, `config.json`, `tokenizer.json`, and either
  `vocabulary.txt` or `vocabulary.json`.
- `ModelManager` uses `models.download()` for download-only work and never
  constructs a throwaway `WhisperModel`. It warms the active transcriber only when
  `transcriber.model_name` matches the requested model.

### Deterministic editing (`mozhi/editing/`)

- `rules.py` — `RuleConfig` toggles spoken punctuation and disfluency cleanup; guards prevent
  corrupting ordinary prose (`period`, `comma-separated`, etc.). Self-corrections and repeated
  words are handled.
- `style.py` — five styles (`natural`, `formal`, `concise`, `email`, `casual`) with curated word
  and phrase maps. Ambiguous phrases (`root cause`, `kind of`, `sort of`, `a bit of`, emphatic
  `literally`) are intentionally preserved.
- `formatter.py` — `TextEditor` composes rules, writing style, user dictionary replacements, and
  snippet triggers. It preserves the raw transcript separately from final text. If editing raises,
  the orchestrator falls back to raw text with method `rules_fallback`.
- No module under `editing/` imports a network client, LLM runtime, or prompt template set. Tests
  and the self-test assert that `mozhi.editing.llm` and `mozhi.editing.prompts` do not exist.

### Insertion (`mozhi/insert/`)

```mermaid
flowchart TD
    A["Inserter.insert(text)"] --> B["Resolve target focus<br/>capture_focus()"]
    B -->|own window| C["Try preferred_hwnd captured at session start"]
    C --> D{external window?}
    D -->|no| N["NO_TARGET"]
    D -->|yes| E["Re-capture target"]
    B -->|no hwnd| N
    E --> F{password target?}
    F -->|yes| S["SECURE_FIELD — no auto-copy"]
    F -->|no| G{elevated and MOZHI not elevated?}
    G -->|yes| L["ELEVATED_TARGET"]
    G -->|no| H{restore enabled?}
    H -->|yes| I["Snapshot plain-text / empty clipboard only"]
    I -->|rich/unsafe| T["Typing fallback or CLIPBOARD_UNSAFE"]
    I -->|safe| J["Set private temp clip → Ctrl+V → wait"]
    H -->|no| J
    J --> K["Restore previous clipboard only if sequence unchanged"]
    K -->|paste failed| T
    K -->|ok| OK["Inserted"]
```

- **Password guard:** checks the foreground window and the focused child HWND via
  `GetGUIThreadInfo`/`GetFocus`, catching native `Edit` controls with `ES_PASSWORD` inside dialogs.
- **Elevation guard:** refuses when the target process is elevated and MOZHI is not.
- **Clipboard policy:** only empty or plain-text clipboards are snapshotted. Rich formats are
  never overwritten. Temporary clips are always marked private via registered clipboard formats.
- **Restore safety:** checks the clipboard sequence number; if another app changed the clipboard
  during the paste, MOZHI leaves the newer content untouched.
- **Fallback:** Unicode `SendInput` typing when paste fails or a rich clipboard is present and
  typing fallback is enabled.

On `NO_TARGET`, the orchestrator auto-copies the final text with `Clipboard.set_text(final,
private=True)` if enabled. Nothing is inserted for `SECURE_FIELD`, `ELEVATED_TARGET`, empty
transcripts, cancelled sessions, or ASR failures.

### Storage (`mozhi/storage/`)

- SQLite opens with WAL mode and `PRAGMA secure_delete=ON`.
- Repositories: `DictationRepository` (history + `LIKE` search with `%`/`_` escaped),
  `DictionaryRepository` (vocabulary/replacements; upsert returns the existing/new row id),
  `SnippetRepository`, and `SettingsRepository`.
- `retention.py`:
  - `enforce_retention(mode, conn)` applies `store`, `24h`, or `never`.
  - `save_with_retention(...)` writes history unless mode is `never`, in which case no transcript
    is written at all; `never` and `24h` purges run immediately.
  - `_scrub(conn)` runs `PRAGMA wal_checkpoint(TRUNCATE)` after deletions so removed text does not
    linger in WAL pages.
- Retention is applied at app startup, when the retention setting changes, and after each
  dictation.

### Hotkeys (`mozhi/hotkeys/`)

- `HotkeyService` installs a `WH_KEYBOARD_LL` hook on its own thread and matches key sets rather
  than ordered chords: hold chord = push-to-talk, chord + `Space` = hands-free toggle.
- It ignores keys injected by MOZHI itself, accepts hardware events from other injected sources
  appropriately, applies the tap guard using real key timestamps, and recovers from lost key-ups.
- `set_chords(...)` refuses changes while a hold/hands-free session or queued start is active;
  `MozhiApp._save_setting("shortcut_preset")` defers the change and a Qt timer applies it once the
  orchestrator returns to idle.
- Four presets live in `chords.py`: `win_shift`, `ctrl_win`, `ctrl_alt`, `alt_shift`.

### UI (`mozhi/ui/`)

- `theme.py` defines palettes (`obsidian`, `parchment`, `midnight`, `graphite`), accents (`ember`,
  `mint`, `amber`, `cobalt`, `violet`, `rose`), luminance-based on-accent contrast, SVG assets,
  and a generated Qt stylesheet applied at the `QApplication` level.
- `hub/main_window.py` implements the sidebar Hub with Dictate, History, Dictionary, Customize,
  Models, Settings, and About pages, empty states, preview controls, and history management.
- `flow_bar.py` renders the floating always-on-top status pill/bar with size presets and local
  work-state labels (`Listening…`, `Transcribing…`, `Cleaning up…`, `Inserting…`).
- `onboarding.py` is the first-run wizard (mic → model → style → finish), defaulting to
  `base.en`. It accepts injected device lists for synthetic screenshots and tests.
- `tray.py` provides the tray icon, recording indicator, menu actions, and style shortcuts.
- `session_watch.py` registers the Hub HWND for WTS session notifications and publishes
  `session_desktop_lock` on lock/session-end messages.

### Platform (`mozhi/platform/`)

- `paths.py` resolves `%LOCALAPPDATA%\MOZHI` subdirectories.
- `diag.py` is the privacy-safe async diagnostic log.
- `win.py` holds Win32 bindings: clipboard/input helpers, DPI awareness (Per-Monitor V2 with
  fallback), handle-correct single-instance mutex creation with `ERROR_ALREADY_EXISTS`, show-event
  signalling between instances, window/process queries, `GetGUIThreadInfo`, and WTS session
  notification registration.

### Composition root (`mozhi/app.py`)

`MozhiApp` enforces single-instance via a named mutex + event, creates storage/settings,
applies startup retention, builds capture/transcriber/editor/inserter/orchestrator, wires the UI,
tray, Flow Bar, hotkeys, session watcher, timers, onboarding, and warm-up. `ModelManager` lives
here as the single background downloader/warmer.

`mozhi --version`, `--help`, and `--self-test` are handled before starting the UI; `--self-test`
checks platform imports, the speech stack and bundled VAD asset, Qt + all SVG assets + icon,
deterministic editing and absence of LLM modules, and storage path resolution.

## Packaging

- `MOZHI.spec` bundles `mozhi/ui/*.svg`, `mozhi.ico`, `LICENSE`, `THIRD_PARTY_NOTICES.md`,
  `packaging/licenses/`, and `faster_whisper` data (including the Silero VAD ONNX asset).
- `packaging/build_windows.ps1` runs tests, `packaging/collect_licenses.py`, PyInstaller, license
  and no-LLM guards, the packaged self-test, portable zip, optional Inno Setup installer
  compilation with an existence check, and `SHA256SUMS.txt`.
- `packaging/MOZHI.iss` installs per-user to `%LOCALAPPDATA%\Programs\MOZHI`, ships license texts,
  and preserves `%LOCALAPPDATA%\MOZHI` user data on uninstall.
- `.github/workflows/release.yml` builds on version tags, checks the tag against
  `mozhi.__version__`, attests artifact provenance, and publishes a GitHub Release only from a
  dedicated write-scoped job; `tools/release_notes.py` renders the release body from the
  matching `CHANGELOG.md` section plus download/verification instructions.

## Extending MOZHI

| Change | Where | Tests |
|---|---|---|
| New cleanup/style rule | `mozhi/editing/rules.py` or `style.py` | Add positive and guard cases in `tests/test_core.py`; run self-test. |
| New model | `MODEL_CATALOG` and `_REPO_MAP` in `mozhi/speech/models.py` | Verify `is_downloaded` on a real snapshot; update model table in README. |
| New UI page/setting | `mozhi/ui/hub/pages.py` (layout), `mozhi/ui/hub/main_window.py` (behaviour), `MozhiApp._load_settings/_save_setting` | Keep defaults persisted and add storage/behavior tests where practical. |
| New hotkey preset | `mozhi/hotkeys/chords.py` + Customize UI | Hook tests for press/release and mid-session change deferral. |
| New dependency | `pyproject.toml` | Run `collect_licenses.py`, update `THIRD_PARTY_NOTICES.md`, verify MIT compatibility. |

## Known architectural limits

- Single active session; no concurrent dictations.
- Editing is deterministic and English-tuned; it intentionally does not do free-form rewriting.
- Web/Electron password fields cannot be detected with native control styles.
- Native packaging is Windows-only; the pipeline core is otherwise platform-neutral with fakes.
