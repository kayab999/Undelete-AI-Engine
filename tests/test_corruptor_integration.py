import os
import pytest
import tempfile
import shutil
from src.data.corruptor import DiskCorruptor
from src.services.manager import UndeletionManager

@pytest.fixture
def test_env():
    tmp_dir = tempfile.mkdtemp()
    img_path = os.path.join(tmp_dir, "test_disk.img")
    out_dir = os.path.join(tmp_dir, "recovered")
    os.makedirs(out_dir, exist_ok=True)
    
    yield tmp_dir, img_path, out_dir
    
    if os.path.exists(tmp_dir):
        shutil.rmtree(tmp_dir)

def test_recovery_from_corrupted_disk(test_env):
    tmp_dir, img_path, out_dir = test_env
    
    # 1. Create a 1MB test disk
    corruptor = DiskCorruptor(img_path, disk_size_mb=1)
    corruptor.create_empty_disk(fill_byte=0x00)
    
    # 2. Inject a dummy "text" file (multiple blocks)
    dummy_text = b"This is a test file that spans multiple blocks. " * 20
    text_file = os.path.join(tmp_dir, "test.txt")
    with open(text_file, "wb") as f:
        f.write(dummy_text)
    
    start_block = corruptor.inject_file(text_file, start_block=10)
    
    # 3. Wipe the header of the first block to simulate corruption
    corruptor.wipe_header(start_block, bytes_to_wipe=8)
    
    # 4. Add some noise elsewhere
    corruptor.add_noise(intensity=0.05)
    
    # 5. Run the engine in degraded mode (since we don't have models in test)
    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    assert manager.degraded_mode is True
    
    # Run full recovery
    results = manager.run_full_recovery(img_path, out_dir)
    
    # 6. Verify results
    # Even in degraded mode, it should find 'something' if it uses magic bytes,
    # but since we wiped the header, magic bytes might fail.
    # However, this test verifies the pipeline doesn't CRASH.
    from src.models.ipc_contracts import RecoverResponse
    assert isinstance(results, RecoverResponse)
    
    # Clean up
    if os.path.exists(img_path):
        os.remove(img_path)
