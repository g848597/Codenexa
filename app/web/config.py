"""Единая точка загрузки конфигурации из .env — больше нигде в коде os.environ не читаем напрямую."""
import os
import secrets
from dotenv import load_dotenv

load_dotenv()


def _bool(name, default=False):
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


class Settings:
    TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_BOT_USERNAME = os.getenv("TELEGRAM_BOT_USERNAME", "")
    TELEGRAM_WEBHOOK_SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET", "")

    CRYPTOBOT_API_TOKEN = os.getenv("CRYPTOBOT_API_TOKEN", "")
    CRYPTOBOT_NETWORK = os.getenv("CRYPTOBOT_NETWORK", "mainnet")

    JWT_SECRET = os.getenv("JWT_SECRET") or secrets.token_hex(32)
    JWT_TTL_DAYS = int(os.getenv("JWT_TTL_DAYS", "30"))

    GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")
    GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "")
    GOOGLE_REDIRECT_URI = os.getenv("GOOGLE_REDIRECT_URI", "")

    YANDEX_CLIENT_ID = os.getenv("YANDEX_CLIENT_ID", "")
    YANDEX_CLIENT_SECRET = os.getenv("YANDEX_CLIENT_SECRET", "")
    YANDEX_REDIRECT_URI = os.getenv("YANDEX_REDIRECT_URI", "")

    PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/")
    # Postgres (Supabase). Пример:
    # postgresql://postgres:PASSWORD@db.xxxxx.supabase.co:5432/postgres
    DATABASE_URL = os.getenv("DATABASE_URL", "")

    # Ключи Supabase API (пригодятся для Storage/Auth, если понадобятся позже —
    # текущий код работает напрямую по SQL и их не использует).
    SUPABASE_URL = os.getenv("SUPABASE_URL", "")
    SUPABASE_PUBLISHABLE_KEY = os.getenv("SUPABASE_PUBLISHABLE_KEY", "")
    SUPABASE_SECRET_KEY = os.getenv("SUPABASE_SECRET_KEY", "")

    # === Админ-доступ ===
    # Никакой отдельной роли в БД нет намеренно — для старта достаточно allow-list
    # по email и/или telegram_id из .env. Кто угодно из списка получает isAdmin=true
    # в /api/auth/me и доступ к admin-эндпоинтам (/api/investors/admin/*).
    ADMIN_EMAILS = {
        e.strip().lower() for e in os.getenv("ADMIN_EMAILS", "").split(",") if e.strip()
    }
    ADMIN_TELEGRAM_IDS = {
        t.strip() for t in os.getenv("ADMIN_TELEGRAM_IDS", "").split(",") if t.strip()
    }

    # === Загрузка файлов (фото инвесторов) ===
    UPLOAD_DIR = os.getenv("UPLOAD_DIR", "./data/uploads")
    MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(5 * 1024 * 1024)))  # 5MB

    @property
    def google_configured(self):
        return bool(self.GOOGLE_CLIENT_ID and self.GOOGLE_CLIENT_SECRET)

    @property
    def yandex_configured(self):
        return bool(self.YANDEX_CLIENT_ID and self.YANDEX_CLIENT_SECRET)


settings = Settings()

if not settings.TELEGRAM_BOT_TOKEN:
    # Не роняем импорт — но громко предупреждаем в логах, т.к. без токена
    # не будет работать ни проверка initData, ни платежи Stars.
    print("[config] ВНИМАНИЕ: TELEGRAM_BOT_TOKEN не задан в .env")

if not settings.DATABASE_URL:
    print("[config] ВНИМАНИЕ: DATABASE_URL не задан в .env — подключение к Postgres/Supabase не настроено")
