"""
Generate a training dataset from real files.

Usage:
    python3 scripts/generate_real_dataset.py \
        --jpeg /path/to/jpeg/dir \
        --png /path/to/png/dir \
        --text /path/to/text/dir \
        --output data/processed
"""
import argparse
import os
import sys

# Ensure project root is in path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.data.dataset_generator import DatasetGenerator


def main():
    parser = argparse.ArgumentParser(
        description="Generate training dataset from real files for the fragment classifier."
    )
    parser.add_argument("--jpeg", required=True, help="Directory containing JPEG files")
    parser.add_argument("--png", required=True, help="Directory containing PNG files")
    parser.add_argument("--text", required=True, help="Directory containing text files")
    parser.add_argument(
        "--output",
        default="data/processed",
        help="Output directory for the dataset (default: data/processed)",
    )
    parser.add_argument(
        "--blocks-per-class",
        type=int,
        default=5000,
        help="Max blocks to extract per class (default: 5000)",
    )
    args = parser.parse_args()

    source_dirs = {
        "jpeg": args.jpeg,
        "png": args.png,
        "text": args.text,
    }

    # Validate source directories exist
    for name, path in source_dirs.items():
        if not os.path.isdir(path):
            print(f"Error: {name} directory not found: {path}")
            sys.exit(1)

    generator = DatasetGenerator()
    generator.create_dataset(source_dirs, args.output, blocks_per_class=args.blocks_per_class)


if __name__ == "__main__":
    main()
