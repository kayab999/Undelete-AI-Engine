"""Resource caps for adversary-controlled input (plan task 1.7).

Covers the parts that do not require OS namespaces: image/zip decompression
bounds, libmagic probe bounds, and worker RLIMITs.
"""

from __future__ import annotations

import io
import struct
import sys
import zipfile
import zlib

from PIL import Image

from src.utils import pipeline, validators
from src.utils.validators import DOCXValidator, PNGValidator, ZIPValidator


def _zip_bytes(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def _mark_first_entry_encrypted(data: bytes) -> bytes:
    """Set the encryption bit in the first central-directory entry."""
    pos = data.find(b"PK\x01\x02")
    assert pos != -1
    (flags,) = struct.unpack_from("<H", data, pos + 8)
    return data[: pos + 8] + struct.pack("<H", flags | 0x1) + data[pos + 10 :]


def _patch_first_entry_uncompressed_size(data: bytes, size: int) -> bytes:
    """Make the central directory lie about an entry's expanded size."""
    pos = data.find(b"PK\x01\x02")
    assert pos != -1
    return data[: pos + 24] + struct.pack("<I", size) + data[pos + 28 :]


def _png_header(width: int, height: int) -> bytes:
    """A PNG signature + IHDR (+ IEND) with arbitrary declared dimensions."""
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    chunk = (
        struct.pack(">I", len(ihdr))
        + b"IHDR"
        + ihdr
        + struct.pack(">I", zlib.crc32(b"IHDR" + ihdr) & 0xFFFFFFFF)
    )
    iend = (
        struct.pack(">I", 0)
        + b"IEND"
        + struct.pack(">I", zlib.crc32(b"IEND") & 0xFFFFFFFF)
    )
    return b"\x89PNG\r\n\x1a\n" + chunk + iend + b"\x00" * 64


# ── Image decompression ──────────────────────────────────────────────────


def test_png_with_absurd_dimensions_is_rejected_without_decoding():
    score = PNGValidator().validate(_png_header(60000, 60000))
    assert score == 0.0


def test_png_dimension_cap_is_configurable(monkeypatch):
    monkeypatch.setattr(validators, "_MAX_IMAGE_PIXELS", 50)
    assert PNGValidator().validate(_png_header(10, 10)) == 0.0


def test_valid_small_png_still_scores():
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color=(10, 20, 30)).save(buf, format="PNG")
    data = buf.getvalue()
    assert len(data) >= 100
    assert PNGValidator().validate(data) >= 0.5


# ── Zip bombs ────────────────────────────────────────────────────────────


def test_normal_zip_still_scores():
    assert ZIPValidator().validate(_zip_bytes({"a.txt": b"hello" * 100})) >= 0.5


def test_zip_declared_size_cap_rejects_before_extraction(monkeypatch):
    monkeypatch.setattr(validators, "_MAX_ZIP_UNCOMPRESSED_BYTES", 1024)
    assert ZIPValidator().validate(_zip_bytes({"a.txt": b"a" * 2048})) == 0.0


def test_zip_lying_header_is_caught_by_actual_read_cap(monkeypatch):
    monkeypatch.setattr(validators, "_MAX_ZIP_UNCOMPRESSED_BYTES", 1024)
    # 4 MB of real data behind a 100 MB declared size: the bounded read stops
    # after the first 1 MB chunk instead of trusting the header.
    data = _patch_first_entry_uncompressed_size(
        _zip_bytes({"a.txt": b"a" * (4 * 1024 * 1024)}), 100 * 1024 * 1024
    )
    assert ZIPValidator().validate(data) == 0.0


def test_zip_compression_ratio_cap_rejects(monkeypatch):
    monkeypatch.setattr(validators, "_MAX_ZIP_RATIO", 1.0)
    assert ZIPValidator().validate(_zip_bytes({"a.txt": b"a" * 4096})) == 0.0


def test_zip_entry_count_cap_rejects(monkeypatch):
    monkeypatch.setattr(validators, "_MAX_ZIP_ENTRIES", 1)
    data = _zip_bytes({"a.txt": b"a", "b.txt": b"b"})
    assert ZIPValidator().validate(data) == 0.0


def test_encrypted_zip_entry_is_rejected():
    data = _mark_first_entry_encrypted(_zip_bytes({"a.txt": b"secret"}))
    assert ZIPValidator().validate(data) == 0.0


