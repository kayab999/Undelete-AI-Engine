import numpy as np

class TriageFilter:
    """
    Fast heuristic filter to discard empty or non-data blocks 
    before they hit the expensive AI classification layer.
    """
    def __init__(self, entropy_threshold=(0.1, 7.9)):
        self.min_entropy, self.max_entropy = entropy_threshold

    @staticmethod
    def calculate_entropy(data):
        if not data:
            return 0
        # Convert bytes to numpy array
        data_np = np.frombuffer(data, dtype=np.uint8)
        # Calculate counts for each byte value 0-255
        counts = np.bincount(data_np, minlength=256)
        # Calculate probabilities
        probs = counts[counts > 0] / len(data)
        # Shannon entropy formula
        return -np.sum(probs * np.log2(probs))

    def is_interesting(self, block_bytes):
        """
        Returns True if the block is worth sending to the AI.
        """
        # 1. Quick Zero Check
        if not any(block_bytes):
            return False
            
        # 2. Pattern Check (all same byte)
        if block_bytes[0] * len(block_bytes) == block_bytes:
            return False

        # 3. Entropy Check
        # Discard very low entropy (wiped/repetitive) 
        # and very high entropy (likely encrypted/random noise)
        entropy = self.calculate_entropy(block_bytes)
        if entropy < self.min_entropy or entropy > self.max_entropy:
            return False
            
        return True

if __name__ == "__main__":
    filter = TriageFilter()
    empty = b"\x00" * 512
    print(f"Empty block interesting? {filter.is_interesting(empty)}")
    
    text = b"Hello world! This is a test message for entropy calculation." + b"\x00" * 450
    print(f"Text block interesting? {filter.is_interesting(text)} (Entropy: {TriageFilter.calculate_entropy(text):.2f})")
