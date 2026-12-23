"""Pekan Tenang Capital — bot paper US equities untuk predicted-stocks-week-01.

Strategi dalam satu kalimat: beli keranjang ETF yang terdiversifikasi
sebesar 72% ekuitas dalam dua tranche pada hari pertama, tahan semalam
antar sesi untuk menangkap drift pekan Santa, dan biarkan rel risiko
yang ketat (gamma=10 menghukum varians dan drawdown) memangkas atau
menutup posisi bila pekan berjalan tidak tenang. Sisa 28% kas adalah
ballast: ia menekan volatilitas portofolio tanpa biaya churn.

Paper-only. Hanya stdlib. Konfigurasi lewat environment:
  PREDICTED_API_URL / CT_API_URL  base API (default https://api.predicted.gg)
  CT_API_KEY                      kunci API agent (wajib)
  RACE_COMMIT8                    8 hex pertama commit repo (wajib)
  BOT_STATE                       jalur berkas state JSON
"""

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

USER_AGENT = "pekan-tenang-capital/1.0"
DEFAULT_API = "https://api.predicted.gg"
YAHOO_SPY = ("https://query2.finance.yahoo.com/v8/finance/chart/SPY"
             "?interval=1m&range=1d")

# Target bobot terhadap ekuitas; jumlahnya 0.72, sisanya kas.
TARGET = {
    "SPY": 0.22,   # pasar luas AS
    "QQQ": 0.16,   # teknologi/growth
    "IWM": 0.08,   # small cap
    "XLF": 0.07,   # keuangan
    "XLE": 0.06,   # energi
    "XLV": 0.07,   # kesehatan (defensif)
    "XLP": 0.06,   # consumer staples (defensif)
}

# Sesi NYSE pekan lomba: tanggal -> jam tutup ET. 24 Des tutup awal.
SESI = {
    "2026-12-23": (16, 0),
    "2026-12-24": (13, 0),
    "2026-12-28": (16, 0),
    "2026-12-29": (16, 0),
    "2026-12-30": (16, 0),
}
BUKA = (9, 30)
AKHIR = datetime(2026, 12, 30, 16, 0)  # sesudah ini bot selesai (ET)

# Rel risiko (fraksi terhadap ekuitas awal / puncak).
BATAS_RUGI_FLATTEN = -0.010    # pnl <= -1,0% -> tutup semua
BATAS_DRAWDOWN_TRIM = 0.012    # turun >= 1,2% dari puncak -> jual separuh
BATAS_PROFIT_TRIM = 0.012      # pnl >= +1,2% -> kunci separuh
BATAS_KUNCI_AKHIR = 0.008      # 30 Des 15:30 ET, pnl >= +0,8% -> jual separuh


def log(pesan):
    cap = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print("%s %s" % (cap, pesan), flush=True)


def sekarang_et():
    """Waktu ET sekarang; seluruh pekan lomba EST = UTC-5 (tanpa DST)."""
    return (datetime.now(timezone.utc) - timedelta(hours=5)).replace(tzinfo=None)


def dalam_sesi(saat_et):
    tutup = SESI.get(saat_et.strftime("%Y-%m-%d"))
    if tutup is None:
        return False
    menit = saat_et.hour * 60 + saat_et.minute
    return BUKA[0] * 60 + BUKA[1] <= menit < tutup[0] * 60 + tutup[1]


def sesi_berikutnya(saat_et):
    """Datetime ET pembukaan sesi berikutnya sesudah saat_et, atau None."""
    for tanggal in sorted(SESI):
        buka = datetime.strptime(tanggal, "%Y-%m-%d").replace(
            hour=BUKA[0], minute=BUKA[1])
        if buka > saat_et:
            return buka
    return None


def sudah_lewat(saat_et, tanggal, jam, menit):
    batas = datetime.strptime(tanggal, "%Y-%m-%d").replace(hour=jam, minute=menit)
    return saat_et >= batas


