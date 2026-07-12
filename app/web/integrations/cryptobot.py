"""Клиент Crypto Pay API (@CryptoBot). Документация: https://help.crypt.bot/crypto-pay-api"""
import httpx

from app.web.config import settings

BASE_URL = "https://pay.crypt.bot/api" if settings.CRYPTOBOT_NETWORK == "mainnet" else "https://testnet-pay.crypt.bot/api"


def _headers():
    return {"Crypto-Pay-API-Token": settings.CRYPTOBOT_API_TOKEN}


async def create_invoice(amount: str, asset: str, description: str, payload: str) -> dict:
    """asset — например 'USDT', 'TON', 'BTC'. Полный список: GET /getExchangeRates
    или см. help.crypt.bot. Возвращает данные инвойса, включая pay_url."""
    if not settings.CRYPTOBOT_API_TOKEN:
        raise RuntimeError("CRYPTOBOT_API_TOKEN не задан в .env")
    async with httpx.AsyncClient(timeout=15) as client:
        res = await client.post(
            f"{BASE_URL}/createInvoice",
            headers=_headers(),
            json={
                "amount": amount,
                "asset": asset,
                "description": description[:1024],
                "payload": payload,
                "paid_btn_name": "callback",
                "paid_btn_url": settings.PUBLIC_BASE_URL,
            },
        )
        data = res.json()
    if not data.get("ok"):
        raise RuntimeError(f"CryptoBot createInvoice error: {data}")
    return data["result"]


async def get_invoice(invoice_id: int) -> dict | None:
    async with httpx.AsyncClient(timeout=15) as client:
        res = await client.get(
            f"{BASE_URL}/getInvoices", headers=_headers(), params={"invoice_ids": str(invoice_id)}
        )
        data = res.json()
    if not data.get("ok"):
        return None
    items = data["result"].get("items", [])
    return items[0] if items else None
