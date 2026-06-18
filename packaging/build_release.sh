#!/bin/bash
# Undeletion AI Engine - Build Release Script
# Standardized for the Sovereign Tools ecosystem.

set -e

PROJECT_NAME="undeletion-ai"
VERSION="RC2"
DIST_DIR="dist"
BUILD_DIR="build"
OUTPUT_NAME="${PROJECT_NAME}-${VERSION}"

echo "🚀 Starting build process for ${OUTPUT_NAME}..."

# 1. Clean up
rm -rf "${DIST_DIR}" "${BUILD_DIR}" *.spec
mkdir -p "${DIST_DIR}"

# 2. Ensure dependencies are installed
echo "📦 Installing build dependencies..."
.venv/bin/pip install pyinstaller Pillow

# 3. Build the executable
echo "🛠️ Running PyInstaller..."
.venv/bin/pyinstaller --noconfirm --onedir --windowed \
    --name "${PROJECT_NAME}" \
    --add-data "models:models" \
    --add-data "src/gui/assets:src/gui/assets" \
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
