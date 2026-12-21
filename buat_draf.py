"""Membuat satu draf RVK Feed dari berita hari ini. Hanya terbit kalau dijalankan dengan --terbitkan."""
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import anthropic

from rvk import artikel, sumber
from rvk.gambar import TOPIK_FOTO, render
from rvk.penulis import GagalMenulis, Penulis
from rvk.unggah import GagalUnggah, unggah_draf

SINI = Path(__file__).resolve().parent
MAKS_COBA = 3
MIN_TEKS = 200
KUNCI = Path.home() / ".rvkfeed-kunci.txt"  # di luar folder proyek supaya tidak ikut terunggah


def klien() -> anthropic.Anthropic:
    if not os.environ.get("ANTHROPIC_API_KEY") and KUNCI.exists():
        return anthropic.Anthropic(api_key=KUNCI.read_text("utf-8-sig").strip())
    return anthropic.Anthropic()


def simpan_foto(alamat: list[str], folder: Path, ambil=sumber.unduh) -> list[Path]:
    hasil = []
    for i, url in enumerate(alamat):
        try:
            isi = ambil(url)
        except Exception as e:
            print(f"Foto dilewati ({e})")
            continue
        if isi[:3] == b"\xff\xd8\xff" or isi[:4] == b"\x89PNG" or isi[8:12] == b"WEBP":
            f = folder / f"foto-{i}"
            f.write_bytes(isi)
            hasil.append(f)
    return hasil


def buat(penulis: Penulis, utama, terkait, folder: Path, sekarang: datetime, ambil) -> tuple[Path, str]:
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
    if naskah.risiko == "tinggi":
        raise GagalMenulis("Berita berisiko tinggi, tidak diterbitkan otomatis.")
    nama_sumber = ", ".join(dict.fromkeys(b.sumber for b, _ in bahan))
    asal = next(((b, a.foto) for b, a in bahan if a.foto), None) if naskah.topik in TOPIK_FOTO else None
    tujuan = folder / f"{sekarang:%Y%m%d-%H%M}"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        foto = simpan_foto(asal[1], Path(tmp), ambil) if asal else []
        render(naskah, nama_sumber, foto, f"via {asal[0].sumber}" if foto else "", tujuan)

    (tujuan / "caption.txt").write_text(
        f"{naskah.caption}\n\nSumber: {nama_sumber}\n\n{' '.join(naskah.hashtag)}\n", "utf-8")
    (tujuan / "draf.json").write_text(json.dumps({
        "naskah": naskah.model_dump(), "tautan": [b.tautan for b, _ in bahan],
        "asal_foto": asal[1] if foto else [], "biaya_usd": round(penulis.biaya, 4),
    }, ensure_ascii=False, indent=2), "utf-8")
    return tujuan, naskah.topik


def jalankan(penulis: Penulis, folder: Path, sekarang: datetime, feeds=sumber.FEEDS, ambil=sumber.unduh) -> Path | None:
    riwayat = sumber.Riwayat(folder / "riwayat.json")
    berita, gagal = sumber.ambil_semua(sekarang, feeds, ambil)
    for g in gagal:
        print("Sumber gagal:", g)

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
            tujuan, topik = buat(penulis, utama, terkait, folder, sekarang, ambil)
        except GagalMenulis as e:
            print("Dilewati:", e)
            riwayat.catat(*tautan)
            continue
        riwayat.catat(*tautan, topik=topik)
        print(f"Draf siap: {tujuan}  biaya AI US${penulis.biaya:.3f}")
        return tujuan
    raise GagalMenulis(f"{MAKS_COBA} berita dicoba, tidak ada yang lolos pemeriksaan.")


def main() -> int:
    folder = SINI / "draf"
    folder.mkdir(exist_ok=True)
    try:
        tujuan = jalankan(Penulis(klien()), folder, datetime.now(timezone.utc))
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
