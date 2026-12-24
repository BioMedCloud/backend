"""
Trusted size of a task's input file, used by the Lambda trigger to select an instance type.
"""
from loguru import logger

from src.utils.s3_client import get_object_size


def get_trusted_input_file_size(task_id: str, url: str, stored_size: int | None) -> int | None:
    """
    Return the size in bytes, or None if it's unknown. Sizes reported by the browser are never used:
    - for S3 files, read the size from S3 right before the task starts;
    - for cloud drive files, use the stored size, which the backend got from the drive when the file was added.
      The stored size is also the fallback if S3 can't be read.
    """
    size, source = None, "unknown"
    if url.startswith("s3://"):
        size, source = get_object_size(url), "s3"
    if not size and stored_size and stored_size > 0:
        size, source = stored_size, "database"
    if not size:
        logger.warning(f"Task {task_id}: input file size is unknown, the default job queue will be used")
        return None
    logger.info(f"Task {task_id}: input file size is {size} bytes (source: {source})")
    return size
