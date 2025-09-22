import os
import shutil
from typing import Optional


class FileUtils:
    """
    File helpers for directory management.
    """

    @staticmethod
    def cleanup_directory(path: str) -> None:
        if os.path.exists(path):
            shutil.rmtree(path)
        os.makedirs(path, exist_ok=True)

    @staticmethod
    def ensure_dir(path: str) -> None:
        os.makedirs(path, exist_ok=True)


