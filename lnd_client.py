import os
import json
import urllib.request
import urllib.error
import asyncio
from dotenv import load_dotenv

load_dotenv()

LND_API_BASE = os.getenv("LND_API_BASE", "http://localhost:8000")
BTC_BIF_RATE = float(os.getenv("BTC_BIF_RATE", "11500000.0"))

def bif_to_sats(bif_amount: float) -> int:
    """Convert Burundi Francs (BIF) to Satoshi (sats)"""
    return int(bif_amount * 100000000 / BTC_BIF_RATE)

def sats_to_bif(sats_amount: float) -> int:
    """Convert Satoshi (sats) to Burundi Francs (BIF)"""
    return int(sats_amount * BTC_BIF_RATE / 100000000)

def _http_request(url: str, method: str = "GET", data: dict = None) -> dict:
    """Perform synchronous HTTP request in a thread pool"""
    req = urllib.request.Request(url, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
        json_data = json.dumps(data).encode("utf-8")
        req.data = json_data
    
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            res_data = response.read().decode("utf-8")
            return json.loads(res_data)
    except urllib.error.HTTPError as e:
        error_body = e.read().decode("utf-8")
        try:
            err_json = json.loads(error_body)
            detail = err_json.get("detail", str(e))
        except Exception:
            detail = error_body or str(e)
        raise Exception(detail)
    except Exception as e:
        raise Exception(f"Connection failed: {str(e)}")

async def get_balance() -> dict:
    """Fetch wallet and channel balances asynchronously"""
    url = f"{LND_API_BASE}/balance"
    return await asyncio.to_thread(_http_request, url, "GET")

async def send_payment(payment_request: str) -> dict:
    """Send Bitcoin payment using Bolt11 invoice asynchronously"""
    url = f"{LND_API_BASE}/payments"
    data = {"payment_request": payment_request}
    return await asyncio.to_thread(_http_request, url, "POST", data)

async def create_invoice(amount: int, memo: str = "", expiry: int = 3600) -> dict:
    """Create a Bolt11 invoice asynchronously"""
    url = f"{LND_API_BASE}/invoices"
    data = {"amount": amount, "memo": memo, "expiry": expiry}
    return await asyncio.to_thread(_http_request, url, "POST", data)

async def get_transactions() -> list:
    """Fetch all payments history sliced cleanly"""
    url = f"{LND_API_BASE}/payments?limit=100"
    res = await asyncio.to_thread(_http_request, url, "GET")
    return res.get("payments", [])

async def lookup_invoice(r_hash: str) -> dict:
    """Look up invoice details by hash asynchronously"""
    url = f"{LND_API_BASE}/invoices/{r_hash}"
    return await asyncio.to_thread(_http_request, url, "GET")
