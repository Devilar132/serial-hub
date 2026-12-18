import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'data' / 'serial_hub.db'}")
SECRET_KEY = os.getenv("SECRET_KEY", "change-me-in-production-use-openssl-rand")
SESSION_COOKIE = "sn_session"
SESSION_MAX_AGE = 60 * 60 * 12  # 12h
LEGACY_API_BASE = os.getenv("LEGACY_API_BASE", "http://172.233.25.218:85")