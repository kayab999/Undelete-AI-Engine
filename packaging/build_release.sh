#!/bin/bash
# Undeletion AI Engine - Build Release Script
# Standardized for the Sovereign Tools ecosystem.

set -e

PROJECT_NAME="undeletion-ai"
VERSION="$(PYTHONPATH="$(pwd)" python3 -c 'from src.version import __release_label__; print(__release_label__)')"
if [ -z "${VERSION}" ]; then
  echo "Could not resolve release version from src/version.py" >&2
  exit 1
fi
DIST_DIR="dist"
BUILD_DIR="build"
OUTPUT_NAME="${PROJECT_NAME}-${VERSION}"

echo "🚀 Starting build process for ${OUTPUT_NAME}..."

# Release security defaults (MCP fail-closed when packaging / frozen)
export UNDELETE_RELEASE=1
export UNDELETE_MCP_REQUIRE_TOKEN="${UNDELETE_MCP_REQUIRE_TOKEN:-1}"
# Token must be injected by the operator for packaged MCP; do not hardcode secrets.
if [ -z "${UNDELETE_MCP_TOKEN:-}" ]; then
  echo "⚠️  UNDELETE_MCP_TOKEN unset — packaged MCP will refuse tools until token is set."
fi

# 1. Clean up (P1-9: do not delete tracked *.spec)
rm -rf "${DIST_DIR}" "${BUILD_DIR}"
mkdir -p "${DIST_DIR}"

# 2. Ensure dependencies are installed (pinned; Pillow comes from the runtime lock)
echo "📦 Installing build dependencies..."
PILLOW_VERSION="$(awk -F'==' '/^pillow==/{print $2; exit}' requirements.lock)"
PYINSTALLER_VERSION="${PYINSTALLER_VERSION:-6.20.0}"
if [ -z "${PILLOW_VERSION}" ]; then
  echo "Could not resolve pinned Pillow version from requirements.lock" >&2
  exit 1
fi
.venv/bin/pip install "pyinstaller==${PYINSTALLER_VERSION}" "pillow==${PILLOW_VERSION}"

# 3. Build the executable (P2-25: CLI is console, not windowed; include manuals)
echo "🛠️ Running PyInstaller..."
.venv/bin/pyinstaller --noconfirm --onedir \
    --name "${PROJECT_NAME}" \
    --add-data "models:models" \
    --add-data "src/gui/assets:src/gui/assets" \
    --add-data "README.md:." \
    --add-data "USER_MANUAL.md:." \
    --add-data "docs:docs" \
    --hidden-import "PySide6.QtSvg" \
    --hidden-import "PySide6.QtXml" \
    --collect-all "magic" \
    --collect-all "torch" \
    src/cli.py

# 4. Post-processing (rename and package)
echo "📂 Finalizing package..."
mv "dist/${PROJECT_NAME}" "dist/${OUTPUT_NAME}"

# Create a portable zip (for Windows users on Linux, etc.)
cd dist
zip -r "${OUTPUT_NAME}.zip" "${OUTPUT_NAME}"
cd ..

# 5. Integrity + optional signature (operator supplies a key; never bundle one)
echo "🔐 Writing checksum..."
sha256sum "dist/${OUTPUT_NAME}.zip" >"dist/${OUTPUT_NAME}.zip.sha256"
if [ -n "${UNDELETE_SIGNING_KEY:-}" ]; then
  echo "✍️  Signing checksum with ${UNDELETE_SIGNING_KEY}..."
  gpg --batch --yes --local-user "${UNDELETE_SIGNING_KEY}" --armor --detach-sign \
    "dist/${OUTPUT_NAME}.zip.sha256"
else
  echo "⚠️  UNDELETE_SIGNING_KEY unset — checksum written but not signed."
fi

echo "✅ Build complete! Output located at dist/${OUTPUT_NAME}.zip"
