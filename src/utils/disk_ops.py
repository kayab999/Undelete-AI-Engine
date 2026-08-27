import os
import mmap
from src.utils.logger import logger
from src.utils.security import validate_read_path
from pathlib import Path

class DiskImageReader:
    """
    Optimized reader that uses memory mapping (mmap) 
    for low-memory, high-speed access to large disk images.
    """
    def __init__(self, image_path, block_size=512):
        safe_path = validate_read_path(str(image_path))
        self.image_path = Path(safe_path)

        self.block_size = block_size
        self.file_size = self.image_path.stat().st_size
        # P1-13: bytes not multiple of 512 must not be silently dropped
        if self.file_size == 0:
            # handled below via mmap check, but compute blocks as 0 for now
            self.total_blocks = 0
        else:
            self.total_blocks = (self.file_size + block_size - 1) // block_size
        self._tail_bytes = self.file_size % block_size if self.file_size else 0
        
        logger.info(f"Opening disk image: {self.image_path} ({self.file_size} bytes, {self.total_blocks} blocks)")
        
        # Open file in read-only binary mode
        self.fd = os.open(str(self.image_path), os.O_RDONLY)
        # Create a read-only mmap of the entire file (length 0 mmap fails on empty files)
        if self.file_size == 0:
            os.close(self.fd)
            self.fd = -1
            self.mm = None
            raise ValueError(f"Disk image is empty: {self.image_path}")
        self.mm = mmap.mmap(self.fd, 0, access=mmap.ACCESS_READ)

    def read_block(self, block_index):
        """Reads a single block by index with error handling."""
        if block_index >= self.total_blocks:
            raise IndexError(f"Block index {block_index} out of range (max: {self.total_blocks})")
        
        try:
            start = block_index * self.block_size
            end = start + self.block_size
            return self.mm[start:end]
        except (ValueError, OSError) as e:
            # Re-raise so the pipeline can report the failure
            raise OSError(f"Physical I/O failure at block {block_index}: {e}") from e

    def iterate_blocks(self, start_block=0, end_block=None):
        """Yields blocks in a given range."""
        if end_block is None:
            end_block = self.total_blocks
            
        for i in range(start_block, end_block):
            yield self.read_block(i)

    def close(self):
        """Closes the mmap and file descriptor."""
        if getattr(self, "mm", None) is not None:
            self.mm.close()
            self.mm = None
        fd = getattr(self, "fd", -1)
        if fd is not None and fd >= 0:
            os.close(fd)
            self.fd = -1

    def calculate_hash(self, algo="sha256"):
        """Computes the hash of the source image for forensic integrity."""
        if os.getenv("UNDELETE_FORENSIC_HASH", "1") == "0":
            return "disabled"
        import hashlib
        logger.info(f"Calculating {algo} hash for {self.image_path}...")
        h = hashlib.new(algo)
        # Process in 1MB chunks to stay memory-efficient
        chunk_size = 1024 * 1024
        for i in range(0, self.file_size, chunk_size):
            end = min(i + chunk_size, self.file_size)
            h.update(self.mm[i:end])
        return h.hexdigest()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

if __name__ == "__main__":
    # Example:
    # with DiskImageReader("large_disk.img") as reader:
    #     for block in reader.iterate_blocks(0, 10):
    #         print(block[:16].hex())
    pass
