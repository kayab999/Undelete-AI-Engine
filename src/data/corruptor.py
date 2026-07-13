import os
import random
from typing import Iterable, List, Optional, Sequence


class DiskCorruptor:
    def __init__(self, output_path, disk_size_mb=100, block_size=512, seed: Optional[int] = None):
        self.output_path = output_path
        self.disk_size = disk_size_mb * 1024 * 1024
        self.block_size = block_size
        self.total_blocks = self.disk_size // block_size
        self.rng = random.Random(seed)

    def create_empty_disk(self, fill_byte=0x00):
        with open(self.output_path, "wb") as f:
            f.write(bytes([fill_byte]) * self.disk_size)

    def inject_file(self, file_path, start_block=None, fragment_size=None):
        """Inject file contiguously starting at start_block. Returns start_block."""
        with open(file_path, "rb") as src:
            data = src.read()
        return self.inject_bytes(data, start_block=start_block)

    def inject_bytes(self, data: bytes, start_block: Optional[int] = None) -> int:
        """Write bytes contiguously. Returns start_block."""
        blocks_needed = max(1, (len(data) + self.block_size - 1) // self.block_size)
        if start_block is None:
            max_start = self.total_blocks - blocks_needed - 1
            if max_start < 0:
                raise ValueError("File too large for disk image")
            start_block = self.rng.randint(0, max_start)

        with open(self.output_path, "r+b") as dst:
            dst.seek(start_block * self.block_size)
            dst.write(data)
        return start_block

    def inject_bytes_at_blocks(self, data: bytes, block_indices: Sequence[int]) -> List[int]:
        """
        Write data across explicit block indices in order (supports non-contiguous layout).
        Each block receives up to block_size bytes of the remaining payload.
        Returns the ordered block index list used.
        """
        indices = list(block_indices)
        if not indices:
            raise ValueError("block_indices must be non-empty")
        if max(indices) >= self.total_blocks or min(indices) < 0:
            raise ValueError("block_indices out of disk range")

        offset = 0
        with open(self.output_path, "r+b") as dst:
            for idx in indices:
                chunk = data[offset : offset + self.block_size]
                if not chunk:
                    break
                if len(chunk) < self.block_size:
                    chunk = chunk + b"\x00" * (self.block_size - len(chunk))
                dst.seek(idx * self.block_size)
                dst.write(chunk)
                offset += self.block_size
        return indices

    def contiguous_block_map(self, start_block: int, data_len: int) -> List[int]:
        n = max(1, (data_len + self.block_size - 1) // self.block_size)
        return list(range(start_block, start_block + n))

    def wipe_header(self, block_index, bytes_to_wipe=16):
        with open(self.output_path, "r+b") as dst:
            dst.seek(block_index * self.block_size)
            dst.write(b"\x00" * bytes_to_wipe)

    def add_noise(self, intensity=0.1, protected_blocks: Optional[Iterable[int]] = None):
        """Adds deterministic noise (given seed) to unallocated space."""
        protected = set(protected_blocks or [])
        num_noisy_blocks = int(self.total_blocks * intensity)
        with open(self.output_path, "r+b") as dst:
            for _ in range(num_noisy_blocks):
                block_idx = self.rng.randint(0, self.total_blocks - 1)
                if block_idx in protected:
                    continue
                dst.seek(block_idx * self.block_size)
                dst.write(bytes(self.rng.getrandbits(8) for _ in range(self.block_size)))


if __name__ == "__main__":
    pass
