import os
from pathlib import Path


class Config:
    """
    Central configuration for the Rubrics Automation Service.

    All paths are absolute to avoid CWD-dependent bugs when running via uvicorn.
    """

    # === Paths ===
    APP_DIR = Path(__file__).resolve().parent
    ROOT_DIR = APP_DIR.parent
    DATA_DIR = (ROOT_DIR / "data").resolve()
    INPUT_DIR = (DATA_DIR / "input").resolve()
    TEMP_DIR = (DATA_DIR / "temp").resolve()
    MASTER_JSON = (DATA_DIR / "master.json").resolve()

    # === API Keys & Model Config ===
    # Read from environment variables only (do not hardcode secrets)
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL = os.getenv("MODEL_NAME", "gemini-2.5-flash")

    # === File Settings ===
    ALLOWED_EXTENSIONS = {".pdf"}
    MAX_UPLOAD_SIZE_MB = 25  # Limit file uploads

    # === UI / Server Settings ===
    HOST = os.getenv("HOST", "0.0.0.0")
    PORT = int(os.getenv("PORT", "8000"))
    DEBUG = os.getenv("DEBUG", "true").lower() == "true"

    # === Processing Settings ===
    PDF_OVERLAP = int(os.getenv("PDF_OVERLAP", "2"))  # Overlap when chunking PDFs

