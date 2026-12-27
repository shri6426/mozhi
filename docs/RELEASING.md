# Releasing MOZHI

This is the maintainer checklist for cutting a Windows release. Cutting, tagging, or publishing a
release is a deliberate maintainer action — do not tag a release from a red build or with an
unreviewed working tree.

## Version sources of truth

Keep these in sync:

| Location | Field |
|---|---|
| `mozhi/__init__.py` | `__version__` |
| `pyproject.toml` | `[project] version` |
| `README.md` | version badge (if shown) and any version-specific docs |
| `packaging/MOZHI.iss` | `#define MyAppVersion` fallback (the build script overrides it) |
| `CHANGELOG.md` | `## [Unreleased]` → `## [X.Y.Z] - YYYY-MM-DD` plus a compare link |

MOZHI follows [Semantic Versioning](https://semver.org/) and
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## 1. Prepare the release commit

1. Start from a clean, green `main` branch.
2. Move the relevant entries in `CHANGELOG.md` from `[Unreleased]` to a new
   `## [X.Y.Z] - YYYY-MM-DD` section. Update the compare/release links at the bottom.
3. Bump the version in `mozhi/__init__.py` and `pyproject.toml` (and the README badge).
4. If dependencies changed, regenerate bundled license texts and update
   `THIRD_PARTY_NOTICES.md`:

   ```powershell
   python packaging/collect_licenses.py
   ```

   Commit the updated `packaging/licenses/` tree. Components whose wheels omit a license file
   live under `packaging/licenses/extra/` and are copied into the bundle by the collector.
5. If the UI changed, regenerate synthetic screenshots and review them:

   ```powershell
   python tools/capture_screenshots.py
   ```

   `tools/capture_screenshots.py` uses a temporary SQLite database, injected synthetic microphone
   names, and off-screen Qt rendering; it never opens the microphone, clipboard, hotkeys, or
   network, and never reads `%LOCALAPPDATA%\MOZHI`.
6. If brand assets changed, regenerate banners/social preview/mark:

   ```powershell
   python packaging/make_brand_assets.py
   ```

## 2. Verify locally

Run from the repository root on Windows:

```powershell
python -m compileall -q mozhi packaging tests tools
python tests/test_core.py
python -m mozhi --self-test
python -m mozhi --version
```

Expected: all unit tests pass, self-test reports `5/5 checks passed`, and `--version` prints
`MOZHI X.Y.Z`.

Then build the Windows artifacts (tests run again inside the script unless `-SkipTests`):

```powershell
python packaging/collect_licenses.py
python -m PyInstaller --noconfirm --clean --distpath dist --workpath build/pyinstaller MOZHI.spec
powershell -NoProfile -ExecutionPolicy Bypass -File packaging\build_windows.ps1
```

The build script:

- collects license texts;
- builds the PyInstaller `onedir` bundle;
- verifies `dist\MOZHI\_internal\licenses\INDEX.md` exists;
- verifies removed `llm.py` / `prompts.py` modules are absent from the bundle;
- runs `dist\MOZHI\MOZHI.exe --self-test`;
- creates `dist\MOZHI-X.Y.Z-windows-x64-portable.zip`;
- compiles `dist\MOZHI-X.Y.Z-windows-x64-setup.exe` when Inno Setup 6 is found (or fails when
  `-RequireInstaller` is passed and it is missing);
- writes `dist\SHA256SUMS.txt`.

### Manual smoke checks for the built artifacts

Do these on a Windows machine before tagging:

- [ ] `dist\MOZHI\MOZHI.exe --self-test` exits 0 with `5/5 checks passed`.
- [ ] `dist\MOZHI\_internal\licenses\INDEX.md` and `LGPL-3.0.txt` exist in the bundle.
- [ ] No `llm.py`, `prompts.py`, or `.pyc` variants exist in `dist\MOZHI`.
- [ ] Launch `dist\MOZHI\MOZHI.exe` once from the portable folder; confirm onboarding/Hub appearance and no startup crash dialog.
- [ ] Silent install the setup to a throwaway directory and verify self-test/uninstall, for example:

  ```powershell
  $installer = "dist\MOZHI-X.Y.Z-windows-x64-setup.exe"
  Start-Process $installer -ArgumentList "/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART","/DIR=$env:TEMP\MOZHI-install-test","/NOICONS" -Wait
  & "$env:TEMP\MOZHI-install-test\MOZHI.exe" --self-test
  $uninst = "$env:TEMP\MOZHI-install-test\unins000.exe"
  Start-Process $uninst -ArgumentList "/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART" -Wait
  ```

  (Only do this if no other MOZHI build is running for dictation; `--self-test` does not touch the
  microphone, clipboard, hotkeys, or single-instance mutex.)
- [ ] `Get-FileHash` of the portable zip and installer matches `dist\SHA256SUMS.txt`.
- [ ] If practical, run a real dictation with microphone and insertion on a source or packaged build.

## 3. Commit, tag, and publish

```powershell
git status
git add -A
git commit -m "Release vX.Y.Z"
git push origin main
git tag -a vX.Y.Z -m "MOZHI vX.Y.Z"
git push origin vX.Y.Z
```

Pushing a `v*` tag triggers `.github/workflows/release.yml`:

1. **build-windows** checks out with read-only token permissions, installs Python 3.12 and build
   tooling, verifies that the tag name equals `v{mozhi.__version__}`, runs tests and source
   self-test, installs Inno Setup 6.7.3, builds with `-SkipTests -RequireInstaller`, and generates
   SLSA build provenance attestations for the zip and installer.
2. **publish** runs in a separate job with `contents: write`, checks out the tagged commit,
   downloads the build artifact, renders the release body from the matching `CHANGELOG.md`
   section with `tools/release_notes.py` (including download, checksum, attestation, and
   install instructions), and creates the GitHub Release with the zip, installer, and
   `SHA256SUMS.txt` attached.

The workflow also supports `workflow_dispatch` for a build-only dry run (no publish job).

### After the workflow finishes

- [ ] Confirm both jobs are green.
- [ ] Open the GitHub Release and verify `MOZHI-X.Y.Z-windows-x64-portable.zip`,
      `MOZHI-X.Y.Z-windows-x64-setup.exe`, and `SHA256SUMS.txt` are attached.
- [ ] Verify the SHA-256 values in the release match a local rebuild when applicable.
- [ ] Verify attestations (optional):

  ```powershell
  gh attestation verify dist\MOZHI-X.Y.Z-windows-x64-portable.zip --repo shri6426/mozhi
  ```

- [ ] Check that the release is marked as expected (pre-release for beta builds).

## Code signing

MOZHI does not currently have a code-signing certificate, so released binaries are unsigned and
Windows SmartScreen may warn. Signing requires a certificate and a budget/identity decision; do not
add secrets or signing steps to workflows without that decision. If signing is added later:

- store the certificate and password only in GitHub Actions secrets or a hardware token;
- sign the `MOZHI.exe` binary and the Inno Setup installer;
- verify signatures on a clean Windows machine before publishing.

## Hotfixes and corrections

- Never move or delete a published tag. Cut a new patch release (`vX.Y.Z+1`).
- If an artifact is broken, mark the GitHub Release as a pre-release or remove the broken assets,
  publish a fixed patch release, and note the issue in `CHANGELOG.md`.
- Security fixes should follow the coordinated disclosure process in [SECURITY.md](../SECURITY.md).
