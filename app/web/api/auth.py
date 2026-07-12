import re
import secrets
import time
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, EmailStr, field_validator

from app.web import repo, security
from app.web.api.telegram_auth import validate_init_data
from app.web.config import settings
from app.web.deps import get_current_user, is_admin_user

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Простой rate-limit в памяти процесса: N попыток на email/ip за окно времени.
# Для одного инстанса достаточно; при масштабировании на несколько воркеров
# заменить на Redis.
_attempts: dict[str, list[float]] = {}
RATE_LIMIT_WINDOW = 15 * 60
RATE_LIMIT_MAX = 8


def _rate_limit(key: str):
    now = time.time()
    bucket = [t for t in _attempts.get(key, []) if now - t < RATE_LIMIT_WINDOW]
    if len(bucket) >= RATE_LIMIT_MAX:
        raise HTTPException(status_code=429, detail="Слишком много попыток. Попробуйте позже.")
    bucket.append(now)
    _attempts[key] = bucket


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    return (fwd.split(",")[0].strip() if fwd else request.client.host) or "unknown"


def _issue_token_response(user_id: int, request: Request):
    token, token_id = security.issue_session_token(user_id)
    repo.create_session(
        user_id=user_id,
        token_id=token_id,
        user_agent=request.headers.get("user-agent", ""),
        ip=_client_ip(request),
    )
    return token


def _public_user(user: dict) -> dict:
    return {
        "id": user["id"],
        "email": user.get("email"),
        "firstName": user.get("first_name"),
        "lastName": user.get("last_name"),
        "avatarUrl": user.get("avatar_url"),
        "hasTelegram": bool(user.get("telegram_id")),
        "hasGoogle": bool(user.get("google_id")),
        "hasYandex": bool(user.get("yandex_id")),
        "hasPassword": bool(user.get("password_hash")),
        "twoFaEnabled": bool(user.get("totp_enabled")),
        "createdAt": user.get("created_at"),
        "isAdmin": is_admin_user(user),
    }


# ---------- Email + пароль ----------

class RegisterBody(BaseModel):
    email: EmailStr
    password: str
    firstName: str | None = None

    @field_validator("password")
    @classmethod
    def password_strength(cls, v):
        if len(v) < 8:
            raise ValueError("Пароль должен быть не короче 8 символов")
        return v


class LoginBody(BaseModel):
    email: EmailStr
    password: str
    totpCode: str | None = None


@router.post("/register")
def register(body: RegisterBody, request: Request):
    _rate_limit(f"register:{_client_ip(request)}")
    if repo.get_user_by_email(body.email):
        raise HTTPException(status_code=409, detail="Этот email уже зарегистрирован")
    user = repo.create_user(
        email=body.email.lower(),
        password_hash=security.hash_password(body.password),
        first_name=body.firstName,
    )
    token = _issue_token_response(user["id"], request)
    return {"token": token, "user": _public_user(user)}


@router.post("/login")
def login(body: LoginBody, request: Request):
    _rate_limit(f"login:{body.email.lower()}:{_client_ip(request)}")
    user = repo.get_user_by_email(body.email)
    if not user or not security.verify_password(body.password, user.get("password_hash") or ""):
        raise HTTPException(status_code=401, detail="Неверный email или пароль")
    if user.get("totp_enabled"):
        if not body.totpCode:
            raise HTTPException(status_code=401, detail="Нужен код из приложения-аутентификатора", headers={"X-Requires-2FA": "1"})
        if not security.verify_totp(user["totp_secret"], body.totpCode):
            raise HTTPException(status_code=401, detail="Неверный код 2FA")
    repo.touch_login(user["id"])
    token = _issue_token_response(user["id"], request)
    return {"token": token, "user": _public_user(user)}


# ---------- Telegram (тихий вход внутри мини-аппа) ----------

class TelegramAuthBody(BaseModel):
    initData: str