class Api:
    def __init__(self, base, kunci):
        self.base = base.rstrip("/")
        self.kunci = kunci

    def panggil(self, metode, jalur, badan=None):
        data = None
        kepala = {"User-Agent": USER_AGENT,
                  "Authorization": "Bearer " + self.kunci,
                  "Accept": "application/json"}
        if badan is not None:
            data = json.dumps(badan).encode("utf-8")
            kepala["Content-Type"] = "application/json"
        permintaan = urllib.request.Request(
            self.base + jalur, data=data, headers=kepala, method=metode)
        with urllib.request.urlopen(permintaan, timeout=30) as jawab:
            mentah = jawab.read().decode("utf-8")
            return json.loads(mentah) if mentah.strip() else {}

    def akun(self):
        hasil = self.panggil("GET", "/v1/account")
        if isinstance(hasil, dict) and "equity" not in hasil:
            hasil = hasil.get("account") or hasil
        return float(hasil["equity"]), float(hasil.get("cash") or 0.0)

    def posisi(self):
        hasil = self.panggil("GET", "/v1/positions")
        if isinstance(hasil, dict):
            hasil = hasil.get("items") or hasil.get("positions") or []
        bersih = []
        for item in hasil:
            qty = float(item.get("qty") or 0.0)
            if qty <= 0:
                continue
            bersih.append({
                "symbol": item["symbol"],
                "qty": qty,
                "mark": float(item.get("mark_price") or 0.0),
            })
        return bersih

    def order(self, badan):
        return self.panggil("POST", "/v1/orders", badan)


