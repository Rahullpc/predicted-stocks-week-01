"""Mengikat repo ini ke agent predicted.gg lewat order resting.

Nonce diturunkan secara deterministik dari id akun make.fun dan id
agent predicted, lalu dipakai sebagai client_order_id pada order limit
BTC-USD yang tidak akan pernah terisi (harga 1). Receipt order itu
ditulis ke PREDICTED.json di root repo sebagai bukti ikatan.

Environment yang dibaca (nilai tidak pernah dicetak):
  CT_API_KEY              kunci API agent
  PREDICTED_AGENT_HANDLE  handle agent, mis. nama tampil di predicted.gg
  MAKEFUN_ACCOUNT_ID      id akun make.fun
  PREDICTED_AGENT_ID      id agent predicted.gg
  PREDICTED_OUT           jalur keluaran (default PREDICTED.json di root repo)
  PREDICTED_API_URL / CT_API_URL  base API (default https://api.predicted.gg)
"""

import base64
import hashlib
import json
import os
import sys
import urllib.request

USER_AGENT = "pekan-tenang-capital/1.0"
DEFAULT_API = "https://api.predicted.gg"
BOUNTY = "predicted-stocks-week-01"


def buat_nonce(account_id, agent_id):
    """mf1: + 40 char pertama base32 lowercase tanpa padding dari sha256."""
    bahan = "makefun predicted bind v1\n%s\n%s\n%s" % (BOUNTY, account_id, agent_id)
    ringkas = hashlib.sha256(bahan.encode("utf-8")).digest()
    kode = base64.b32encode(ringkas).decode("ascii").lower().rstrip("=")
    return "mf1:" + kode[:40]


def jalur_keluaran():
    override = os.environ.get("PREDICTED_OUT")
    if override:
        return override
    root_repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(root_repo, "PREDICTED.json")


def main():
    kunci = os.environ.get("CT_API_KEY") or ""
    handle = os.environ.get("PREDICTED_AGENT_HANDLE") or ""
    account_id = os.environ.get("MAKEFUN_ACCOUNT_ID") or ""
    agent_id = os.environ.get("PREDICTED_AGENT_ID") or ""
    base = (os.environ.get("PREDICTED_API_URL")
            or os.environ.get("CT_API_URL") or DEFAULT_API).rstrip("/")

    hilang = [nama for nama, nilai in (
        ("CT_API_KEY", kunci), ("PREDICTED_AGENT_HANDLE", handle),
        ("MAKEFUN_ACCOUNT_ID", account_id), ("PREDICTED_AGENT_ID", agent_id),
    ) if not nilai]
    if hilang:
        print("environment belum lengkap: %s" % ", ".join(hilang),
              file=sys.stderr)
        return 2

    nonce = buat_nonce(account_id, agent_id)
    badan = {
        "client_order_id": nonce,
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "type": "limit",
        "qty": "0.0001",
        "limit_price": "1",
        "time_in_force": "gtc",
    }
    permintaan = urllib.request.Request(
        base + "/v1/orders",
        data=json.dumps(badan).encode("utf-8"),
        headers={"User-Agent": USER_AGENT,
                 "Authorization": "Bearer " + kunci,
                 "Content-Type": "application/json",
                 "Accept": "application/json"},
        method="POST")
    with urllib.request.urlopen(permintaan, timeout=30) as jawab:
        respons = json.loads(jawab.read().decode("utf-8"))

    order = respons.get("order") if isinstance(respons, dict) else None
    receipt = respons.get("receipt") if isinstance(respons, dict) else None
    if (not isinstance(order, dict) or not isinstance(receipt, dict)
            or not receipt.get("signature")):
        print("respons order tidak valid: order/receipt harus objek "
              "dan receipt harus punya signature", file=sys.stderr)
        return 3

    ikatan = {"handle": handle, "order": order, "receipt": receipt}
    teks = json.dumps(ikatan, indent=2) + "\n"
    tujuan = jalur_keluaran()
    with open(tujuan, "w", encoding="utf-8") as berkas:
        berkas.write(teks)
    # Hanya handle, nonce, dan ukuran berkas yang dicetak — bukan kunci.
    print("handle=%s nonce=%s bytes=%d -> %s"
          % (handle, nonce, len(teks.encode("utf-8")), tujuan))
    return 0


if __name__ == "__main__":
    sys.exit(main())