@router.post("/telegram")
def telegram_auth(body: TelegramAuthBody, request: Request):
    payload = validate_init_data(body.initData)
    if not payload or not payload.get("user"):
        raise HTTPException(status_code=401, detail="Подпись Telegram initData недействительна")
    tg_user = payload["user"]
    user = repo.get_user_by_telegram_id(tg_user["id"])
    if not user:
        user = repo.create_user(
            telegram_id=tg_user["id"],
            first_name=tg_user.get("first_name"),
            last_name=tg_user.get("last_name"),
        )
    repo.touch_login(user["id"])
    token = _issue_token_response(user["id"], request)
    return {"token": token, "user": _public_user(user)}


# ---------- Текущий пользователь ----------

@router.get("/me")
def me(user: dict = Depends(get_current_user)):
    return {"user": _public_user(user)}


@router.post("/logout")
def logout(request: Request, user: dict = Depends(get_current_user)):
    """Отзывает текущую сессию (по jti из JWT). Для tma-сессий отзывать
    нечего — initData каждый раз проверяется заново самим Telegram."""
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        decoded = security.decode_session_token(auth[7:])
        if decoded and decoded.get("jti"):
            row = repo.get_conn().execute(
                "SELECT id FROM sessions WHERE token_id = ? AND user_id = ?",
                (decoded["jti"], user["id"]),
            ).fetchone()
            if row:
                repo.revoke_session(user["id"], row["id"])
    return {"ok": True}


# ---------- Сессии (устройства) — часть "безопасности аккаунта" ----------

@router.get("/sessions")
def sessions(user: dict = Depends(get_current_user)):
    return {"sessions": repo.list_sessions(user["id"])}


@router.post("/sessions/{session_id}/revoke")
def revoke_session(session_id: int, user: dict = Depends(get_current_user)):
    repo.revoke_session(user["id"], session_id)
    return {"ok": True}


@router.post("/sessions/revoke-all")
def revoke_all(request: Request, user: dict = Depends(get_current_user)):
    auth = request.headers.get("authorization", "")
    current_jti = None
    if auth.startswith("Bearer "):
        decoded = security.decode_session_token(auth[7:])
        current_jti = decoded.get("jti") if decoded else None
    repo.revoke_all_sessions(user["id"], except_token_id=current_jti)
    return {"ok": True}


# ---------- Смена пароля ----------

class ChangePasswordBody(BaseModel):
    currentPassword: str | None = None
    newPassword: str

    @field_validator("newPassword")
    @classmethod
    def strength(cls, v):
        if len(v) < 8:
            raise ValueError("Пароль должен быть не короче 8 символов")
        return v


@router.post("/change-password")
def change_password(body: ChangePasswordBody, user: dict = Depends(get_current_user)):
    if user.get("password_hash"):
        if not body.currentPassword or not security.verify_password(body.currentPassword, user["password_hash"]):
            raise HTTPException(status_code=401, detail="Текущий пароль неверен")
    repo.update_user(user["id"], password_hash=security.hash_password(body.newPassword))
    return {"ok": True}


# ---------- 2FA (TOTP) ----------

@router.post("/2fa/setup")
def setup_2fa(user: dict = Depends(get_current_user)):
    secret = security.new_totp_secret()
    repo.update_user(user["id"], totp_secret=secret)
    label = user.get("email") or f"tg:{user.get('telegram_id')}" or f"user{user['id']}"
    return {"secret": secret, "otpauthUrl": security.totp_uri(secret, label)}


class Confirm2FABody(BaseModel):
    code: str


@router.post("/2fa/confirm")
def confirm_2fa(body: Confirm2FABody, user: dict = Depends(get_current_user)):
    fresh = repo.get_user_by_id(user["id"])
    if not fresh.get("totp_secret"):
        raise HTTPException(status_code=400, detail="Сначала вызовите /2fa/setup")
    if not security.verify_totp(fresh["totp_secret"], body.code):
        raise HTTPException(status_code=401, detail="Неверный код")
    repo.update_user(user["id"], totp_enabled=1)
    return {"ok": True}


