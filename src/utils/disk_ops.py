import os
import mmap
from src.utils.logger import logger
from pathlib import Path

class DiskImageReader:
    """
    Optimized reader that uses memory mapping (mmap) 
    for low-memory, high-speed access to large disk images.
    """
    def __init__(self, image_path, block_size=512):
        self.image_path = Path(image_path).resolve()
        
        # Security & Validation: Ensure path is valid and accessible
        if not self.image_path.exists():
            logger.error(f"Disk image path does not exist: {self.image_path}")
            raise FileNotFoundError(f"Image not found: {self.image_path}")
        
        if not self.image_path.is_file():
            logger.error(f"Disk image path is not a file: {self.image_path}")
            raise ValueError(f"Not a file: {self.image_path}")

        self.block_size = block_size
        self.file_size = self.image_path.stat().st_size
        self.total_blocks = self.file_size // block_size
        
        logger.info(f"Opening disk image: {self.image_path} ({self.file_size} bytes)")
        
        # Open file in read-only binary mode
        self.fd = os.open(str(self.image_path), os.O_RDONLY)
        # Create a read-only mmap of the entire file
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
        self.mm.close()
        os.close(self.fd)

    def calculate_hash(self, algo="sha256"):
        """Computes the hash of the source image for forensic integrity."""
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
