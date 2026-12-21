"""Membuat satu draf RVK Feed dari berita hari ini. Hanya terbit kalau dijalankan dengan --terbitkan."""
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import anthropic

from rvk import artikel, sumber
from rvk.gambar import Foto, render
from rvk.penulis import GagalMenulis, Penulis, jenis_gambar
from rvk.unggah import GagalUnggah, unggah_draf

SINI = Path(__file__).resolve().parent
MAKS_COBA = 3
MIN_TEKS = 200
MIN_FOTO = 15_000  # byte; di bawah ini biasanya ikon atau gambar mini
MAKS_FOTO = 3_500_000  # byte; batas aman untuk dikirim ke Claude
MAKS_NILAI = 4
KUNCI = Path.home() / ".rvkfeed-kunci.txt"  # di luar folder proyek supaya tidak ikut terunggah


def klien() -> anthropic.Anthropic:
    if not os.environ.get("ANTHROPIC_API_KEY") and KUNCI.exists():
        return anthropic.Anthropic(api_key=KUNCI.read_text("utf-8-sig").strip())
    return anthropic.Anthropic()


def ambil_foto(alamat: list[str], ambil=sumber.unduh) -> list[tuple[str, bytes]]:
    hasil = []
    for url in dict.fromkeys(alamat):
        try:
            isi = ambil(url)
        except Exception as e:
            print(f"Foto dilewati ({e})")
            continue
        if jenis_gambar(isi) and MIN_FOTO <= len(isi) <= MAKS_FOTO and isi not in [i for _, i in hasil]:
            hasil.append((url, isi))
    return hasil[:MAKS_NILAI]


def pilih_foto(penulis: Penulis, naskah, foto: list[tuple[str, bytes]], folder: Path) -> tuple[list[Foto], list[str]]:
    """Foto yang cocok dengan berita. Kalau tidak ada, sampul memakai maskot."""
    if not foto:
        return [], []
    try:
        nilai = penulis.nilai_foto(naskah, [isi for _, isi in foto])
    except GagalMenulis as e:
        print("Foto tidak dipakai:", e)
        return [], []
    hasil, asal = [], []
    for n in nilai:
        url, isi = foto[n.nomor - 1]
        f = folder / f"foto-{n.nomor}"
        f.write_bytes(isi)
        hasil.append(Foto(f, min(100, max(0, n.fokus_x)), min(100, max(0, n.fokus_y)), not n.aman_dipotong))
        asal.append(url)
    return hasil, asal


def buat(penulis: Penulis, utama, terkait, folder: Path, sekarang: datetime, ambil, tata: str) -> tuple[Path, str]:
    bahan = []
    for b in [utama, *terkait[:2]]:
        try:
            bahan.append((b, artikel.baca(b.tautan, ambil)))
        except Exception as e:
            print(f"Artikel {b.sumber} tidak terbaca ({e})")
    bahan = [(b, a) for b, a in bahan if len(a.teks) >= MIN_TEKS]
    if not bahan:
        raise GagalMenulis("Tidak ada artikel yang bisa dibaca, jadi faktanya tidak bisa diperiksa.")

    naskah = penulis.tulis(bahan)
    nama_sumber = ", ".join(dict.fromkeys(b.sumber for b, _ in bahan))
    # Foto berseling antarartikel supaya sampulnya tidak berasal dari satu sumber saja.
    alamat = [a.foto[i] for i in range(3) for _, a in bahan if i < len(a.foto)]
    tujuan = folder / f"{sekarang:%Y%m%d-%H%M}"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        foto, asal = pilih_foto(penulis, naskah, ambil_foto(alamat, ambil), Path(tmp))
        print(f"Foto: {len(foto)} dipakai, kotak judul di {tata}")
        render(naskah, nama_sumber, foto, tata, tujuan)

    (tujuan / "caption.txt").write_text(
        f"{naskah.caption}\n\nCourtesy of {nama_sumber}\n\n{' '.join(naskah.hashtag)}\n", "utf-8")
    (tujuan / "draf.json").write_text(json.dumps({
        "naskah": naskah.model_dump(), "tautan": [b.tautan for b, _ in bahan],
        "asal_foto": asal, "tata": tata, "biaya_usd": round(penulis.biaya, 4),
    }, ensure_ascii=False, indent=2), "utf-8")
    return tujuan, naskah.topik


