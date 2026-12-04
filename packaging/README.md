# Packaging & distribution (Linux)

Primary artifact: **AppImage** (`Undeletion-AI-<version>-x86_64.AppImage`).
Secondary artifact: portable `.zip` from the PyInstaller onedir bundle.

## Why AppImage

- Single double-clickable file, no system Python or pip install required.
- Bundles PySide6/Qt, torch, and the project's own dependencies.
- Preserves the CLI: the same binary dispatches to the GUI with no arguments
  and to the Typer CLI with arguments.
- No install privileges required; user data stays outside the image.

PyInstaller produces the onedir bundle; `appimagetool` wraps it into an
AppImage. The `.deb`/Flatpak paths are intentionally not part of this build.

## Prerequisites

- x86_64 Linux build host, Python 3.10+.
- A virtualenv at `.venv` with `requirements.lock` installed.
- **CPU-only torch** (the default path does not use CUDA):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.lock
pip install --index-url https://download.pytorch.org/whl/cpu \
  torch==2.11.0+cpu torchvision==0.26.0+cpu
```

Both build scripts refuse to bundle CUDA torch unless `ALLOW_CUDA_BUNDLE=1`
is set, because the CUDA payload adds roughly 3 GB.

`models/*.pth` are optional. If `models/` is absent the build still succeeds
and the resulting app runs in heuristics-only degraded mode.

## Build

```bash
# AppImage (primary)
./packaging/build_appimage.sh

# Portable zip (secondary)
./packaging/build_release.sh
```

`build_appimage.sh` downloads `appimagetool` into `.tools/` when it is not on
`PATH`. Override with `APPIMAGETOOL=/path/to/appimagetool` or
`APPIMAGETOOL_URL=<url>`.

## Outputs

| Artifact | Path |
|---|---|
| AppImage | `dist/Undeletion-AI-<version>-x86_64.AppImage` |
| AppImage checksum | `dist/Undeletion-AI-<version>-x86_64.AppImage.sha256` |
| Portable zip | `dist/undeletion-ai-<version>.zip` |

## AppDir layout

```
Undeletion-AI.AppDir/
├── AppRun                              # GUI default, CLI passthrough
├── .DirIcon -> undeletion-ai.png
├── undeletion-ai.desktop
├── undeletion-ai.png
└── usr/
    ├── bin/undeletion-ai               # wrapper
    ├── lib/undeletion-ai/              # PyInstaller onedir bundle
    └── share/
        ├── applications/undeletion-ai.desktop
        └── icons/hicolor/512x512/apps/undeletion-ai.png
```

## Runtime behavior

- No arguments → GUI.
- Any arguments → existing CLI (`recover`, `resurrect`, `mcp`, `gui-desktop`, …).
- Logs: `$XDG_STATE_HOME/undeletion-ai/logs` (fallback `~/.local/state/...`).
- Default output: `~/undeletion_output` (override with `UNDELETE_OUTPUT_DIR`).
- `AppRun` sets `UNDELETE_IMAGE_ROOTS=$HOME` so users can select images from
  their home directory; set the variable to narrow the read sandbox.
- The GGUF repair model is never bundled (`--rules-only` remains the default
  safe path).
- No telemetry or network calls are added by packaging.

## Notes / limitations

- The AppImage is large (hundreds of MB) because torch is a hard import in
  `src/models` and `src/utils`.
- Single-instance behavior is not implemented, so nothing is preserved there.
- On systems without FUSE, run the AppImage with `--appimage-extract-and-run`.
