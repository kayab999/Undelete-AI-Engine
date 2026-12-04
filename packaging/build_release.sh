#!/bin/bash
# Undeletion AI Engine — portable release build (PyInstaller onedir + zip).
# For the primary Linux desktop artifact use packaging/build_appimage.sh.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PROJECT_NAME="undeletion-ai"

if [ ! -x .venv/bin/python ]; then
  echo "ERROR: .venv missing. Create it and install requirements.lock." >&2
  exit 1
fi

VERSION="$(PYTHONPATH="$ROOT" .venv/bin/python -c 'from src.version import __release_label__; print(__release_label__)')"
if [ -z "${VERSION}" ]; then
  echo "Could not resolve release version from src/version.py" >&2
  exit 1
fi
DIST_DIR="dist"
OUTPUT_NAME="${PROJECT_NAME}-${VERSION}"

echo "🚀 Starting build process for ${OUTPUT_NAME}..."

# Release security defaults (MCP fail-closed when packaged / frozen)
export UNDELETE_RELEASE=1
export UNDELETE_MCP_REQUIRE_TOKEN="${UNDELETE_MCP_REQUIRE_TOKEN:-1}"
# Token must be injected by the operator for packaged MCP; do not hardcode secrets.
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

# 1. Clean build tree (keep unrelated release artifacts in dist/)
rm -rf build
rm -rf "${DIST_DIR:?}/${PROJECT_NAME}" "${DIST_DIR:?}/${OUTPUT_NAME}"
mkdir -p "${DIST_DIR}"

# 2. Ensure build dependencies (pinned; Pillow comes from the runtime lock)
echo "📦 Installing build dependencies..."
PILLOW_VERSION="$(awk -F'==' '/^pillow==/{print $2; exit}' requirements.lock)"
PYINSTALLER_VERSION="${PYINSTALLER_VERSION:-6.20.0}"
if [ -z "${PILLOW_VERSION}" ]; then
  echo "Could not resolve pinned Pillow version from requirements.lock" >&2
  exit 1
fi
.venv/bin/pip install "pyinstaller==${PYINSTALLER_VERSION}" "pillow==${PILLOW_VERSION}"

if [ ! -d models ]; then
  echo "⚠️  models/ not found — building heuristic-only (degraded) bundle."
fi

# 3. Build the executable from the tracked spec (single source of truth)
echo "🛠️ Running PyInstaller..."
.venv/bin/pyinstaller --noconfirm --clean undeletion-ai.spec

# 4. Rename and package
echo "📂 Finalizing package..."
mv "${DIST_DIR}/${PROJECT_NAME}" "${DIST_DIR}/${OUTPUT_NAME}"

(
  cd "${DIST_DIR}"
  rm -f "${OUTPUT_NAME}.zip"
  zip -r "${OUTPUT_NAME}.zip" "${OUTPUT_NAME}"
)

# 5. Integrity + optional signature (operator supplies a key; never bundle one)
echo "🔐 Writing checksum..."
sha256sum "${DIST_DIR}/${OUTPUT_NAME}.zip" >"${DIST_DIR}/${OUTPUT_NAME}.zip.sha256"
if [ -n "${UNDELETE_SIGNING_KEY:-}" ]; then
  echo "✍️  Signing checksum with ${UNDELETE_SIGNING_KEY}..."
  gpg --batch --yes --local-user "${UNDELETE_SIGNING_KEY}" --armor --detach-sign \
    "${DIST_DIR}/${OUTPUT_NAME}.zip.sha256"
else
  echo "⚠️  UNDELETE_SIGNING_KEY unset — checksum written but not signed."
fi

echo "✅ Build complete! Output located at ${DIST_DIR}/${OUTPUT_NAME}.zip"
