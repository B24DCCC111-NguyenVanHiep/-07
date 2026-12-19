import os


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


class Config:

    DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
    DB_PORT = int(os.getenv("DB_PORT", "3306"))
    DB_NAME = os.getenv("DB_NAME", "ecommerce_db")
    DB_USER = os.getenv("DB_USER", "ecom_app")

    DB_PASSWORD = os.getenv("DB_PASSWORD", "EcomApp@2026!")


    APP_HOST = os.getenv("APP_HOST", "127.0.0.1")
    APP_PORT = int(os.getenv("APP_PORT", "5000"))
    SERVER_THREADS = int(os.getenv("SERVER_THREADS", "32"))


    _legacy = _bool("ENABLE_IMPROVEMENT", False)
    ENABLE_POOL = _bool("ENABLE_POOL", _legacy)
    ENABLE_CACHE = _bool("ENABLE_CACHE", _legacy)

    POOL_SIZE = int(os.getenv("POOL_SIZE", "16"))
    POOL_WAIT_SECONDS = float(os.getenv("POOL_WAIT_SECONDS", "5"))
    CACHE_TTL_SECONDS = int(os.getenv("CACHE_TTL_SECONDS", "10"))


    MAX_ITEMS_PER_ORDER = 20
    MAX_QTY_PER_ITEM = 100
    DB_MAX_RETRIES = 3


    ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")

    LOG_FILE = os.getenv("LOG_FILE", "web_access.log")
