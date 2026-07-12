"""Единая точка аутентификации запроса. Понимает два формата заголовка
Authorization, оба уже используются/ожидаются во фронтенде:

  Authorization: tma <initData>      — когда мини-апп открыт внутри Telegram
  Authorization: Bearer <jwt>        — сессия после email/Google/Yandex-логина

Если пользователь авторизован через Telegram впервые — автоматически
создаём (или подтягиваем) учётную запись, никакого отдельного шага
"регистрации" через Telegram не требуется (Модуль: одно касание = вход).
"""
from fastapi import Header, HTTPException

from app.web.api.telegram_auth import validate_init_data
from app.web import repo, security
from app.web.config import settings


def is_admin_user(user: dict | None) -> bool:
    """Allow-list по email/telegram_id из .env — см. комментарий в config.py.
    Намеренно нет отдельной роли в БД: для одного-двух администраторов
    allow-list проще, безопаснее (нельзя случайно назначить роль через баг в
    форме редактирования профиля) и не требует миграции для MVP."""
    if not user:
        return False
    email = (user.get("email") or "").strip().lower()
    tg_id = user.get("telegram_id")
    if email and email in settings.ADMIN_EMAILS:
        return True
    if tg_id and str(tg_id) in settings.ADMIN_TELEGRAM_IDS:
        return True
    return False


def _get_or_create_telegram_user(tg_user: dict):
    tg_id = tg_user.get("id")
    if not tg_id:
        return None
    existing = repo.get_user_by_telegram_id(tg_id)
    if existing:
        repo.touch_login(existing["id"])
        return existing
    return repo.create_user(
        telegram_id=tg_id,
        first_name=tg_user.get("first_name"),
        last_name=tg_user.get("last_name"),
        avatar_url=None,
    )


async def get_current_user(authorization: str | None = Header(default=None)):
    user = try_get_current_user_value(authorization)
    if not user:
        raise HTTPException(status_code=401, detail="Требуется авторизация")
    return user


async def get_current_user_optional(authorization: str | None = Header(default=None)):
    return try_get_current_user_value(authorization)


def try_get_current_user_value(authorization: str | None):
    if not authorization:
        return None

    if authorization.startswith("tma "):
        init_data = authorization[4:]
        payload = validate_init_data(init_data)
        if not payload or not payload.get("user"):
            return None
        return _get_or_create_telegram_user(payload["user"])

    if authorization.startswith("Bearer "):
        token = authorization[7:]
        decoded = security.decode_session_token(token)
        if not decoded:
            return None
        jti = decoded.get("jti")
        if not jti or not repo.is_session_valid(jti):
            return None
        return repo.get_user_by_id(int(decoded["sub"]))

    return None


async def get_current_admin(authorization: str | None = Header(default=None)):
    """Требует не только валидную сессию, но и членство в admin allow-list.
    403 (а не 404), чтобы не путать с 'ресурс не найден' — но без утечки
    деталей о том, кто именно есть в allow-list."""
    user = try_get_current_user_value(authorization)
    if not user:
        raise HTTPException(status_code=401, detail="Требуется авторизация")
    if not is_admin_user(user):
        raise HTTPException(status_code=403, detail="Недостаточно прав")
    return user
