import os
import random
import numpy as np
from tqdm import tqdm

class DatasetGenerator:
    def __init__(self, block_size=512):
        self.block_size = block_size
        self.labels = {
            "empty": 0,
            "jpeg": 1,
            "png": 2,
            "text": 3,
            "zip": 4,
            "docx": 5,
            "mp4": 6
        }

    def extract_blocks_from_file(self, file_path, label_id, max_blocks=1000):
        blocks = []
        with open(file_path, "rb") as f:
            while len(blocks) < max_blocks:
                block = f.read(self.block_size)
                if not block:
                    break
                if len(block) == self.block_size:
                    blocks.append((block, label_id))
        return blocks

    def generate_noise_blocks(self, count):
        blocks = []
        for _ in range(count):
            blocks.append((os.urandom(self.block_size), self.labels["empty"]))
        return blocks

    def create_dataset(self, source_dirs, output_dir, blocks_per_class=5000):
        os.makedirs(output_dir, exist_ok=True)
        all_data = []

        # Process each class
        for class_name, label_id in self.labels.items():
            print(f"Generating data for class: {class_name}")
            if class_name == "empty":
                all_data.extend(self.generate_noise_blocks(blocks_per_class))
                continue

            source_dir = source_dirs.get(class_name)
            if not source_dir or not os.path.exists(source_dir):
                print(f"Warning: Source dir for {class_name} not found.")
                continue

            class_blocks = []
            files = [f for f in os.listdir(source_dir) if os.path.isfile(os.path.join(source_dir, f))]
            random.shuffle(files)

            for file_name in tqdm(files):
                if len(class_blocks) >= blocks_per_class:
                    break
                file_path = os.path.join(source_dir, file_name)
                class_blocks.extend(self.extract_blocks_from_file(file_path, label_id))

            all_data.extend(class_blocks[:blocks_per_class])

        # Save dataset
        random.shuffle(all_data)
        X = np.array([np.frombuffer(b[0], dtype=np.uint8) for b in all_data])
        y = np.array([b[1] for b in all_data])

        np.save(os.path.join(output_dir, "X.npy"), X)
        np.save(os.path.join(output_dir, "y.npy"), y)
        print(f"Dataset saved to {output_dir}. Total samples: {len(all_data)}")

if __name__ == "__main__":
    # Example config:
    # source_dirs = {
    #     "jpeg": "/path/to/jpegs",
    #     "png": "/path/to/pngs",
    #     "text": "/path/to/texts"
    # }
    # generator = DatasetGenerator()
    # generator.create_dataset(source_dirs, "data/processed")
    pass
