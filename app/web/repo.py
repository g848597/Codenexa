"""Тонкий слой доступа к данным (Postgres/Supabase через db.py) — без ORM,
чтобы не тащить лишнюю зависимость ради небольшого количества таблиц."""
from app.web.db import get_conn, tx


def row_to_dict(row):
    return dict(row) if row else None


def get_user_by_id(user_id: int):
    conn = get_conn()
    return row_to_dict(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())


def get_user_by_telegram_id(tg_id: int):
    conn = get_conn()
    return row_to_dict(conn.execute("SELECT * FROM users WHERE telegram_id = ?", (tg_id,)).fetchone())


def get_user_by_email(email: str):
    conn = get_conn()
    return row_to_dict(
        conn.execute("SELECT * FROM users WHERE email = ?", (email.lower(),)).fetchone()
    )


def get_user_by_provider_id(field: str, value: str):
    assert field in ("google_id", "yandex_id")
    conn = get_conn()
    return row_to_dict(
        conn.execute(f"SELECT * FROM users WHERE {field} = ?", (value,)).fetchone()
    )


def create_user(**fields):
    with tx() as conn:
        cols = ", ".join(fields.keys())
        placeholders = ", ".join(["?"] * len(fields))
        cur = conn.execute(
            f"INSERT INTO users ({cols}) VALUES ({placeholders})", tuple(fields.values())
        )
        return get_user_by_id(cur.lastrowid)


def update_user(user_id: int, **fields):
    if not fields:
        return get_user_by_id(user_id)
    with tx() as conn:
        set_clause = ", ".join(f"{k} = ?" for k in fields.keys())
        conn.execute(
            f"UPDATE users SET {set_clause} WHERE id = ?", (*fields.values(), user_id)
        )
    return get_user_by_id(user_id)


def touch_login(user_id: int):
    with tx() as conn:
        conn.execute(
            "UPDATE users SET last_login_at = NOW() WHERE id = ?", (user_id,)
        )


# --- sessions ---

def create_session(user_id: int, token_id: str, user_agent: str, ip: str):
    with tx() as conn:
        conn.execute(
            "INSERT INTO sessions (user_id, token_id, user_agent, ip) VALUES (?, ?, ?, ?)",
            (user_id, token_id, user_agent, ip),
        )


def is_session_valid(token_id: str) -> bool:
    conn = get_conn()
    row = conn.execute(
        "SELECT revoked FROM sessions WHERE token_id = ?", (token_id,)
    ).fetchone()
    return bool(row) and not row["revoked"]


def list_sessions(user_id: int):
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, token_id, user_agent, ip, created_at, revoked FROM sessions "
        "WHERE user_id = ? ORDER BY created_at DESC",
        (user_id,),
    ).fetchall()
    return [row_to_dict(r) for r in rows]


def revoke_session(user_id: int, session_row_id: int):
    with tx() as conn:
        conn.execute(
            "UPDATE sessions SET revoked = TRUE WHERE id = ? AND user_id = ?",
            (session_row_id, user_id),
        )


def revoke_all_sessions(user_id: int, except_token_id: str | None = None):
    with tx() as conn:
        if except_token_id:
            conn.execute(
                "UPDATE sessions SET revoked = TRUE WHERE user_id = ? AND token_id != ?",
                (user_id, except_token_id),
            )
        else:
            conn.execute("UPDATE sessions SET revoked = TRUE WHERE user_id = ?", (user_id,))


# --- payments ---

def create_payment(user_id: int, provider: str, external_id: str, plan: str, amount: str, currency: str):
    with tx() as conn:
        cur = conn.execute(
            "INSERT INTO payments (user_id, provider, external_id, plan, amount, currency) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, provider, external_id, plan, amount, currency),
        )
        return cur.lastrowid


def mark_payment_paid(provider: str, external_id: str):
    with tx() as conn:
        conn.execute(
            "UPDATE payments SET status = 'paid', paid_at = NOW() "
            "WHERE provider = ? AND external_id = ?",
            (provider, external_id),
        )


