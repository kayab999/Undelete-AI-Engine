import os
import json
import pytest
import tempfile
import shutil
from src.services.manager import UndeletionManager

@pytest.fixture
def tmp_dir():
    d = tempfile.mkdtemp()
    yield d
    if os.path.exists(d):
        shutil.rmtree(d)

def test_save_state_signature(tmp_dir):
    """_save_state must accept (checkpoint_path, last_block, active_groups, reporter)."""
    manager = UndeletionManager()
    ckpt_path = os.path.join(tmp_dir, "checkpoint.json")
    active_groups = {"jpeg": [1, 2, 3], "png": [10, 11]}
    manager._save_state(ckpt_path, last_block=500, active_groups=active_groups)
    assert os.path.exists(ckpt_path)

def test_save_state_creates_valid_json(tmp_dir):
    """Checkpoint JSON must be valid and contain expected keys."""
    manager = UndeletionManager()
    ckpt_path = os.path.join(tmp_dir, "checkpoint.json")
    active_groups = {"jpeg": [1, 2], "png": [10]}
    manager._save_state(ckpt_path, last_block=200, active_groups=active_groups)
    
    with open(ckpt_path, "r") as f:
        data = json.load(f)
    
    assert "last_block" in data
    assert "active_groups" in data
    assert "timestamp" in data
    assert data["last_block"] == 200
    assert data["active_groups"]["jpeg"] == [1, 2]
    assert data["active_groups"]["png"] == [10]

def test_save_state_with_reporter(tmp_dir):
    """_save_state should serialize reporter map_data when reporter is provided."""
    from src.utils.reporter import ScanReporter
    manager = UndeletionManager()
    ckpt_path = os.path.join(tmp_dir, "checkpoint.json")
    
    reporter = ScanReporter(100)
    reporter.update(5, 1)   # JPEG
    reporter.update(10, 2)  # PNG
    
    active_groups = {"jpeg": [5], "png": [10]}
    manager._save_state(ckpt_path, last_block=50, active_groups=active_groups, reporter=reporter)
    
    with open(ckpt_path, "r") as f:
        data = json.load(f)
    
    assert data["reporter"] is not None
    assert "map_data" in data["reporter"]
    assert len(data["reporter"]["map_data"]) == 100
    assert data["reporter"]["map_data"][5] == 1  # MAP_JPEG
    assert data["reporter"]["map_data"][10] == 2  # MAP_PNG

def test_checkpoint_load_roundtrip(tmp_dir):
    """Save a checkpoint, reload it, verify map_data survives the roundtrip."""
    from src.utils.reporter import ScanReporter
    manager = UndeletionManager()
    ckpt_path = os.path.join(tmp_dir, "checkpoint.json")
    
    reporter = ScanReporter(50)
    reporter.update(0, 1)
    reporter.update(25, 3)
    
    active_groups = {"jpeg": [0], "text": [25]}
    manager._save_state(ckpt_path, last_block=30, active_groups=active_groups, reporter=reporter)
    
    with open(ckpt_path, "r") as f:
        data = json.load(f)
    
    raw = data["reporter"]["map_data"]
    from src.utils.reporter import _CHAR_TO_MAP, MAP_UNKNOWN
    if raw and isinstance(raw[0], str):
        restored = bytearray(_CHAR_TO_MAP.get(c, MAP_UNKNOWN) for c in raw)
    else:
        restored = bytearray(raw)
    
    assert restored[0] == 1   # MAP_JPEG
    assert restored[25] == 3  # MAP_TEXT
    assert restored[1] == 0   # MAP_UNMAPPED
