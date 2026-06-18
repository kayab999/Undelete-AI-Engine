import os
import torch
import numpy as np
from src.data.corruptor import DiskCorruptor
from src.models.fragment_classifier import FragmentClassifier
from src.models.sequencer import ContinuityScorer

def main():
    os.makedirs("models", exist_ok=True)
    os.makedirs("data/test_disks", exist_ok=True)
    
    # 1. Initialize "Dummy" Models (just to let the tool run)
    print("Initializing dummy model weights...")
    classifier = FragmentClassifier()
    torch.save(classifier.state_dict(), "models/best_classifier.pth")
    
    sequencer = ContinuityScorer()
    torch.save(sequencer.state_dict(), "models/best_sequencer.pth")
    
    # 2. Create Corrupted Disk
    print("Generating 10MB corrupted test disk image...")
    corruptor = DiskCorruptor("data/test_disks/test_disk.img", disk_size_mb=10)
    corruptor.create_empty_disk(fill_byte=0x00)
    
    # Injects assets at known blocks
    assets = [
        ("test_assets/test.txt", 10),
        ("test_assets/test.jpg", 100),
    ]
    
    for asset_path, start_block in assets:
        if os.path.exists(asset_path):
            print(f"Injecting {asset_path} at block {start_block}...")
            corruptor.inject_file(asset_path, start_block=start_block)
            # Wipe the first 16 bytes (the header) to challenge the AI
            corruptor.wipe_header(start_block, bytes_to_wipe=16)
        else:
            print(f"Warning: {asset_path} not found.")
            
    # Add some noise to the disk
    corruptor.add_noise(intensity=0.05)
    print("Test disk image ready at data/test_disks/test_disk.img")

if __name__ == "__main__":
    main()
