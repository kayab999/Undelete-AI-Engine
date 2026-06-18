#!/usr/bin/env python3
"""
Generate application icons for Undeletion AI Engine.
Requires Pillow: pip install Pillow
"""
import sys
import os
from pathlib import Path

try:
    from PIL import Image
except ImportError:
    print("Pillow is required. Run: pip install Pillow")
    sys.exit(1)

def generate_icons(source_image_path: str, output_dir: str):
    source_path = Path(source_image_path)
    if not source_path.exists():
        print(f"Error: Source image not found at {source_path}")
        return

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"Loading {source_path}...")
    try:
        img = Image.open(source_path).convert("RGBA")
    except Exception as e:
        print(f"Failed to open image: {e}")
        return

    # Ensure it's square
    width, height = img.size
    if width != height:
        print("Warning: Source image is not square. Center-cropping to square...")
        min_dim = min(width, height)
        left = (width - min_dim) / 2
        top = (height - min_dim) / 2
        right = (width + min_dim) / 2
        bottom = (height + min_dim) / 2
        img = img.crop((left, top, right, bottom))

    # Generate PNG sizes (Linux / Mac / General)
    sizes = [16, 32, 48, 64, 128, 256, 512]
    for size in sizes:
        resized = img.resize((size, size), Image.Resampling.LANCZOS)
        out_path = out_dir / f"icon_{size}x{size}.png"
        resized.save(out_path, format="PNG")
        print(f"Generated {out_path}")

    # Generate ICO (Windows)
    ico_path = out_dir / "undeletion.ico"
    img.save(ico_path, format="ICO", sizes=[(s, s) for s in sizes])
    print(f"Generated {ico_path}")

    # Save a default 'undeletion-icon.png' for PySide6
    default_png = out_dir / "undeletion-icon.png"
    img.resize((1024, 1024), Image.Resampling.LANCZOS).save(default_png, format="PNG")
    print(f"Generated {default_png}")

    print("\n✅ All icons generated successfully.")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python generate_icons.py <path_to_source_image.jpg/png>")
        sys.exit(1)
        
    source = sys.argv[1]
    # Output to src/gui/assets/icons
    out_dir = os.path.join(os.path.dirname(__file__), "src", "gui", "assets", "icons")
    generate_icons(source, out_dir)
