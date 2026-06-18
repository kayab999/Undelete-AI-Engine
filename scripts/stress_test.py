#!/usr/bin/env python3
"""
Stress Test: Process >1GB disk image and verify memory stability.

Usage:
    python scripts/stress_test.py --size-gb 1
    python scripts/stress_test.py --size-gb 2 --num-workers 4
"""

import os
import sys
import time
import argparse
import tempfile
import resource
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))


def generate_large_image(path: str, size_gb: int = 1):
    """Generate a large test disk image."""
    block_size = 512
    total_bytes = size_gb * 1024 * 1024 * 1024
    total_blocks = total_bytes // block_size
    
    print(f"Generating {size_gb}GB test image ({total_blocks:,} blocks)...")
    chunk_mb = 10
    chunk_bytes = chunk_mb * 1024 * 1024
    
    written = 0
    with open(path, "wb") as f:
        while written < total_bytes:
            remaining = total_bytes - written
            write_size = min(chunk_bytes, remaining)
            
            # Mix of patterns to simulate real disk
            if written % (1024 * 1024 * 100) == 0:
                data = os.urandom(write_size)
            else:
                data = b"\x42" * write_size
            
            f.write(data)
            written += write_size
            
            if written % (1024 * 1024 * 500) == 0:
                print(f"  {written / (1024*1024*1024):.1f} GB written...")
    
    print(f"  ✓ Generated {size_gb}GB image at {path}")
    return path


def run_stress_test(image_path: str, num_workers: int = None):
    """Run the pipeline on a large image and monitor memory."""
    from src.utils.pipeline import ProcessingPipeline
    
    size_gb = os.path.getsize(image_path) / (1024**3)
    
    print(f"\n{'='*60}")
    print(f"Stress Test: {size_gb:.1f}GB Image Processing")
    print(f"{'='*60}")
    print(f"Image: {image_path}")
    print(f"Size: {size_gb:.2f} GB")
    
    pipeline = ProcessingPipeline(
        image_path,
        str(PROJECT_ROOT / "models" / "nonexistent.pth"),
        num_workers=num_workers,
    )
    
    print(f"Workers: {pipeline.num_workers}")
    print(f"\nProcessing...")
    
    mem_readings = []
    start_time = time.time()
    block_count = 0
    
    for block_idx, label, data in pipeline.run():
        block_count += 1
        
        # Sample memory every 50k blocks
        if block_count % 50000 == 0:
            mem_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
            elapsed = time.time() - start_time
            throughput = block_count / elapsed if elapsed > 0 else 0
            mem_readings.append(mem_mb)
            
            print(f"  {block_count:>10,} blocks | "
                  f"{elapsed:>7.1f}s | "
                  f"{throughput:>8.0f} blocks/s | "
                  f"RSS: {mem_mb:.1f} MB")
    
    elapsed = time.time() - start_time
    throughput = block_count / elapsed if elapsed > 0 else 0
    peak_mem = max(mem_readings) if mem_readings else 0
    avg_mem = sum(mem_readings) / len(mem_readings) if mem_readings else 0
    mem_growth = mem_readings[-1] - mem_readings[0] if len(mem_readings) > 1 else 0
    
    print(f"\n{'='*60}")
    print(f"Stress Test Results:")
    print(f"{'='*60}")
    print(f"Image size:     {size_gb:.2f} GB")
    print(f"Total blocks:   {block_count:,}")
    print(f"Elapsed time:   {elapsed:.1f}s")
    print(f"Throughput:     {throughput:.0f} blocks/s")
    print(f"Peak memory:    {peak_mem:.1f} MB")
    print(f"Avg memory:     {avg_mem:.1f} MB")
    print(f"Memory growth:  {mem_growth:+.1f} MB")
    print(f"Memory stable:  {'✓ YES' if abs(mem_growth) < 50 else '✗ NO (growing)'}")
    print(f"{'='*60}")
    
    # Pass/fail criteria
    passed = True
    if abs(mem_growth) > 100:
        print(f"\n⚠ WARNING: Memory grew by {mem_growth:.1f}MB — possible leak")
        passed = False
    
    if throughput < 100:
        print(f"\n⚠ WARNING: Throughput {throughput:.0f} blocks/s is below 100 minimum")
        passed = False
    
    status = "PASSED" if passed else "FAILED"
    print(f"\nStress Test: {status}")
    
    return {
        "passed": passed,
        "blocks": block_count,
        "elapsed": elapsed,
        "throughput": throughput,
        "peak_mem_mb": peak_mem,
        "mem_growth_mb": mem_growth,
    }


def main():
    parser = argparse.ArgumentParser(description="Stress Test: >1GB Image Processing")
    parser.add_argument("--image-path", help="Path to disk image")
    parser.add_argument("--size-gb", type=int, default=1, help="Image size in GB")
    parser.add_argument("--num-workers", type=int, help="Number of workers")
    parser.add_argument("--generate", action="store_true", help="Generate test image")
    args = parser.parse_args()
    
    if args.generate:
        img_path = args.image_path or tempfile.mktemp(suffix=".img")
        generate_large_image(img_path, args.size_gb)
        run_stress_test(img_path, args.num_workers)
    elif args.image_path:
        run_stress_test(args.image_path, args.num_workers)
    else:
        print("Error: --image-path required (or use --generate)")
        sys.exit(1)


if __name__ == "__main__":
    main()
