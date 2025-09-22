import json
import os
from typing import Any, Dict


class JSONUtils:
    """
    Helpers for reading and writing JSON files with UTF-8 encoding.
    """

    @staticmethod
    def save_json(data: Dict[str, Any], path: str) -> None:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    @staticmethod
    def load_json(path: str) -> Dict[str, Any]:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)


