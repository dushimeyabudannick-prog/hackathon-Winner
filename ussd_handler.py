import asyncio
import logging
from lnd_client import bif_to_sats, sats_to_bif, get_balance, send_payment, create_invoice, get_transactions, lookup_invoice
import canal_store

# Configure logger
logger = logging.getLogger("samba_ussd")

def format_num(val) -> str:
    """Helper to format numeric values with commas (e.g. 10,000)"""
    try:
        if isinstance(val, (int, float)):
            return f"{val:,.0f}"
        return f"{int(val):,}"
    except Exception:
        return str(val)

def parse_ussd_path(text: str) -> list:
    """
    Parse Africa's Talking raw text field by simulating the navigation path.
    Handles '0' for back-steps and '00' to go home.
    """
    if not text:
        return []
    
    parts = text.split('*')
    path = []
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if part == "00":
            path = []  # Reset to Welcome screen
        elif part == "0":
            if path:
                path.pop()  # Go back one step
        else:
            path.append(part)
    return path

async def poll_swap_payment(r_hash: str, canal_id: str, btc_phone: str):
    """Poll invoice settlement in the background to complete the P2P swap"""
    logger.info(f"Started background poller for Canal {canal_id} (r_hash: {r_hash})")
    # Poll LND for invoice settlement every 3 seconds for up to 5 minutes
    for _ in range(100):
        await asyncio.sleep(3)
        try:
            inv = await lookup_invoice(r_hash)
            if inv.get("settled", False):
                # Once paid, transition states
                await canal_store.match_btc_canal(canal_id, btc_phone)
                await canal_store.complete_canal(canal_id)
                logger.info(f"P2P Swap completed: Canal {canal_id} paid by {btc_phone}")
                print(f"[P2P MATCH] Canal {canal_id} completed successfully!")
                break
        except Exception as e:
            logger.warning(f"Error in swap poller for Canal {canal_id}: {e}")