def mark_latest_pending_paid(provider: str, user_id: int, plan: str, external_id: str):
    """Для Stars: при создании инвойса ещё нет charge_id, он появляется только
    в successful_payment. Поэтому ищем последний pending-платёж этого
    пользователя/тарифа и закрываем его, записывая charge_id как external_id."""
    with tx() as conn:
        row = conn.execute(
            "SELECT id FROM payments WHERE provider = ? AND user_id = ? AND plan = ? "
            "AND status = 'pending' ORDER BY created_at DESC LIMIT 1",
            (provider, user_id, plan),
        ).fetchone()
        if not row:
            return False
        conn.execute(
            "UPDATE payments SET status = 'paid', paid_at = NOW(), external_id = ? "
            "WHERE id = ?",
            (external_id, row["id"]),
        )
        return True


def list_payments(user_id: int):
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM payments WHERE user_id = ? ORDER BY created_at DESC", (user_id,)
    ).fetchall()
    return [row_to_dict(r) for r in rows]


# --- oauth state (для Google/Yandex через диплинк в бота, см. README_BACKEND.md) ---

def create_oauth_state(provider: str, state: str):
    with tx() as conn:
        conn.execute(
            "INSERT INTO oauth_links (provider, state) VALUES (?, ?)", (provider, state)
        )


def attach_oauth_code(state: str, user_id: int, code: str):
    with tx() as conn:
        conn.execute(
            "UPDATE oauth_links SET user_id = ?, code = ? WHERE state = ?",
            (user_id, code, state),
        )


# --- investors ("Инвесторы") ---

INVESTOR_FIELDS = (
    "name", "position", "country", "company", "description",
    "investment_amount", "investment_amount_value", "currency",
    "status", "photo_url", "website_url", "sort_order",
)


def list_investors_public():
    """Только опубликованные, в порядке отображения — для публичной страницы."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM investors WHERE status = 'published' ORDER BY sort_order ASC, id ASC"
    ).fetchall()
    return [row_to_dict(r) for r in rows]


def list_investors_all():
    """Все карточки независимо от статуса — для админ-панели."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM investors ORDER BY sort_order ASC, id ASC"
    ).fetchall()
    return [row_to_dict(r) for r in rows]


def get_investor(investor_id: int):
    conn = get_conn()
    return row_to_dict(
        conn.execute("SELECT * FROM investors WHERE id = ?", (investor_id,)).fetchone()
    )


def create_investor(**fields):
    clean = {k: v for k, v in fields.items() if k in INVESTOR_FIELDS}
    with tx() as conn:
        if "sort_order" not in clean:
            row = conn.execute("SELECT COALESCE(MAX(sort_order), -1) + 1 AS n FROM investors").fetchone()
            clean["sort_order"] = row["n"]
        cols = ", ".join(clean.keys())
        placeholders = ", ".join(["?"] * len(clean))
        cur = conn.execute(
            f"INSERT INTO investors ({cols}) VALUES ({placeholders})", tuple(clean.values())
        )
        return get_investor(cur.lastrowid)


def update_investor(investor_id: int, **fields):
    clean = {k: v for k, v in fields.items() if k in INVESTOR_FIELDS}
    if not clean:
        return get_investor(investor_id)
    clean["updated_at"] = "__now__"
    set_parts = []
    values = []
    for k, v in clean.items():
        if k == "updated_at":
            set_parts.append("updated_at = NOW()")
        else:
            set_parts.append(f"{k} = ?")
            values.append(v)
    values.append(investor_id)
    with tx() as conn:
        conn.execute(f"UPDATE investors SET {', '.join(set_parts)} WHERE id = ?", tuple(values))
    return get_investor(investor_id)


def delete_investor(investor_id: int):
    with tx() as conn:
        conn.execute("DELETE FROM investors WHERE id = ?", (investor_id,))


def reorder_investors(order: list[tuple[int, int]]):
    """order: список (investor_id, sort_order)."""
    with tx() as conn:
        conn.executemany(
            "UPDATE investors SET sort_order = ?, updated_at = NOW() WHERE id = ?",
            [(sort_order, investor_id) for investor_id, sort_order in order],
        )


def consume_oauth_code(code: str):
    conn = get_conn()
    row = conn.execute(
        "SELECT * FROM oauth_links WHERE code = ? AND consumed = FALSE", (code,)
    ).fetchone()
    if not row:
        return None
    with tx() as conn2:
        conn2.execute("UPDATE oauth_links SET consumed = TRUE WHERE code = ?", (code,))
    return row_to_dict(row)
