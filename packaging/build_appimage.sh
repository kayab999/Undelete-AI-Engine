#!/bin/bash
# Undeletion AI Engine — build a double-clickable Linux AppImage.
#
# Layout produced:
#   AppDir/AppRun
#   AppDir/undeletion-ai.desktop
#   AppDir/undeletion-ai.png
#   AppDir/usr/bin/undeletion-ai            (wrapper)
#   AppDir/usr/lib/undeletion-ai/           (PyInstaller onedir bundle)
#   AppDir/usr/share/{applications,icons}/  (desktop integration)
#
# Requires: .venv with requirements.lock, pyinstaller, curl (only when
# appimagetool is not already installed).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PROJECT_NAME="undeletion-ai"
DISPLAY_NAME="Undeletion-AI"
ARCH="${ARCH:-x86_64}"
DIST_DIR="dist"

if [ ! -x .venv/bin/python ]; then
  echo "ERROR: .venv missing. Create it and install requirements.lock." >&2
  exit 1
fi

VERSION="$(PYTHONPATH="$ROOT" .venv/bin/python -c 'from src.version import __release_label__; print(__release_label__)')"
if [ -z "${VERSION}" ]; then
  echo "Could not resolve release version from src/version.py" >&2
  exit 1
fi

APPDIR="build/${DISPLAY_NAME}.AppDir"
OUTPUT="${DIST_DIR}/${DISPLAY_NAME}-${VERSION#v}-${ARCH}.AppImage"

echo "🚀 Building ${OUTPUT} ..."

# Release security defaults (MCP fail-closed when packaged / frozen)
export UNDELETE_RELEASE=1
export UNDELETE_MCP_REQUIRE_TOKEN="${UNDELETE_MCP_REQUIRE_TOKEN:-1}"
if [ -z "${UNDELETE_MCP_TOKEN:-}" ]; then
  echo "⚠️  UNDELETE_MCP_TOKEN unset — packaged MCP will refuse tools until token is set."
fi

# Refuse to ship CUDA wheels: they add ~3 GB and are not needed on the default path.
TORCH_CUDA="$(.venv/bin/python -c 'import torch; print(torch.version.cuda or "")')"
if [ -n "${TORCH_CUDA}" ] && [ "${ALLOW_CUDA_BUNDLE:-0}" != "1" ]; then
  echo "ERROR: CUDA-enabled torch detected (CUDA ${TORCH_CUDA})." >&2
  echo "Install CPU wheels first:" >&2
  echo "  .venv/bin/pip install --index-url https://download.pytorch.org/whl/cpu torch==2.11.0+cpu torchvision==0.26.0+cpu" >&2
  echo "Or set ALLOW_CUDA_BUNDLE=1 to build anyway (very large artifact)." >&2
  exit 1
fi

# 1. Build the onedir bundle from the tracked spec.
rm -rf build
rm -rf "${DIST_DIR:?}/${PROJECT_NAME}"
mkdir -p "${DIST_DIR}"

PILLOW_VERSION="$(awk -F'==' '/^pillow==/{print $2; exit}' requirements.lock)"
PYINSTALLER_VERSION="${PYINSTALLER_VERSION:-6.20.0}"
if [ -z "${PILLOW_VERSION}" ]; then
  echo "Could not resolve pinned Pillow version from requirements.lock" >&2
  exit 1
fi
echo "📦 Installing build dependencies..."
.venv/bin/pip install "pyinstaller==${PYINSTALLER_VERSION}" "pillow==${PILLOW_VERSION}"

if [ ! -d models ]; then
  echo "⚠️  models/ not found — building heuristic-only (degraded) bundle."
fi

echo "🛠️ Running PyInstaller..."
.venv/bin/pyinstaller --noconfirm --clean undeletion-ai.spec

# 2. Assemble the AppDir.
echo "📂 Assembling AppDir..."
rm -rf "${APPDIR}"
install -d "${APPDIR}/usr/bin" "${APPDIR}/usr/lib/${PROJECT_NAME}"
install -d "${APPDIR}/usr/share/applications"
install -d "${APPDIR}/usr/share/icons/hicolor/512x512/apps"

cp -a "${DIST_DIR}/${PROJECT_NAME}/." "${APPDIR}/usr/lib/${PROJECT_NAME}/"

cat >"${APPDIR}/usr/bin/${PROJECT_NAME}" <<'WRAPPER'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/../lib/undeletion-ai/undeletion-ai" "$@"
WRAPPER
chmod +x "${APPDIR}/usr/bin/${PROJECT_NAME}"

install -m 755 packaging/appimage/AppRun "${APPDIR}/AppRun"
install -m 644 undeletion-ai.desktop "${APPDIR}/${PROJECT_NAME}.desktop"
install -m 644 undeletion-ai.desktop "${APPDIR}/usr/share/applications/${PROJECT_NAME}.desktop"
install -m 644 src/gui/assets/icons/icon_512x512.png "${APPDIR}/${PROJECT_NAME}.png"
install -m 644 src/gui/assets/icons/icon_512x512.png \
  "${APPDIR}/usr/share/icons/hicolor/512x512/apps/${PROJECT_NAME}.png"
ln -sf "${PROJECT_NAME}.png" "${APPDIR}/.DirIcon"

# 3. Build the AppImage.
APPIMAGETOOL_BIN="${APPIMAGETOOL:-}"
if [ -z "${APPIMAGETOOL_BIN}" ]; then
  if command -v appimagetool >/dev/null 2>&1; then
    APPIMAGETOOL_BIN="$(command -v appimagetool)"
  else
    APPIMAGETOOL_BIN="${ROOT}/.tools/appimagetool-${ARCH}.AppImage"
    if [ ! -x "${APPIMAGETOOL_BIN}" ]; then
      mkdir -p "${ROOT}/.tools"
      echo "⬇️  Downloading appimagetool..."
      curl -fL --retry 3 -o "${APPIMAGETOOL_BIN}" \
        "${APPIMAGETOOL_URL:-https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-${ARCH}.AppImage}"
      chmod +x "${APPIMAGETOOL_BIN}"
    fi
  fi
fi

echo "🧩 Running appimagetool..."
rm -f "${OUTPUT}"
if [ "${APPIMAGETOOL_BIN##*.}" = "AppImage" ]; then
  ARCH="${ARCH}" "${APPIMAGETOOL_BIN}" --appimage-extract-and-run "${APPDIR}" "${OUTPUT}"
else
  ARCH="${ARCH}" "${APPIMAGETOOL_BIN}" "${APPDIR}" "${OUTPUT}"
fi

# 4. Integrity.
echo "🔐 Writing checksum..."
sha256sum "${OUTPUT}" >"${OUTPUT}.sha256"
chmod +x "${OUTPUT}"

echo "✅ AppImage ready: ${OUTPUT}"
