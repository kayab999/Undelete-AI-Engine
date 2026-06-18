import struct
from pathlib import Path
from typing import Dict, Optional
from src.utils.logger import logger

class MFTScraper:
    """
    Scrapes a disk image for NTFS Master File Table (MFT) records.
    Extracts filenames and data run information to guide the AI.
    """
    MFT_RECORD_SIZE = 1024
    SIGNATURE = b"FILE"

    def __init__(self, image_path: str):
        self.image_path = Path(image_path).resolve()
        self.found_files = []

    def scrape(self, start_offset: int = 0, max_records: int = 100000):
        """
        Scans for 'FILE' signatures and attempts to parse MFT records.
        """
        logger.info(f"Starting MFT scrape on {self.image_path}")
        
        if not self.image_path.exists():
            return []

        with open(self.image_path, "rb") as f:
            f.seek(start_offset)
            count = 0
            while count < max_records:
                data = f.read(self.MFT_RECORD_SIZE)
                if not data:
                    break
                
                if data.startswith(self.SIGNATURE):
                    entry = self._parse_record(data)
                    if entry:
                        self.found_files.append(entry)
                count += 1
                
        logger.info(f"MFT Scrape completed. Found {len(self.found_files)} potential file records.")
        return self.found_files

    def _parse_record(self, data: bytes) -> Optional[Dict]:
        """
        Very basic MFT parser to extract filename from $FILE_NAME attribute.
        """
        try:
            # Offset to first attribute is at 0x14
            attr_offset = struct.unpack("<H", data[0x14:0x16])[0]
            
            filename = "Unknown"
            flags = struct.unpack("<H", data[0x16:0x18])[0]
            is_directory = bool(flags & 0x0002)
            is_deleted = not bool(flags & 0x0001)

            curr_offset = attr_offset
            while curr_offset < len(data) - 8:
                attr_type = struct.unpack("<I", data[curr_offset:curr_offset+4])[0]
                if attr_type == 0xFFFFFFFF: # End of attributes
                    break
                
                attr_len = struct.unpack("<I", data[curr_offset+4:curr_offset+8])[0]
                
                if attr_type == 0x30: # $FILE_NAME
                    # Name length is at attr_offset + 0x58 (relative to attribute start)
                    # But wait, we need to handle resident/non-resident
                    # Resident attribute header is 24 bytes
                    res_header_len = 24
                    name_info_offset = curr_offset + res_header_len + 0x40
                    name_len = data[name_info_offset]
                    raw_name = data[name_info_offset+2:name_info_offset+2+(name_len*2)]
                    filename = raw_name.decode("utf-16le", errors="ignore")
                
                if attr_len <= 0:
                    break
                curr_offset += attr_len

            if filename != "Unknown":
                return {
                    "filename": filename,
                    "is_directory": is_directory,
                    "is_deleted": is_deleted
                }
        except Exception:
            # logger.debug(f"Failed to parse MFT record candidate: {e}")
            pass
        return None

if __name__ == "__main__":
    # Test on the test disk
    scraper = MFTScraper("data/test_disks/test_disk.img")
    files = scraper.scrape()
    for f in files:
        status = "DELETED" if f["is_deleted"] else "ACTIVE"
        print(f"[{status}] {f['filename']}")
