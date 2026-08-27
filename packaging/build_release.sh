#!/bin/bash
# Undeletion AI Engine - Build Release Script
# Standardized for the Sovereign Tools ecosystem.

set -e

PROJECT_NAME="undeletion-ai"
VERSION="v0.1.0-rc3"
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

# 2. Ensure dependencies are installed
echo "📦 Installing build dependencies..."
.venv/bin/pip install pyinstaller Pillow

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

echo "✅ Build complete! Output located at dist/${OUTPUT_NAME}.zip"
