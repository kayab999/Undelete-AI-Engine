#!/usr/bin/env python3
"""
Benchmark: Measure pipeline throughput (blocks/s) and memory usage.

Usage:
    python scripts/benchmark.py --image-path test.img
    python scripts/benchmark.py --image-path test.img --num-workers 2
    python scripts/benchmark.py --generate-test-image --size-mb 100
"""

import os
import sys
import time
import argparse
import tempfile
import multiprocessing as mp
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))


def generate_test_image(path: str, size_mb: int = 100):
    """Generate a test disk image with random data."""
    print(f"Generating {size_mb}MB test image at {path}...")
    block_size = 512
    total_blocks = (size_mb * 1024 * 1024) // block_size
    
    with open(path, "wb") as f:
        for i in range(total_blocks):
            # Write blocks with some patterns (not all zeros)
            if i % 1000 == 0:
                f.write(os.urandom(block_size))
            else:
                f.write(b"\x42" * block_size)
    
    print(f"  ✓ Generated {total_blocks} blocks ({size_mb}MB)")
    return path


def benchmark_pipeline(image_path: str, num_workers: int = None, chunk_size: int = 1024):
    """Benchmark the processing pipeline."""
    from src.utils.pipeline import ProcessingPipeline
    import resource
    
    print(f"\n{'='*60}")
    print(f"Benchmark: Pipeline Throughput")
    print(f"{'='*60}")
    print(f"Image: {image_path}")
    print(f"Image size: {os.path.getsize(image_path) / (1024*1024):.1f} MB")
    print(f"Workers: {num_workers or 'auto'}")
    print(f"Chunk size: {chunk_size}")
    
    # Measure memory before
    mem_before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    
    pipeline = ProcessingPipeline(
        image_path, 
        str(PROJECT_ROOT / "models" / "nonexistent.pth"),
        num_workers=num_workers,
        chunk_size=chunk_size,
    )
    
    print(f"Actual workers: {pipeline.num_workers}")
    print(f"\nRunning pipeline...")
    
    start_time = time.time()
    block_count = 0
    
    for block_idx, label, data in pipeline.run():
        block_count += 1
        if block_count % 100000 == 0:
            elapsed = time.time() - start_time
            throughput = block_count / elapsed if elapsed > 0 else 0
            print(f"  {block_count:,} blocks processed... ({throughput:.0f} blocks/s)")
    
    elapsed = time.time() - start_time
    throughput = block_count / elapsed if elapsed > 0 else 0
    
    # Measure memory after
    mem_after = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    mem_used_mb = (mem_after - mem_before) / 1024  # KB to MB on Linux
    
    print(f"\n{'='*60}")
    print(f"Results:")
    print(f"{'='*60}")
    print(f"Total blocks:   {block_count:,}")
    print(f"Elapsed time:   {elapsed:.2f}s")
    print(f"Throughput:     {throughput:.0f} blocks/s")
    print(f"Memory delta:   {mem_used_mb:+.1f} MB (RSS)")
    print(f"Memory peak:    {mem_after / 1024:.1f} MB (RSS)")
    print(f"{'='*60}")
    
    return {
        "blocks": block_count,
        "elapsed": elapsed,
        "throughput": throughput,
        "memory_delta_mb": mem_used_mb,
        "memory_peak_mb": mem_after / 1024,
    }


def benchmark_ipc(num_messages: int = 10000):
    """Benchmark IPC throughput (SafeSender/SafeReceiver)."""
    from src.utils.ipc import SafeSender, SafeReceiver
    import resource
    
    print(f"\n{'='*60}")
    print(f"Benchmark: IPC Throughput (SafeSender/SafeReceiver)")
    print(f"{'='*60}")
    print(f"Messages: {num_messages:,}")
    
    q = mp.Queue()
    sender = SafeSender(q)
    receiver = SafeReceiver(q)
    
    test_data = {"block_idx": 12345, "label": 1, "data": b"\x00" * 512}
    
    # Send phase
    start = time.time()
    for _ in range(num_messages):
        sender.send(test_data)
    send_time = time.time() - start
    
    # Receive phase
    start = time.time()
    for _ in range(num_messages):
        receiver.recv()
    recv_time = time.time() - start
    
    total_time = send_time + recv_time
    throughput = num_messages / total_time if total_time > 0 else 0
    
    print(f"\nResults:")
    print(f"  Send:     {send_time:.3f}s ({num_messages/send_time:.0f} msg/s)")
    print(f"  Receive:  {recv_time:.3f}s ({num_messages/recv_time:.0f} msg/s)")
    print(f"  Total:    {total_time:.3f}s ({throughput:.0f} msg/s)")
    print(f"  Latency:  {total_time/num_messages*1000:.3f} ms/msg")
    print(f"{'='*60}")
    
    return {"throughput": throughput, "latency_ms": total_time/num_messages*1000}


def main():
    parser = argparse.ArgumentParser(description="Pipeline Benchmark")
    parser.add_argument("--image-path", help="Path to disk image")
    parser.add_argument("--num-workers", type=int, help="Number of workers")
    parser.add_argument("--chunk-size", type=int, default=1024, help="Chunk size")
    parser.add_argument("--generate-test-image", action="store_true", help="Generate test image")
    parser.add_argument("--size-mb", type=int, default=100, help="Test image size in MB")
    parser.add_argument("--ipc-only", action="store_true", help="Benchmark IPC only")
    args = parser.parse_args()
    
    if args.ipc_only:
        benchmark_ipc()
        return
    
    if args.generate_test_image:
        img_path = args.image_path or tempfile.mktemp(suffix=".img")
        generate_test_image(img_path, args.size_mb)
        benchmark_pipeline(img_path, args.num_workers, args.chunk_size)
        return
    
    if not args.image_path:
        print("Error: --image-path required (or use --generate-test-image)")
        sys.exit(1)
    
    benchmark_pipeline(args.image_path, args.num_workers, args.chunk_size)


if __name__ == "__main__":
    main()
