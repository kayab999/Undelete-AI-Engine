import base64
import os
import json
import time
import zlib

# Byte-level map constants: compact representation for large disk images
MAP_UNMAPPED = 0
MAP_JPEG = 1
MAP_PNG = 2
MAP_TEXT = 3
MAP_DISCARDED = 4
MAP_ZIP = 5
MAP_DOCX = 6
MAP_MP4 = 7
MAP_UNKNOWN = 8

_MAP_TO_CHAR = {
    MAP_UNMAPPED: ".",
    MAP_JPEG: "J",
    MAP_PNG: "P",
    MAP_TEXT: "T",
    MAP_DISCARDED: "X",
    MAP_ZIP: "Z",
    MAP_DOCX: "D",
    MAP_MP4: "M",
    MAP_UNKNOWN: "?",
}

_CHAR_TO_MAP = {v: k for k, v in _MAP_TO_CHAR.items()}

# Legacy string symbols → byte values (for checkpoint compat)
_LABEL_TO_BYTE = {
    0: MAP_UNKNOWN,
    1: MAP_JPEG,
    2: MAP_PNG,
    3: MAP_TEXT,
    4: MAP_ZIP,
    5: MAP_DOCX,
    6: MAP_MP4,
    -1: MAP_DISCARDED,
}

# Checkpoints inline the map only for small disks; large maps are compressed.
INLINE_MAP_LIMIT_BLOCKS = 100_000


def map_to_checkpoint(map_data: bytearray | bytes) -> dict:
    raw = bytes(map_data)
    if len(raw) <= INLINE_MAP_LIMIT_BLOCKS:
        return {"map_data": list(raw), "length": len(raw)}
    packed = zlib.compress(raw, 6)
    return {
        "map_data_b64": base64.b64encode(packed).decode("ascii"),
        "map_encoding": "zlib+base64",
        "length": len(raw),
    }


def map_from_checkpoint(payload: dict) -> bytearray:
    length = int(payload.get("length") or 0)
    if payload.get("map_data_b64"):
        packed = base64.b64decode(payload["map_data_b64"])
        raw = zlib.decompress(packed)
        if length and len(raw) != length:
            raise ValueError(
                f"checkpoint reporter map length mismatch: {len(raw)} != {length}"
            )
        return bytearray(raw)
    raw = payload.get("map_data")
    if isinstance(raw, list):
        if raw and isinstance(raw[0], str):
            return bytearray(_CHAR_TO_MAP.get(c, MAP_UNKNOWN) for c in raw)
        return bytearray(raw)
    if isinstance(raw, str):
        return bytearray(_CHAR_TO_MAP.get(c, MAP_UNKNOWN) for c in raw)
    return bytearray()

class ScanReporter:
    """
    Generates a visual 'Map' of the disk scan using a compact bytearray.
    """
    def __init__(self, total_blocks, columns=64, metadata=None):
        self.total_blocks = total_blocks
        self.columns = columns
        self.metadata = metadata or {}
        self.start_time = time.time()
        self.map_data = bytearray(total_blocks)  # 0 = unmapped

    def update(self, block_index, label_id):
        if 0 <= block_index < self.total_blocks:
            self.map_data[block_index] = _LABEL_TO_BYTE.get(label_id, MAP_UNKNOWN)

    def get_progress_string(self):
        rows = []
        for i in range(0, self.total_blocks, self.columns):
            row = "".join(_MAP_TO_CHAR.get(b, "?") for b in self.map_data[i:i + self.columns])
            rows.append(row)
        return "\n".join(rows)

    def save_map(self, file_path):
        with open(file_path, "w") as f:
            f.write(self.get_progress_string())

    def to_dict(self):
        return {
            "total_blocks": self.total_blocks,
            "columns": self.columns,
            "map_data": list(self.map_data),
            "metadata": self.metadata,
            "start_time": self.start_time,
            "timestamp": time.time()
        }

    @classmethod
    def from_dict(cls, data):
        reporter = cls(data["total_blocks"], columns=data.get("columns", 64))
        raw = data["map_data"]
        if isinstance(raw, list):
            if raw and isinstance(raw[0], str):
                reporter.map_data = bytearray(_CHAR_TO_MAP.get(c, MAP_UNKNOWN) for c in raw)
            else:
                reporter.map_data = bytearray(raw)
        else:
            reporter.map_data = bytearray(raw)
        return reporter

    def save_checkpoint(self, file_path):
        with open(file_path, "w") as f:
            json.dump(self.to_dict(), f)

    @classmethod
    def load_checkpoint(cls, file_path):
        if not os.path.exists(file_path):
            return None
        with open(file_path, "r") as f:
            data = json.load(f)
        return cls.from_dict(data)

    @property
    def last_processed_block(self):
        for i in range(self.total_blocks - 1, -1, -1):
            if self.map_data[i] != MAP_UNMAPPED:
                return i
        return -1

class ForensicReporter:
    """
    Generates a formal forensic report of the entire recovery session.
    """
    def __init__(self, image_path: str, image_hash: str, output_dir: str):
        self.data = {
            "version": __import__("src.version", fromlist=["__version__"]).__version__,
            "session": {
                "start_time": time.strftime("%Y-%m-%d %H:%M:%S"),
                "image_path": str(image_path),
                "image_sha256": image_hash,
                "output_directory": str(output_dir)
            },
            "findings": {
                "total_fragments_found": 0,
                "recovered_files": []
            },
            "system_info": {
                "os": os.name,
                "platform": "linux" # Assumed for this build
            }
        }

    def add_finding(
        self,
        filename: str,
        file_type: str,
        integrity_score: float,
        size_bytes: int,
        bucket: str = "unknown",
    ):
        self.data["findings"]["recovered_files"].append({
            "name": filename,
            "type": file_type,
            "integrity": f"{integrity_score:.2%}",
            "size_bytes": size_bytes,
            "bucket": bucket,
        })
        self.data["findings"]["total_fragments_found"] += 1

    def save_report(self, file_path: str):
        """Saves the report as a formatted JSON and a Markdown summary (atomic writes)."""
        from src.utils.io_atomic import write_text_atomic

        self.data["session"]["end_time"] = time.strftime("%Y-%m-%d %H:%M:%S")

        write_text_atomic(file_path, json.dumps(self.data, indent=4))

        md_path = file_path.replace(".json", ".md")
        lines = [
            "# Forensic Recovery Report\n\n",
            f"**Image:** `{self.data['session']['image_path']}`\n",
            f"**SHA256:** `{self.data['session']['image_sha256']}`\n\n",
            "## Summary\n",
            f"- **Recovered Files:** {self.data['findings']['total_fragments_found']}\n",
            f"- **End Time:** {self.data['session']['end_time']}\n\n",
            "## Recovered Files\n",
            "| Filename | Type | Bucket | Integrity | Size |\n",
            "| --- | --- | --- | --- | --- |\n",
        ]
        for f_info in self.data["findings"]["recovered_files"]:
            lines.append(
                f"| {f_info['name']} | {f_info['type']} | {f_info.get('bucket', 'unknown')} "
                f"| {f_info['integrity']} | {f_info['size_bytes']} |\n"
            )
        write_text_atomic(md_path, "".join(lines))

if __name__ == "__main__":
    reporter = ScanReporter(1024)
    reporter.update(10, 1) # JPEG
    reporter.update(11, 1)
    reporter.update(100, 3) # TEXT
    print(reporter.get_progress_string())
