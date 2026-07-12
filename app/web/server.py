"""Точка входа. Раздаёт webapp/ на "/" и API на "/api" с одного и того же
процесса и домена — поэтому фронтенду не нужен CORS (см. комментарий в
webapp/src/config/docsApi.js, который уже был написан в расчёте на эту схему).

Запуск локально:
    uvicorn app.web.server:app --reload --port 8000

Продакшн (Railway/любой Docker-хостинг):
    uvicorn app.web.server:app --host 0.0.0.0 --port $PORT
"""
import os

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.web.api import auth, billing, investors, telegram_webhook
from app.web.config import settings
from app.web.db import init_db

app = FastAPI(title="CodeNexa API")

init_db()

app.include_router(auth.router)
app.include_router(billing.router)
app.include_router(investors.router)
app.include_router(telegram_webhook.router)

os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=settings.UPLOAD_DIR), name="uploads")

WEBAPP_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "webapp")

# /uploads смонтирован ДО статики фронтенда (порядок mount() в Starlette
# важен: более специфичный путь должен быть зарегистрирован первым, иначе
# StaticFiles(directory=WEBAPP_DIR) на "/" перехватит /uploads/* и будет
# отдавать 404 из webapp/, а не реальные файлы).
if os.path.isdir(WEBAPP_DIR):
    app.mount("/", StaticFiles(directory=WEBAPP_DIR, html=True), name="webapp")
