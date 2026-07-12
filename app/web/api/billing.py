"""Тарифы и приём оплаты. Два способа: криптовалюта через CryptoBot и
Telegram Stars. Список тарифов — заглушка с реалистичными полями; поправьте
цены/названия под реальные продукты в PLANS ниже (единственное место)."""
from fastapi import APIRouter, Depends, HTTPException, Request

from app.web import repo
from app.web.deps import get_current_user
from app.web.integrations import cryptobot, stars

router = APIRouter(prefix="/api/billing", tags=["billing"])

# Цена задаётся в звёздах (Stars) и в долларовом эквиваленте, который
# конвертируется в выбранный крипто-актив 1:1 к USD-стейблу (упрощение —
# для не-стейблов (TON/BTC) стоит подключить getExchangeRates CryptoBot).
PLANS = {
    "pro_monthly": {"title": "Pro — месяц", "usd": "9.00", "stars": 500},
    "pro_yearly": {"title": "Pro — год", "usd": "79.00", "stars": 4500},
}

CRYPTO_ASSETS = ["USDT", "TON", "BTC"]


@router.get("/plans")
def get_plans():
    return {"plans": [{"code": k, **v} for k, v in PLANS.items()], "cryptoAssets": CRYPTO_ASSETS}


@router.get("/status")
def billing_status(user: dict = Depends(get_current_user)):
    payments = repo.list_payments(user["id"])
    active_paid = [p for p in payments if p["status"] == "paid"]
    return {"payments": payments, "hasPaid": bool(active_paid)}


@router.post("/checkout")
async def checkout(body: dict, user: dict = Depends(get_current_user)):
    plan_code = body.get("plan")
    method = body.get("method")  # 'cryptobot' | 'stars'
    network = body.get("network")  # для cryptobot: 'USDT' | 'TON' | 'BTC'

    plan = PLANS.get(plan_code)
    if not plan:
        raise HTTPException(status_code=400, detail="Неизвестный тариф")

    if method == "stars":
        link = await stars.create_invoice_link(
            title=plan["title"],
            description=f"Подписка CodeNexa: {plan['title']}",
            payload=f"plan:{plan_code}:user:{user['id']}",
            stars_amount=plan["stars"],
        )
        repo.create_payment(user["id"], "stars", external_id=None, plan=plan_code, amount=str(plan["stars"]), currency="XTR")
        return {"method": "stars", "invoiceLink": link}

    if method == "cryptobot":
        asset = network if network in CRYPTO_ASSETS else "USDT"
        invoice = await cryptobot.create_invoice(
            amount=plan["usd"] if asset == "USDT" else plan["usd"],  # см. TODO про конвертацию курса ниже
            asset=asset,
            description=f"CodeNexa: {plan['title']}",
            payload=f"plan:{plan_code}:user:{user['id']}",
        )
        repo.create_payment(
            user["id"], "cryptobot", external_id=str(invoice["invoice_id"]),
            plan=plan_code, amount=invoice.get("amount"), currency=asset,
        )
        return {"method": "cryptobot", "invoiceId": invoice["invoice_id"], "payUrl": invoice.get("pay_url") or invoice.get("bot_invoice_url")}

    raise HTTPException(status_code=400, detail="method должен быть 'cryptobot' или 'stars'")


@router.post("/cryptobot/webhook")
async def cryptobot_webhook(request: Request):
    """CryptoBot шлёт сюда событие invoice_paid. Настраивается в @CryptoBot ->
    Crypto Pay -> Webhooks -> URL = {PUBLIC_BASE_URL}/api/billing/cryptobot/webhook.
    Проверка подписи опущена для краткости MVP — при выходе в прод сверяйте
    заголовок crypto-pay-api-signature (HMAC-SHA256 тела запроса на секрете
    приложения), см. https://help.crypt.bot/crypto-pay-api#Webhooks."""
    payload = await request.json()
    if payload.get("update_type") == "invoice_paid":
        invoice = payload.get("payload", {})
        repo.mark_payment_paid("cryptobot", str(invoice.get("invoice_id")))
    return {"ok": True}