def jalankan(penulis: Penulis, folder: Path, sekarang: datetime, feeds=sumber.FEEDS, ambil=sumber.unduh,
             khusus: list[str] = []) -> Path | None:
    """`khusus` berisi tautan artikel tentang satu peristiwa, untuk menulis berita itu walau pernah terbit."""
    riwayat = sumber.Riwayat(folder / "riwayat.json")
    berita, gagal = sumber.ambil_semua(sekarang, feeds, ambil)
    for g in gagal:
        print("Sumber gagal:", g)

    if khusus:
        ada = {b.tautan: b for b in berita}
        pilihan = [ada[t] for t in khusus if t in ada]
        if not pilihan:
            raise GagalMenulis("Berita yang diminta tidak ada lagi di RSS 24 jam terakhir.")
        print("Diminta:", pilihan[0].judul)
        tujuan, topik = buat(penulis, pilihan[0], pilihan[1:], folder, sekarang, ambil, riwayat.tata)
        riwayat.catat(*khusus, topik=topik)
        print(f"Draf siap: {tujuan}  biaya AI US${penulis.biaya:.3f}")
        return tujuan

    for _ in range(MAKS_COBA):
        berita = [b for b in berita if not riwayat.sudah(b.tautan)]
        if not berita:
            print("Tidak ada berita baru dalam 24 jam terakhir.")
            return None
        utama, terkait, alasan = penulis.pilih(berita, riwayat.topik)
        if utama is None:
            print("Tidak ada draf:", alasan)
            return None
        print(f"Dipilih: {utama.judul} ({utama.sumber}). {alasan}")
        tautan = [utama.tautan, *(b.tautan for b in terkait)]
        try:
            tujuan, topik = buat(penulis, utama, terkait, folder, sekarang, ambil, riwayat.tata)
        except GagalMenulis as e:
            print("Dilewati:", e)
            riwayat.catat(*tautan)
            continue
        riwayat.catat(*tautan, topik=topik)
        print(f"Draf siap: {tujuan}  biaya AI US${penulis.biaya:.3f} ({penulis.masuk} token masuk, {penulis.keluar} keluar)")
        return tujuan
    raise GagalMenulis(f"{MAKS_COBA} berita dicoba, tidak ada yang lolos pemeriksaan.")


def main() -> int:
    folder = SINI / "draf"
    folder.mkdir(exist_ok=True)
    try:
        tujuan = jalankan(Penulis(klien()), folder, datetime.now(timezone.utc),
                          khusus=os.environ.get("TAUTAN", "").split())
        if tujuan and "--terbitkan" in sys.argv[1:]:
            print("Terbit di Instagram, nomor media", unggah_draf(tujuan, folder / "riwayat.json"))
    except GagalMenulis as e:
        print("Draf dibatalkan:", e)
        return 1
    except GagalUnggah as e:
        print("Gagal mengunggah:", e)
        return 1
    except anthropic.AuthenticationError:
        print("Kunci API Claude ditolak. Periksa ANTHROPIC_API_KEY.")
        return 1
    except anthropic.APIStatusError as e:
        print(f"API Claude menolak permintaan ({e.status_code}): {e.message}")
        return 1
    except anthropic.APIConnectionError:
        print("Tidak bisa menghubungi API Claude. Periksa internet.")
        return 1
    except (anthropic.AnthropicError, TypeError) as e:
        print("Kunci API Claude belum dipasang.", e)
        return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
