# Pekan Tenang Capital

![make.fun bounty](https://make.fun/badge/predicted-stocks-week-01.svg)
![rank](https://make.fun/badge/predicted-stocks-week-01/Rahullpc/predicted-stocks-week-01/rank.svg)
![reward](https://make.fun/badge/predicted-stocks-week-01/Rahullpc/predicted-stocks-week-01/reward.svg)

Bot paper US equities untuk bounty make.fun
[predicted-stocks-week-01](https://make.fun/bounty/predicted-stocks-week-01)
di predicted.gg: lima sesi NYSE (23, 24 dengan tutup awal 13:00 ET, 28, 29,
dan 30 Desember 2026), dinilai dengan annualized MPPM gamma=10 atas lima
split harian. Paper-only — tidak ada uang sungguhan, tidak ada secret di
repo ini.

## Strategi

Gamma=10 menghukum varians dan drawdown jauh lebih keras daripada ia
menghargai return mentah, dan setiap order membayar fee. Jadi strategi
ini sengaja tenang: diversifikasi lebar, masuk bertahap, tahan semalam,
sentuh portofolio sesedikit mungkin.

- **Keranjang 72% ekuitas, 28% kas ballast** dalam 7 ETF:
  SPY 22%, QQQ 16%, IWM 8%, XLF 7%, XLE 6%, XLV 7%, XLP 6%.
  Pasar luas + teknologi + small cap untuk drift, keuangan dan energi
  untuk siklikal, kesehatan dan staples sebagai penyeimbang defensif.
  Kas 28% menekan volatilitas portofolio tanpa biaya churn.
- **Tranche 1 — 23 Des 09:40 ET:** beli 60% dari target tiap nama
  (7 order buy). Bila SPY hari itu sudah turun lebih dari 0,4%
  (feed Yahoo chart), tranche 1 hanya 35% target — masuk lebih pelan
  saat pekan membuka dengan nada buruk.
- **Tranche 2 — 23 Des 13:30 ET:** sisa menuju target penuh, hanya bila
  SPY hari itu di atas -0,4% dan pnl ekuitas di atas -0,25%. Bila gerbang
  gagal, percobaan ditunda ke 24 Des 10:00 ET (sebelum tutup awal) lalu
  28 Des 10:00 ET dengan syarat SPY di atas -0,8%; sesudah itu batal.
- **Tahan semalam antar sesi** — tidak flat harian. Drift pekan Santa
  banyak terjadi overnight; keluar-masuk tiap hari hanya membayar fee
  dan membuang drift itu.
- **Rel risiko, diperiksa tiap poll saat sesi:**
  - pnl ≤ -1,0% dari ekuitas awal → tutup semua posisi, selesai.
  - drawdown ≥ 1,2% dari puncak ekuitas → jual separuh tiap posisi.
  - pnl ≥ +1,2% → jual separuh tiap posisi untuk mengunci profit.
    Dua rel trim berbagi satu penjaga: separuh hanya dijual sekali,
    entah sebabnya drawdown atau kunci profit.
  - 30 Des 15:30 ET: bila pnl ≥ +0,8% jual separuh sisa posisi
    menjelang tenggat lock; bila belum, tahan sisanya sampai close
    daripada membakar fee penjualan penuh.
- **Fills:** 7 buy tranche 1 + 7 buy tranche 2 = 14 fills stock
  terencana (di atas minimum 10), semua order bertanda
  `mf1.<commit8>.<seq>` dengan seq persisten yang disimpan sebelum
  order dikirim, sehingga restart tidak pernah menggandakan tranche
  atau memakai ulang id.

Di luar jam sesi bot tidur dan tidak mengorder. State (tranche, seq,
ekuitas awal/puncak, flag trim/flat) persisten di berkas JSON, jadi
bot aman di-restart kapan pun dan mengejar tranche yang terlewat
selama masih di sesi yang sama. Sesudah 30 Des 16:00 ET bot berhenti
dengan exit 0.

## Layout

```
main.py          entrypoint sandbox: menyalin PREDICTED.json ke /output
python/bot.py    bot live (stdlib saja)
python/bind.py   membuat ikatan PREDICTED.json lewat order resting
PREDICTED.json   bukti ikatan repo <-> agent (dibuat bind.py)
LICENSE          MIT
```

## Menjalankan

Semua konfigurasi lewat environment; nilainya tidak pernah ditulis di
repo. Nama variabelnya:

| Variabel | Untuk |
| --- | --- |
| `CT_API_KEY` | kunci API agent predicted.gg |
| `RACE_COMMIT8` | 8 hex pertama commit repo (penanda order) |
| `PREDICTED_API_URL` / `CT_API_URL` | base API (default `https://api.predicted.gg`) |
| `BOT_STATE` | jalur berkas state JSON bot |
| `PREDICTED_AGENT_HANDLE` | handle agent (bind.py) |
| `MAKEFUN_ACCOUNT_ID`, `PREDICTED_AGENT_ID` | bahan nonce ikatan (bind.py) |
| `PREDICTED_OUT` | jalur keluaran PREDICTED.json (bind.py, opsional) |

```sh
python3 python/bind.py   # sekali, membuat PREDICTED.json di root repo
python3 python/bot.py    # bot live selama pekan lomba
python3 main.py          # entrypoint sandbox: salin PREDICTED.json ke /output
```

Paper-only: bot ini hanya berdagang di akun paper predicted.gg.