@router.post("/2fa/disable")
def disable_2fa(body: Confirm2FABody, user: dict = Depends(get_current_user)):
    fresh = repo.get_user_by_id(user["id"])
    if fresh.get("totp_enabled") and not security.verify_totp(fresh.get("totp_secret", ""), body.code):
        raise HTTPException(status_code=401, detail="Неверный код")
    repo.update_user(user["id"], totp_enabled=0, totp_secret=None)
    return {"ok": True}


# ---------- Google OAuth ----------
# Открывается через Telegram.WebApp.openLink (внешний браузер) — Telegram
# внутри своего WebView не всегда пропускает сторонние OAuth-редиректы.
# После успешного логина показываем страницу "вернитесь в Telegram" со
# ссылкой t.me/<bot>?start=auth_<code>; мини-апп подхватывает код через уже
# существующий механизм start_param (см. START_PARAM_ROUTES в main.js) и
# обменивает его на токен через /api/auth/exchange.

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v3/userinfo"

YANDEX_AUTH_URL = "https://oauth.yandex.ru/authorize"
YANDEX_TOKEN_URL = "https://oauth.yandex.ru/token"
YANDEX_INFO_URL = "https://login.yandex.ru/info"


def _finish_oauth_page(deep_link: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Готово — вернитесь в Telegram</title>
<style>
body{{background:#0a0b0d;color:#eceef1;font-family:Inter,sans-serif;display:flex;
min-height:100vh;align-items:center;justify-content:center;text-align:center;margin:0;padding:24px}}
.card{{max-width:360px}}
h1{{font-size:20px;margin-bottom:12px}}
p{{color:#8b9099;font-size:14px;line-height:1.5;margin-bottom:22px}}
a{{display:inline-block;background:#00d9a0;color:#031f16;text-decoration:none;font-weight:600;
padding:13px 22px;border-radius:9px;font-size:14px}}
</style></head>
<body><div class="card">
<h1>Вход выполнен ✓</h1>
<p>Нажмите кнопку, чтобы вернуться в приложение CodeNexa в Telegram.</p>
<a href="{deep_link}">Вернуться в Telegram</a>
</div></body></html>"""


@router.get("/google/start")
def google_start():
    if not settings.google_configured:
        raise HTTPException(status_code=503, detail="Google OAuth не настроен на сервере (нет GOOGLE_CLIENT_ID/SECRET)")
    state = secrets.token_urlsafe(24)
    repo.create_oauth_state("google", state)
    params = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": settings.GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "access_type": "online",
        "prompt": "select_account",
    }
    return RedirectResponse(f"{GOOGLE_AUTH_URL}?{urlencode(params)}")


@router.get("/google/callback")
async def google_callback(code: str, state: str, request: Request):
    async with httpx.AsyncClient(timeout=15) as client:
        token_res = await client.post(GOOGLE_TOKEN_URL, data={
            "code": code,
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "redirect_uri": settings.GOOGLE_REDIRECT_URI,
            "grant_type": "authorization_code",
        })
        if token_res.status_code != 200:
            raise HTTPException(status_code=400, detail="Не удалось обменять код Google на токен")
        access_token = token_res.json().get("access_token")

        info_res = await client.get(GOOGLE_USERINFO_URL, headers={"Authorization": f"Bearer {access_token}"})
        info = info_res.json()

    google_id = info.get("sub")
    user = repo.get_user_by_provider_id("google_id", google_id)
    if not user:
        email = info.get("email")
        user = repo.get_user_by_email(email) if email else None
        if user:
            user = repo.update_user(user["id"], google_id=google_id)
        else:
            user = repo.create_user(
                google_id=google_id,
                email=email,
                first_name=info.get("given_name"),
                last_name=info.get("family_name"),
                avatar_url=info.get("picture"),
            )
    repo.touch_login(user["id"])
    token = _issue_token_response(user["id"], request)

    one_time_code = secrets.token_urlsafe(16)
    repo.attach_oauth_code(state, user["id"], one_time_code)
    _pending_tokens[one_time_code] = token

    deep_link = f"https://t.me/{settings.TELEGRAM_BOT_USERNAME}?start=auth_{one_time_code}"
    from fastapi.responses import HTMLResponse
    return HTMLResponse(_finish_oauth_page(deep_link))


@router.get("/yandex/start")
def yandex_start():
    if not settings.yandex_configured:
        raise HTTPException(status_code=503, detail="Yandex OAuth не настроен на сервере (нет YANDEX_CLIENT_ID/SECRET)")
    state = secrets.token_urlsafe(24)
    repo.create_oauth_state("yandex", state)
    params = {
        "response_type": "code",
        "client_id": settings.YANDEX_CLIENT_ID,
        "redirect_uri": settings.YANDEX_REDIRECT_URI,
        "state": state,
    }
    return RedirectResponse(f"{YANDEX_AUTH_URL}?{urlencode(params)}")


@router.get("/yandex/callback")
async def yandex_callback(code: str, state: str, request: Request):
    async with httpx.AsyncClient(timeout=15) as client:
        token_res = await client.post(YANDEX_TOKEN_URL, data={
            "grant_type": "authorization_code",
            "code": code,
            "client_id": settings.YANDEX_CLIENT_ID,
            "client_secret": settings.YANDEX_CLIENT_SECRET,
        })
        if token_res.status_code != 200:
            raise HTTPException(status_code=400, detail="Не удалось обменять код Яндекса на токен")
        access_token = token_res.json().get("access_token")

        info_res = await client.get(YANDEX_INFO_URL, params={"format": "json"}, headers={"Authorization": f"OAuth {access_token}"})
        info = info_res.json()

    yandex_id = info.get("id")
    user = repo.get_user_by_provider_id("yandex_id", yandex_id)
    if not user:
        email = info.get("default_email")
        user = repo.get_user_by_email(email) if email else None
        if user:
            user = repo.update_user(user["id"], yandex_id=yandex_id)
        else:
            user = repo.create_user(
                yandex_id=yandex_id,
                email=email,
                first_name=info.get("first_name"),
                last_name=info.get("last_name"),
            )
    repo.touch_login(user["id"])
    token = _issue_token_response(user["id"], request)

    one_time_code = secrets.token_urlsafe(16)
    repo.attach_oauth_code(state, user["id"], one_time_code)
    _pending_tokens[one_time_code] = token

    deep_link = f"https://t.me/{settings.TELEGRAM_BOT_USERNAME}?start=auth_{one_time_code}"
    from fastapi.responses import HTMLResponse
    return HTMLResponse(_finish_oauth_page(deep_link))


# Хранилище одноразовых кодов -> jwt, только в памяти процесса (живут секунды/минуты,
# пока пользователь не вернётся в мини-апп). Не переживает рестарт — это осознанный
# компромисс для однопроцессного деплоя; для нескольких воркеров вынести в БД/Redis.
_pending_tokens: dict[str, str] = {}


class ExchangeBody(BaseModel):
    code: str


@router.post("/exchange")
def exchange_code(body: ExchangeBody):
    code = body.code[5:] if body.code.startswith("auth_") else body.code
    token = _pending_tokens.pop(code, None)
    if not token:
        raise HTTPException(status_code=400, detail="Код недействителен или уже использован")
    decoded = security.decode_session_token(token)
    if not decoded:
        raise HTTPException(status_code=400, detail="Код недействителен")
    user = repo.get_user_by_id(int(decoded["sub"]))
    return {"token": token, "user": _public_user(user)}
