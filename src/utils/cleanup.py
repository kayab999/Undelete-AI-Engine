import shutil
import time
from pathlib import Path
from src.utils.logger import logger

def cleanup_scratch_directory(directory: str, max_age_seconds: int = 3600):
    """
    Cleans up files in a scratch directory older than max_age_seconds.
    Designed to prevent accumulation of stale temporary files.
    """
    dir_path = Path(directory)
    if not dir_path.exists():
        return

    logger.info(f"Starting cleanup of: {directory}")
    now = time.time()
    count = 0
    
    for item in dir_path.iterdir():
        if item.is_file() or item.is_dir():
            try:
                # Check file modification time
                mtime = item.stat().st_mtime
                if now - mtime > max_age_seconds:
                    if item.is_file():
                        item.unlink()
                    else:
                        shutil.rmtree(item)
                    logger.debug(f"Removed stale scratch item: {item}")
                    count += 1
            except Exception as e:
                logger.error(f"Failed to remove {item}: {e}")
                
    logger.info(f"Cleanup finished. Removed {count} items.")