async def handle_ussd(sessionId: str, phoneNumber: str, text: str) -> str:
    """
    Asynchronous state-machine handling Africa's Talking USSD logic.
    All return messages start with CON or END and are strictly under 182 characters.
    """
    try:
        path = parse_ussd_path(text)
        
        # ---------------- Welcome Menu ----------------
        if not path:
            return (
                "CON SAMBA Bitcoin\n"
                "1. Umutungo (Bal)\n"
                "2. Ohereza (Send)\n"
                "3. Akira (Recv)\n"
                "4. Amateka (Hist)\n"
                "5. Guhindura (Exch)"
            )
            
        choice = path[0]
        
        # ---------------- 1. Balance Flow ----------------
        if choice == "1":
            try:
                bal = await get_balance()
                wallet_sats = bal.get("wallet_balance", {}).get("confirmed_balance", 0)
                chan_sats = bal.get("channel_balance", {}).get("balance", 0)
                
                wallet_bif = sats_to_bif(wallet_sats)
                chan_bif = sats_to_bif(chan_sats)
                
                return (
                    f"END SAMBA Umutungo:\n"
                    f"Wallet: {format_num(wallet_sats)} sats ({format_num(wallet_bif)} Fbu)\n"
                    f"Chan: {format_num(chan_sats)} sats ({format_num(chan_bif)} Fbu)"
                )
            except Exception as e:
                return f"END Kureba balance byaranse. Bizame mukanya: {str(e)[:50]}"
                
        # ---------------- 2. Send Flow ----------------
        elif choice == "2":
            if len(path) == 1:
                return "CON Injiza Bolt11 invoice kugira urungike:"
            
            invoice = path[1]
            try:
                # Direct payment call
                response = await send_payment(invoice)
                if response.get("payment_error"):
                    return f"END Yaranse: {response['payment_error'][:60]}"
                return "END Bikunze! Umutungo woherejwe neza."
            except Exception as e:
                return f"END Yaranse! Habaye ikibazo: {str(e)[:60]}"
                
        # ---------------- 3. Receive Flow ----------------
        elif choice == "3":
            if len(path) == 1:
                return "CON Injiza amafaranga muri BIF (Fbu):"
            
            bif_amount_str = path[1]
            try:
                bif_amount = int(bif_amount_str)
                if bif_amount <= 0:
                    raise ValueError()
            except ValueError:
                return "END Injiza amafaranga meza arenze 0."
                
            try:
                sats = bif_to_sats(bif_amount)
                invoice_data = await create_invoice(sats, f"SAMBA Receive {bif_amount} BIF")
                pay_req = invoice_data.get("payment_request", "")
                
                # Mock SMS representation
                print(f"[SMS OUT] To {phoneNumber}: Raw invoice for {format_num(sats)} sats: {pay_req}")
                
                # Truncate raw invoice to stay under 182-character constraint
                trunc_invoice = pay_req[:100]
                return (
                    f"END Akira {format_num(sats)} sats ({format_num(bif_amount)} Fbu):\n"
                    f"{trunc_invoice}..."
                )
            except Exception as e:
                return f"END Gukora invoice byaranse. Kora ugerageze kandi: {str(e)[:50]}"
                
        # ---------------- 4. History Flow ----------------
        elif choice == "4":
            try:
                payments = await get_transactions()
                if not payments:
                    return "END Amateka yanyu ntagihari ubu."
                
                # Format last 3 transactions concisely
                tx_lines = []
                for i, tx in enumerate(payments[:3]):
                    val = tx.get("value", 0)
                    status = tx.get("status", "UNKNOWN")
                    # SUCCEEDED -> SUCC, FAILED -> FAIL, PENDING -> PEND
                    stat_short = "SUCC" if status == "SUCCEEDED" else status[:4]
                    tx_lines.append(f"{i+1}. -{format_num(val)}s ({stat_short})")
                
                return "END Amateka:\n" + "\n".join(tx_lines)
            except Exception as e:
                return f"END Amateka ntiyabonetse. Bizame mukanya: {str(e)[:50]}"
                
        # ---------------- 5. Exchange Flow ----------------
        elif choice == "5":
            if len(path) == 1:
                return (
                    "CON Guhindura (Exchange):\n"
                    "1. BIF -> BTC (Register swap)\n"
                    "2. BTC -> BIF (Match swap)"
                )
                
            exch_choice = path[1]
            
            # --- 5.1 BIF -> BTC ---
            if exch_choice == "1":
                if len(path) == 2:
                    return "CON Injiza BIF (Fbu) urungike:"
                
                bif_str = path[2]
                try:
                    bif_amount = int(bif_str)
                    if bif_amount <= 0:
                        raise ValueError()
                except ValueError:
                    return "END Injiza BIF ikwiye."
                    
                sats = bif_to_sats(bif_amount)
                canal_id = await canal_store.create_bif_canal(phoneNumber, bif_amount, sats)
                
                return (
                    f"END Canal {canal_id} yashinzwe!\n"
                    f"Umutungo: {format_num(sats)} sats.\n"
                    f"Lindira uwa BTC match."
                )
                
            # --- 5.2 BTC -> BIF ---
            elif exch_choice == "2":
                canals = await canal_store.get_open_canals()
                if not canals:
                    return "END Nta swap ifunguye ihari ubu."
                    
                if len(path) == 2:
                    # List up to 2 open canals to avoid exceeding character limit
                    lines = []
                    for c in canals[:2]:
                        lines.append(f"ID {c['id']}: {format_num(c['bif_amount'])}F ({format_num(c['sats_amount'])}s)")
                    return "CON Hitamwo ID:\n" + "\n".join(lines) + "\nInjiza ID:"
                    
                target_canal_id = path[2].strip()
                target_canal = None
                for c in canals:
                    if c["id"] == target_canal_id:
                        target_canal = c
                        break
                        
                if not target_canal:
                    return f"END Canal ID {target_canal_id} ntiyabonetse."
                    
                try:
                    sats = target_canal["sats_amount"]
                    invoice_data = await create_invoice(sats, f"Match Canal {target_canal_id}")
                    pay_req = invoice_data.get("payment_request", "")
                    r_hash = invoice_data.get("r_hash", "")
                    
                    # Print mock SMS send representation
                    print(f"[SMS OUT] To {phoneNumber}: Raw matching invoice for {format_num(sats)} sats: {pay_req}")
                    
                    # Start background poller task for completion
                    asyncio.create_task(poll_swap_payment(r_hash, target_canal_id, phoneNumber))
                    
                    trunc_inv = pay_req[:100]
                    return (
                        f"END Injiza muri App:\n"
                        f"{trunc_inv}...\n"
                        f"Riha match {target_canal_id}"
                    )
                except Exception as e:
                    return f"END Gukora invoice yaranse: {str(e)[:50]}"
                    
            else:
                return "END Option ntiyabonetse. Kora ugerageze kandi."
                
        else:
            return "END Option ntiyabonetse. Kora ugerageze kandi."
            
    except Exception as e:
        logger.error(f"USSD processing error: {e}", exc_info=True)
        return f"END Habaye ikibazo kidasanzwe: {str(e)[:60]}"
