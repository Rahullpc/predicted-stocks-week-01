"""Entrypoint sandbox Pekan Tenang Capital.

Tugasnya sederhana dan sengaja membosankan: menemukan berkas
PREDICTED.json yang mengikat repo ini ke agent predicted.gg, memeriksa
isinya masuk akal, lalu menyalinnya apa adanya (byte-identical) ke
folder output agar pemeriksa bounty bisa membacanya. Tidak ada logika
trading di sini; bot live tinggal di python/bot.py.
"""

import json
import os
import shutil
import sys


def kandidat_sumber():
    """Urutan lokasi PREDICTED.json yang dicoba, dari yang paling resmi."""
    di_sini = os.path.dirname(os.path.abspath(__file__))
    yield "/bot/PREDICTED.json"
    yield os.path.join(di_sini, "PREDICTED.json")
    yield os.path.join(os.getcwd(), "PREDICTED.json")


def cari_sumber():
    for jalur in kandidat_sumber():
        if os.path.isfile(jalur):
            return jalur
    return None


def validasi(jalur):
    """Pastikan JSON terbaca dan memuat tiga kunci ikatan yang wajib ada."""
    with open(jalur, "rb") as berkas:
        isi = json.loads(berkas.read().decode("utf-8"))
    if not isinstance(isi, dict):
        raise ValueError("PREDICTED.json harus berupa objek JSON")
    for kunci in ("handle", "order", "receipt"):
        if kunci not in isi or isi[kunci] in (None, ""):
            raise ValueError("PREDICTED.json kehilangan kunci %r" % kunci)
    return isi


def folder_output():
    """Utamakan /output; bila tidak bisa ditulis, mundur ke ./output."""
    for tujuan in ("/output", os.path.join(os.getcwd(), "output")):
        try:
            os.makedirs(tujuan, exist_ok=True)
            uji = os.path.join(tujuan, ".tulis-uji")
            with open(uji, "wb") as berkas:
                berkas.write(b"ok")
            os.remove(uji)
            return tujuan
        except OSError:
            continue
    return None


def main():
    sumber = cari_sumber()
    if sumber is None:
        print("PREDICTED.json tidak ditemukan di lokasi mana pun", file=sys.stderr)
        return 1
    try:
        isi = validasi(sumber)
    except (OSError, ValueError) as galat:
        print("PREDICTED.json tidak valid: %s" % galat, file=sys.stderr)
        return 1
    tujuan_dir = folder_output()
    if tujuan_dir is None:
        print("folder output tidak bisa dibuat/ditulis", file=sys.stderr)
        return 1
    tujuan = os.path.join(tujuan_dir, "PREDICTED.json")
    # Salin mentah-mentah: pemeriksa membandingkan receipt, jadi satu
    # byte pun tidak boleh berubah karena pemformatan ulang.
    shutil.copyfile(sumber, tujuan)
    print("PREDICTED.json (%s) disalin ke %s" % (isi["handle"], tujuan))
    return 0


if __name__ == "__main__":
    sys.exit(main())
