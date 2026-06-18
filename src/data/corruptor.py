import os
import random

class DiskCorruptor:
    def __init__(self, output_path, disk_size_mb=100, block_size=512):
        self.output_path = output_path
        self.disk_size = disk_size_mb * 1024 * 1024
        self.block_size = block_size
        self.total_blocks = self.disk_size // block_size

    def create_empty_disk(self, fill_byte=0x00):
        with open(self.output_path, "wb") as f:
            f.write(bytes([fill_byte]) * self.disk_size)

    def inject_file(self, file_path, start_block=None, fragment_size=None):
        file_size = os.path.getsize(file_path)
        with open(file_path, "rb") as src:
            data = src.read()

        if start_block is None:
            max_start = self.total_blocks - (file_size // self.block_size) - 1
            start_block = random.randint(0, max_start)

        with open(self.output_path, "r+b") as dst:
            dst.seek(start_block * self.block_size)
            dst.write(data)
        
        return start_block

    def wipe_header(self, block_index, bytes_to_wipe=16):
        with open(self.output_path, "r+b") as dst:
            dst.seek(block_index * self.block_size)
            dst.write(b'\x00' * bytes_to_wipe)

    def add_noise(self, intensity=0.1):
        """Adds random noise to unallocated space."""
        # Simple noise addition for prototype
        num_noisy_blocks = int(self.total_blocks * intensity)
        with open(self.output_path, "r+b") as dst:
            for _ in range(num_noisy_blocks):
                block_idx = random.randint(0, self.total_blocks - 1)
                dst.seek(block_idx * self.block_size)
                dst.write(os.urandom(self.block_size))

if __name__ == "__main__":
    # Example usage:
    # corruptor = DiskCorruptor("test_disk.img", disk_size_mb=1)
    # corruptor.create_empty_disk()
    # corruptor.inject_file("my_photo.jpg")
    pass