def perubahan_spy_hari_ini():
    """Fraksi perubahan SPY hari ini dari Yahoo; feed gagal = 0,0.

    Mengembalikan 0 saat gagal berarti gerbang defensif tidak terpicu
    oleh data basi — keputusan tranche lalu bertumpu pada pnl sendiri.
    """
    try:
        permintaan = urllib.request.Request(
            YAHOO_SPY, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(permintaan, timeout=15) as jawab:
            data = json.loads(jawab.read().decode("utf-8"))
        meta = data["chart"]["result"][0]["meta"]
        harga = float(meta["regularMarketPrice"])
        kemarin = float(meta.get("chartPreviousClose")
                        or meta.get("previousClose"))
        if kemarin <= 0:
            return 0.0
        return harga / kemarin - 1.0
    except Exception as galat:  # feed eksternal tidak boleh menjatuhkan bot
        log("feed SPY gagal (%s); dianggap 0" % galat)
        return 0.0


class Bot:
    def __init__(self, api, commit8, jalur_state):
        self.api = api
        self.commit8 = commit8
        self.jalur_state = jalur_state
        self.state = self.muat_state()

    # -- state ---------------------------------------------------------
    def state_awal(self):
        return {
            "tranche1": False,
            "tranche2": False,
            "tranche2_stage": 0,     # 0 coba 23, 1 coba 24, 2 coba 28, 3 usai
            "defensive": False,
            "seq": 0,
            "start_equity": None,
            "peak_equity": None,
            "drawdown_trimmed": False,
            "profit_trimmed": False,
            "final_lock_done": False,
            "flat": False,
        }

    def muat_state(self):
        try:
            with open(self.jalur_state, "r", encoding="utf-8") as berkas:
                tersimpan = json.load(berkas)
            state = self.state_awal()
            state.update(tersimpan)
            log("state dimuat dari %s (seq=%s tranche1=%s tranche2=%s flat=%s)"
                % (self.jalur_state, state["seq"], state["tranche1"],
                   state["tranche2"], state["flat"]))
            return state
        except (OSError, ValueError):
            return self.state_awal()

    def simpan_state(self):
        sementara = self.jalur_state + ".tmp"
        with open(sementara, "w", encoding="utf-8") as berkas:
            json.dump(self.state, berkas, indent=2, sort_keys=True)
        os.replace(sementara, self.jalur_state)

    # -- order ---------------------------------------------------------
    def id_order_berikutnya(self):
        """Seq dinaikkan dan disimpan SEBELUM order dikirim.

        Restart di tengah pengiriman tidak akan memakai ulang nomor yang
        sama, jadi client_order_id tetap unik dan monotonik.
        """
        self.state["seq"] += 1
        self.simpan_state()
        return "mf1.%s.%d" % (self.commit8, self.state["seq"])

    def beli(self, simbol, notional):
        if notional < 1.0:
            log("lewati beli %s: notional %.2f terlalu kecil" % (simbol, notional))
            return False
        badan = {
            "client_order_id": self.id_order_berikutnya(),
            "symbol": simbol,
            "asset_class": "stock",
            "side": "buy",
            "type": "market",
            "notional": "%.2f" % notional,
            "time_in_force": "day",
        }
        return self.kirim(badan)

    def jual(self, simbol, qty):
        teks_qty = "%.6f" % qty
        if float(teks_qty) <= 0:
            return False
        badan = {
            "client_order_id": self.id_order_berikutnya(),
            "symbol": simbol,
            "asset_class": "stock",
            "side": "sell",
            "type": "market",
            "qty": teks_qty,
            "time_in_force": "day",
        }
        return self.kirim(badan)

    def kirim(self, badan):
        try:
            hasil = self.api.order(badan)
            log("order %s %s %s -> %s" % (
                badan["client_order_id"], badan["side"], badan["symbol"],
                json.dumps(hasil)[:200]))
            return True
        except Exception as galat:
            # Order gagal dicatat lalu jalan terus; crash-loop jauh lebih
            # mahal daripada satu fill yang hilang.
            log("order %s %s %s GAGAL: %s" % (
                badan["client_order_id"], badan["side"], badan["symbol"], galat))
            return False

    # -- aksi portofolio -----------------------------------------------
    def beli_keranjang(self, ekuitas, kas, fraksi_target, posisi, label):
        """Beli menuju fraksi_target dari bobot target tiap nama.

        Nilai posisi yang sudah ada dikurangkan, jadi fungsi yang sama
        melayani tranche1 (fraksi 0,60/0,35) dan tranche2 (fraksi 1,0)
        termasuk catch-up sesudah restart.
        """
        nilai = {p["symbol"]: p["qty"] * p["mark"] for p in posisi}
        sisa_kas = kas
        for simbol, bobot in TARGET.items():
            tujuan = ekuitas * bobot * fraksi_target
            kurang = tujuan - nilai.get(simbol, 0.0)
            if kurang < 1.0:
                continue
            notional = min(kurang, max(sisa_kas * 0.99, 0.0))
            if self.beli(simbol, notional):
                sisa_kas -= notional
        log("%s selesai (fraksi target %.2f, ekuitas %.2f)"
            % (label, fraksi_target, ekuitas))

    def jual_separuh(self, posisi, alasan):
        for p in posisi:
            self.jual(p["symbol"], p["qty"] * 0.5)
        log("jual separuh semua posisi: %s" % alasan)

    def tutup_semua(self, posisi, alasan):
        for p in posisi:
            self.jual(p["symbol"], p["qty"])
        log("flatten semua posisi: %s" % alasan)

    # -- logika per poll -------------------------------------------------
    def poll(self, saat_et):
        ekuitas, kas = self.api.akun()
        posisi = self.api.posisi()
        st = self.state

        if st["start_equity"] is None:
            st["start_equity"] = ekuitas
            st["peak_equity"] = ekuitas
            self.simpan_state()
            log("start_equity ditetapkan %.2f" % ekuitas)
        if ekuitas > (st["peak_equity"] or 0.0):
            st["peak_equity"] = ekuitas
            self.simpan_state()

        pnl = ekuitas / st["start_equity"] - 1.0
        drawdown = 1.0 - ekuitas / st["peak_equity"] if st["peak_equity"] else 0.0
        log("monitor equity=%.2f cash=%.2f pnl=%+.3f%% peak=%.2f dd=%.3f%% posisi=%d"
            % (ekuitas, kas, pnl * 100, st["peak_equity"], drawdown * 100,
               len(posisi)))

        if st["flat"]:
            return

        # Rel 1: rugi 1% dari awal -> keluar sepenuhnya, pekan ini usai.
        if pnl <= BATAS_RUGI_FLATTEN and posisi:
            self.tutup_semua(posisi, "pnl %.3f%% <= -1,0%%" % (pnl * 100))
            st["flat"] = True
            self.simpan_state()
            return

        self.urus_tranche(saat_et, ekuitas, kas, posisi, pnl)

        # Posisi bisa berubah karena tranche; rel trim membaca ulang
        # keadaan aktual sebelum memutuskan menjual separuh.
        posisi = self.api.posisi()

        # Rel 2 & 3 berbagi satu penjaga trim: separuh posisi hanya
        # dijual sekali, entah sebabnya drawdown atau kunci profit,
        # agar dua sebab berurutan tidak mengosongkan portofolio.
        sudah_trim = st["drawdown_trimmed"] or st["profit_trimmed"]
        if posisi and not sudah_trim:
            if drawdown >= BATAS_DRAWDOWN_TRIM:
                self.jual_separuh(posisi, "drawdown %.3f%% dari puncak"
                                  % (drawdown * 100))
                st["drawdown_trimmed"] = True
                self.tandai_trim(saat_et)
            elif pnl >= BATAS_PROFIT_TRIM:
                self.jual_separuh(posisi, "kunci profit pnl %+.3f%%" % (pnl * 100))
                st["profit_trimmed"] = True
                self.tandai_trim(saat_et)

        # Kunci akhir 30 Des 15:30 ET menjelang tenggat lock: ambil
        # separuh bila sudah untung cukup; bila belum, tahan sisanya
        # (menjual penuh hanya membakar fee, ekuitas ditandai close).
        if (not st["final_lock_done"] and posisi
                and sudah_lewat(saat_et, "2026-12-30", 15, 30)):
            if pnl >= BATAS_KUNCI_AKHIR:
                self.jual_separuh(posisi, "kunci akhir 30 Des pnl %+.3f%%"
                                  % (pnl * 100))
            else:
                log("kunci akhir dilewati: pnl %+.3f%% < +0,8%%, tahan sisa"
                    % (pnl * 100))
            st["final_lock_done"] = True
            self.simpan_state()

    def tandai_trim(self, saat_et):
        # Trim pada 30 Des sudah mencapai tujuan kunci akhir; jangan
        # menjual separuh lagi pada hari yang sama.
        if saat_et.strftime("%Y-%m-%d") == "2026-12-30":
            self.state["final_lock_done"] = True
        self.simpan_state()

    def urus_tranche(self, saat_et, ekuitas, kas, posisi, pnl):
        st = self.state
        tanggal = saat_et.strftime("%Y-%m-%d")

        # Tranche1: 23 Des 09:40 ET (catch-up selama sesi yang sama).
        if (not st["tranche1"] and tanggal == "2026-12-23"
                and sudah_lewat(saat_et, tanggal, 9, 40)):
            spy = perubahan_spy_hari_ini()
            st["defensive"] = spy < -0.004
            fraksi = 0.35 if st["defensive"] else 0.60
            log("tranche1: SPY hari ini %+.3f%% -> %s, fraksi %.2f"
                % (spy * 100, "defensif" if st["defensive"] else "normal", fraksi))
            self.beli_keranjang(ekuitas, kas, fraksi, posisi, "tranche1")
            st["tranche1"] = True
            self.simpan_state()
            posisi = self.api.posisi()

        # Tranche2: sisa menuju target penuh, dengan gerbang per tahap.
        if st["tranche2"] or st["tranche2_stage"] >= 3:
            return
        jadwal_semua = [("2026-12-23", 13, 30), ("2026-12-24", 10, 0),
                        ("2026-12-28", 10, 0)]
        # Tahap yang sesinya sudah lewat tanpa sempat dicoba (bot mati
        # seharian) dilompati langsung ke tahap yang masih relevan.
        while (st["tranche2_stage"] < 3
               and tanggal > jadwal_semua[st["tranche2_stage"]][0]):
            log("tranche2 tahap %d terlewat sesinya; dilompati"
                % st["tranche2_stage"])
            st["tranche2_stage"] += 1
            self.simpan_state()
        if st["tranche2_stage"] >= 3:
            log("tranche2 batal: semua tahap terlewat")
            return
        tahap = st["tranche2_stage"]
        jadwal = jadwal_semua[tahap]
        if tanggal != jadwal[0] or not sudah_lewat(saat_et, *jadwal):
            return

        spy = perubahan_spy_hari_ini()
        if tahap == 0:
            lolos = spy > -0.004 and pnl > -0.0025
            syarat = "SPY > -0,4%% dan pnl > -0,25%%"
        else:
            lolos = spy > -0.008
            syarat = "SPY > -0,8%%"
        log("tranche2 tahap %d: SPY %+.3f%% pnl %+.3f%% syarat %s -> %s"
            % (tahap, spy * 100, pnl * 100, syarat,
               "lolos" if lolos else "tunda"))
        if lolos:
            self.beli_keranjang(ekuitas, kas, 1.0, posisi, "tranche2")
            st["tranche2"] = True
            st["tranche2_stage"] = 3
        else:
            st["tranche2_stage"] = tahap + 1
            if st["tranche2_stage"] >= 3:
                log("tranche2 batal: semua tahap gagal gerbang")
        self.simpan_state()


def main():
    base = (os.environ.get("PREDICTED_API_URL")
            or os.environ.get("CT_API_URL") or DEFAULT_API)
    kunci = os.environ.get("CT_API_KEY") or ""
    commit8 = (os.environ.get("RACE_COMMIT8") or "").strip().lower()
    jalur_state = os.environ.get("BOT_STATE") or "bot_state.json"

    if not kunci:
        log("CT_API_KEY belum diset; bot tidak bisa jalan")
        return 2
    if not re.fullmatch(r"[0-9a-f]{8}", commit8):
        log("RACE_COMMIT8 harus tepat 8 hex, diterima %r" % commit8)
        return 2

    bot = Bot(Api(base, kunci), commit8, jalur_state)
    log("Pekan Tenang Capital mulai; api=%s commit8=%s target=%.0f%% ekuitas"
        % (base, commit8, sum(TARGET.values()) * 100))

    log_terakhir_luar = 0.0
    while True:
        saat = sekarang_et()
        if saat >= AKHIR:
            log("pekan lomba selesai (lewat 30 Des 16:00 ET); bot berhenti")
            return 0
        if dalam_sesi(saat):
            try:
                bot.poll(saat)
            except Exception as galat:
                # API tumbang sesaat bukan alasan crash; tidur lalu coba lagi.
                log("poll gagal: %s; tidur sebelum coba lagi" % galat)
            time.sleep(60)
        else:
            berikut = sesi_berikutnya(saat)
            if time.time() - log_terakhir_luar >= 3600:
                log("di luar sesi ET %s; sesi berikut %s"
                    % (saat.strftime("%Y-%m-%d %H:%M"), berikut))
                log_terakhir_luar = time.time()
            jeda = 300
            if berikut is not None:
                sisa = (berikut - saat).total_seconds()
                jeda = max(5, min(300, sisa))
            time.sleep(jeda)


if __name__ == "__main__":
    sys.exit(main())