def test_docx_validator_applies_the_same_zip_caps(monkeypatch):
    monkeypatch.setattr(validators, "_MAX_ZIP_UNCOMPRESSED_BYTES", 1024)
    data = _zip_bytes(
        {
            "[Content_Types].xml": b"<Types/>",
            "word/document.xml": b"x" * 4096,
        }
    )
    assert DOCXValidator().validate(data) == 0.0


# ── libmagic probe bound ────────────────────────────────────────────────


def test_magic_probe_is_bounded(monkeypatch):
    from src.utils import validator_base

    seen: list[bytes] = []

    class FakeMagic:
        def from_buffer(self, data):
            seen.append(data)
            return "application/zip"

    validator = validators.ZIPValidator()
    validator.magic_checker = FakeMagic()
    monkeypatch.setattr(validator_base, "_MAGIC_PROBE_BYTES", 16)

    validator.validate_magic(b"x" * 4096)

    assert seen == [b"x" * 16]


# ── Worker RLIMITs ──────────────────────────────────────────────────────


class FakeResource:
    RLIMIT_AS = 1
    RLIMIT_CPU = 2
    RLIMIT_CORE = 3
    RLIMIT_NOFILE = 4
    RLIMIT_NPROC = 5
    RLIM_INFINITY = -1

    def __init__(self, hard: dict[int, int] | None = None):
        hard = hard or {}
        self.limits = {n: (hard.get(n, self.RLIM_INFINITY), hard.get(n, self.RLIM_INFINITY)) for n in (1, 2, 3, 4, 5)}
        self.calls: list[tuple[int, tuple[int, int]]] = []
        self.fail_on: set[int] = set()

    def getrlimit(self, which):
        return self.limits[which]

    def setrlimit(self, which, value):
        if which in self.fail_on:
            raise OSError("not permitted")
        self.limits[which] = value
        self.calls.append((which, value))


def _install_fake_resource(monkeypatch, fake: FakeResource):
    monkeypatch.setitem(sys.modules, "resource", fake)


def test_worker_rlimits_are_applied(monkeypatch):
    fake = FakeResource()
    _install_fake_resource(monkeypatch, fake)
    monkeypatch.setenv("UNDELETE_WORKER_MEM_LIMIT_MB", "128")
    monkeypatch.setenv("UNDELETE_WORKER_CPU_SEC", "60")
    monkeypatch.setenv("UNDELETE_WORKER_NOFILE", "32")
    monkeypatch.setenv("UNDELETE_WORKER_NPROC", "64")

    pipeline._apply_worker_rlimits()

    assert fake.limits[FakeResource.RLIMIT_AS] == (128 * 1024 * 1024,) * 2
    assert fake.limits[FakeResource.RLIMIT_CPU] == (60, 60)
    assert fake.limits[FakeResource.RLIMIT_CORE] == (0, 0)
    assert fake.limits[FakeResource.RLIMIT_NOFILE] == (32, 32)
    assert fake.limits[FakeResource.RLIMIT_NPROC] == (64, 64)


def test_worker_rlimits_never_exceed_the_host_hard_limit(monkeypatch):
    fake = FakeResource(hard={FakeResource.RLIMIT_NOFILE: 16})
    _install_fake_resource(monkeypatch, fake)
    monkeypatch.setenv("UNDELETE_WORKER_NOFILE", "9999")

    pipeline._apply_worker_rlimits()

    assert fake.limits[FakeResource.RLIMIT_NOFILE] == (16, 16)


def test_worker_rlimit_failure_is_best_effort(monkeypatch):
    fake = FakeResource()
    fake.fail_on = {FakeResource.RLIMIT_NPROC}
    _install_fake_resource(monkeypatch, fake)

    pipeline._apply_worker_rlimits()  # must not raise

    assert fake.limits[FakeResource.RLIMIT_NOFILE] != (FakeResource.RLIM_INFINITY,) * 2


def test_worker_limit_env_defaults(monkeypatch):
    monkeypatch.delenv("UNDELETE_WORKER_NOFILE", raising=False)
    monkeypatch.delenv("UNDELETE_WORKER_NPROC", raising=False)
    assert pipeline._worker_nofile_limit() == 256
    assert pipeline._worker_nproc_limit() == 4096
