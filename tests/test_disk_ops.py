import os
import pytest
import tempfile
from src.utils.disk_ops import DiskImageReader

@pytest.fixture
def temp_disk_image():
    with tempfile.NamedTemporaryFile(delete=False) as tmp:
        # Create a 1KB file with some dummy data
        tmp.write(os.urandom(1024))
        tmp_path = tmp.name
    yield tmp_path
    if os.path.exists(tmp_path):
        os.remove(tmp_path)

def test_disk_reader_initialization(temp_disk_image):
    reader = DiskImageReader(temp_disk_image, block_size=512)
    assert reader.total_blocks == 2
    assert reader.file_size == 1024
    reader.close()

def test_read_block(temp_disk_image):
    with DiskImageReader(temp_disk_image, block_size=512) as reader:
        block0 = reader.read_block(0)
        assert len(block0) == 512
        
        block1 = reader.read_block(1)
        assert len(block1) == 512

def test_read_out_of_bounds(temp_disk_image):
    with DiskImageReader(temp_disk_image, block_size=512) as reader:
        with pytest.raises(IndexError):
            reader.read_block(2)

def test_invalid_path():
    with pytest.raises(ValueError, match="does not exist"):
        DiskImageReader("/non/existent/path/to/image.img")


def test_empty_image_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("UNDELETE_IMAGE_ROOTS", str(tmp_path))
    empty = tmp_path / "empty.img"
    empty.write_bytes(b"")
    with pytest.raises(ValueError, match="empty"):
        DiskImageReader(str(empty))
