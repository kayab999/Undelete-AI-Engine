import os
import tempfile
from src.utils.reporter import ScanReporter, MAP_UNMAPPED, MAP_JPEG, MAP_PNG, MAP_TEXT, MAP_DISCARDED

def test_reporter_uses_bytearray():
    """ScanReporter.map_data must be a bytearray."""
    r = ScanReporter(100)
    assert isinstance(r.map_data, bytearray)
    assert len(r.map_data) == 100

def test_reporter_initial_state_all_zero():
    """All bytes should be 0 (MAP_UNMAPPED) on init."""
    r = ScanReporter(50)
    for b in r.map_data:
        assert b == MAP_UNMAPPED

def test_reporter_update_sets_correct_bytes():
    """update() should set the correct byte values."""
    r = ScanReporter(100)
    r.update(10, 1)   # JPEG
    r.update(20, 2)   # PNG
    r.update(30, 3)   # TEXT
    r.update(40, -1)  # DISCARDED
    
    assert r.map_data[10] == MAP_JPEG
    assert r.map_data[20] == MAP_PNG
    assert r.map_data[30] == MAP_TEXT
    assert r.map_data[40] == MAP_DISCARDED
    assert r.map_data[0] == MAP_UNMAPPED

def test_reporter_update_out_of_bounds_no_crash():
    """update() with out-of-range index should not crash."""
    r = ScanReporter(10)
    r.update(-1, 1)
    r.update(100, 1)
    assert all(b == MAP_UNMAPPED for b in r.map_data)

def test_reporter_get_progress_string():
    """get_progress_string() should return characters, not bytes."""
    r = ScanReporter(10, columns=5)
    r.update(0, 1)  # J
    r.update(1, 2)  # P
    result = r.get_progress_string()
    assert "J" in result
    assert "P" in result
    assert "." in result

def test_reporter_to_dict_uses_list():
    """to_dict() should serialize map_data as a list of integers."""
    r = ScanReporter(10)
    r.update(0, 1)
    d = r.to_dict()
    assert isinstance(d["map_data"], list)
    assert d["map_data"][0] == MAP_JPEG

def test_reporter_from_dict_string_list_compat():
    """from_dict() should handle old string-based map_data format."""
    data = {
        "total_blocks": 10,
        "columns": 5,
        "map_data": ["J", "P", ".", ".", ".", ".", ".", ".", ".", "."]
    }
    r = ScanReporter.from_dict(data)
    assert isinstance(r.map_data, bytearray)
    assert r.map_data[0] == MAP_JPEG
    assert r.map_data[1] == MAP_PNG
    assert r.map_data[2] == MAP_UNMAPPED

def test_reporter_from_dict_int_list():
    """from_dict() should handle new integer-based list format."""
    data = {
        "total_blocks": 10,
        "columns": 5,
        "map_data": [1, 2, 0, 0, 0, 0, 0, 0, 0, 0]
    }
    r = ScanReporter.from_dict(data)
    assert isinstance(r.map_data, bytearray)
    assert r.map_data[0] == MAP_JPEG
    assert r.map_data[1] == MAP_PNG

def test_reporter_checkpoint_roundtrip():
    """Save and load a checkpoint, verify map_data survives."""
    with tempfile.TemporaryDirectory() as tmp:
        ckpt = os.path.join(tmp, "ckpt.json")
        r1 = ScanReporter(20)
        r1.update(5, 1)
        r1.update(15, 3)
        r1.save_checkpoint(ckpt)
        
        r2 = ScanReporter.load_checkpoint(ckpt)
        assert r2 is not None
        assert r2.map_data[5] == MAP_JPEG
        assert r2.map_data[15] == MAP_TEXT

def test_reporter_last_processed_block():
    """last_processed_block should return the highest non-zero index."""
    r = ScanReporter(100)
    assert r.last_processed_block == -1
    r.update(10, 1)
    r.update(50, 2)
    assert r.last_processed_block == 50
