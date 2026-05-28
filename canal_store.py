import asyncio
import random

# In-memory database of exchange canals
# Each canal: {
#   "id": str,
#   "phone": str,
#   "bif_amount": int,
#   "sats_amount": int,
#   "status": str ("OPEN", "MATCHED", "COMPLETED"),
#   "matched_with": str (phone of peer),
# }
_canals = {
    "101": {
        "id": "101",
        "phone": "+25779123456",
        "bif_amount": 5000,
        "sats_amount": 43478,
        "status": "OPEN",
        "matched_with": None,
    },
    "102": {
        "id": "102",
        "phone": "+25771789012",
        "bif_amount": 10000,
        "sats_amount": 86956,
        "status": "OPEN",
        "matched_with": None,
    }
}

# A lock to prevent race conditions during state mutations
_lock = asyncio.Lock()

async def create_bif_canal(phone: str, bif_amount: int, sats_amount: int) -> str:
    """Creates a new P2P exchange canal (BIF -> BTC)"""
    async with _lock:
        canal_id = str(random.randint(100, 999))
        while canal_id in _canals:
            canal_id = str(random.randint(100, 999))
            
        _canals[canal_id] = {
            "id": canal_id,
            "phone": phone,
            "bif_amount": bif_amount,
            "sats_amount": sats_amount,
            "status": "OPEN",
            "matched_with": None
        }
        return canal_id

async def get_open_canals() -> list:
    """Returns a list of all open BIF exchange canals"""
    async with _lock:
        return [c for c in _canals.values() if c["status"] == "OPEN"]

async def match_btc_canal(canal_id: str, btc_phone: str) -> dict:
    """Transitions the canal state to MATCHED"""
    async with _lock:
        if canal_id not in _canals:
            raise ValueError(f"Canal {canal_id} not found")
        canal = _canals[canal_id]
        if canal["status"] != "OPEN":
            raise ValueError(f"Canal {canal_id} is not open for matching (status: {canal['status']})")
        canal["status"] = "MATCHED"
        canal["matched_with"] = btc_phone
        return canal

async def complete_canal(canal_id: str) -> dict:
    """Transitions the canal state to COMPLETED"""
    async with _lock:
        if canal_id not in _canals:
            raise ValueError(f"Canal {canal_id} not found")
        canal = _canals[canal_id]
        canal["status"] = "COMPLETED"
        return canal
