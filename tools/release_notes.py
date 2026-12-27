"""Build GitHub Release notes for a MOZHI tag from CHANGELOG.md.

Usage:
    python tools/release_notes.py --version 0.2.0 --out release-notes.md

The release workflow runs this on the tagged commit so each GitHub Release
shows the matching CHANGELOG section plus download, verification, and install
instructions. Standard library only; no network access.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO = "shri6426/mozhi"


def extract_section(changelog_text: str, version: str) -> str:
    """Return the body of ``## [version]`` from CHANGELOG.md."""
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?", version.strip()):
        raise ValueError(f"not a release version: {version!r}")
    lines = changelog_text.splitlines()
    heading = re.compile(r"^## \[(?P<label>[^\]]+)\]")
    start = None
    for i, line in enumerate(lines):
        m = heading.match(line)
        if m and m.group("label").strip() == version:
            start = i + 1
            break
    if start is None:
        raise ValueError(f"CHANGELOG.md has no '## [{version}]' section")
    end = len(lines)
    for j in range(start, len(lines)):
        if heading.match(lines[j]):
            end = j
            break
    body = "\n".join(lines[start:end]).strip()
    if not body:
        raise ValueError(f"CHANGELOG.md section '## [{version}]' is empty")
    return body


def build_notes(version: str, changelog_text: str) -> str:
    version = version.lstrip("v")
    changes = extract_section(changelog_text, version)
    zip_name = f"MOZHI-{version}-windows-x64-portable.zip"
    setup_name = f"MOZHI-{version}-windows-x64-setup.exe"
    return f"""Offline-first, privacy-first voice dictation for Windows.

{changes}

## Downloads

| Asset | What it is |
|---|---|
| `{zip_name}` | Portable bundle — unzip and run `MOZHI.exe` |
| `{setup_name}` | Per-user installer (no admin required) — installs to `%LOCALAPPDATA%\\Programs\\MOZHI` and preserves `%LOCALAPPDATA%\\MOZHI` data and models on uninstall |
| `SHA256SUMS.txt` | SHA-256 checksums for both artifacts |

> [!NOTE]
> Windows builds are unsigned for now, so SmartScreen may warn until a code-signing certificate is configured. Bundled third-party license texts ship in `licenses/`; see [THIRD_PARTY_NOTICES.md](https://github.com/{REPO}/blob/v{version}/THIRD_PARTY_NOTICES.md).

### Verify

```powershell
Get-FileHash .\\{zip_name} -Algorithm SHA256
Get-FileHash .\\{setup_name} -Algorithm SHA256
# Compare with SHA256SUMS.txt, or verify build provenance (requires GitHub CLI):
gh attestation verify .\\{zip_name} --repo {REPO}
```

### Run from source instead

```powershell
python -m pip install "git+https://github.com/{REPO}.git@v{version}"
python -m mozhi
```

The first launch walks through microphone setup and downloads the Whisper `base.en` model (~142 MB) into `%LOCALAPPDATA%\\MOZHI\\models`; after that, dictation runs fully offline. See the [README](https://github.com/{REPO}/blob/v{version}/README.md), [Privacy Guide](https://github.com/{REPO}/blob/v{version}/docs/PRIVACY.md), and [FAQ](https://github.com/{REPO}/blob/v{version}/docs/FAQ.md).
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="Version or tag, e.g. 0.2.0 or v0.2.0")
    parser.add_argument(
        "--changelog",
        default=str(Path(__file__).resolve().parents[1] / "CHANGELOG.md"),
        help="Path to CHANGELOG.md",
    )
    parser.add_argument("--out", help="Write notes to this file (default: stdout)")
    args = parser.parse_args(argv)
    try:
        text = build_notes(args.version, Path(args.changelog).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"release_notes: {exc}", file=sys.stderr)
        return 1
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
