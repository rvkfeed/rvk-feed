import json
import re
import struct
from pathlib import Path

import pytest

from buat_draf import jalankan
from rvk.gambar import Foto, chrome, susun
from rvk.penulis import GagalMenulis, NilaiFoto, Penulis, Pilihan, PilihanFoto, Poin, Temuan
from rvk.unggah import GagalUnggah, simpan_github, terbitkan, unggah_draf
from tests.test_naskah import KINI, MATERI, Klien, naskah, rss

PNG = Path("rvk/templat/maskot.png")


def ukuran_jpeg(f: Path):
    d, i = f.read_bytes(), 2
    assert d[:2] == b"\xff\xd8", "bukan JPEG"
    while not 0xC0 <= d[i + 1] <= 0xC3:
        i += 2 + struct.unpack(">H", d[i + 2:i + 4])[0]
    t, l = struct.unpack(">HH", d[i + 5:i + 9])
    return l, t


def ambil(url):
    if url == "feed":
        return rss(("Avengers", "http://a/1", 1), ("Doomsday", "http://a/2", 2))
    if url.endswith(".png"):
        return PNG.read_bytes()
    return f'<meta property="og:image" content="/x.png"><article><p>{MATERI * 3}</p></article>'.encode()


FEED = [("Hypebeast", "feed")]
PILIH = Pilihan(nomor=1, terkait=[2], alasan="ramai")


def nilai(layak=True, nomor=1):
    return PilihanFoto(foto=[NilaiFoto(nomor=nomor, alasan="", layak=layak, fokus_x=50, fokus_y=120, aman_dipotong=False)])


@pytest.mark.parametrize("foto,ada_foto", [(nilai(), True), (nilai(layak=False), False), (nilai(nomor=9), False), ("refusal", False)])
def test_ujung_ke_ujung(tmp_path, foto, ada_foto):
    hasil = jalankan(Penulis(Klien(PILIH, naskah(), Temuan(masalah=[]), foto)), tmp_path, KINI, FEED, ambil)
    assert [ukuran_jpeg(hasil / f"slide-{i}.jpg") for i in (1, 2, 3)] == [(1080, 1350)] * 3
    assert "Courtesy of Hypebeast" in (hasil / "caption.txt").read_text("utf-8")
    assert bool(json.loads((hasil / "draf.json").read_text("utf-8"))["asal_foto"]) is ada_foto
    assert json.loads((tmp_path / "riwayat.json").read_text("utf-8"))["tata"] == "tengah"  # sampul berikutnya berganti
    # kedua berita tentang peristiwa yang sama tidak diusulkan lagi
    assert jalankan(Penulis(Klien()), tmp_path, KINI, FEED, ambil) is None


def test_tidak_ada_yang_layak(tmp_path):
    k = Klien(Pilihan(nomor=None, terkait=[], alasan="sepi"))
    assert jalankan(Penulis(k), tmp_path, KINI, FEED, ambil) is None


def test_artikel_tidak_terbaca(tmp_path):
    def putus(url):
        if url == "feed":
            return ambil(url)
        raise OSError("403")

    assert jalankan(Penulis(Klien(PILIH)), tmp_path, KINI, FEED, putus) is None


def test_menyerah_setelah_tiga_berita(tmp_path):
    satu = Pilihan(nomor=1, terkait=[], alasan="")
    bahaya = [satu, naskah(risiko="tinggi")]

    def banyak(url):
        return rss(*((f"Berita {i}", f"http://a/{i}", 1) for i in range(5))) if url == "feed" else ambil(url)

    with pytest.raises(GagalMenulis, match="3 berita"):
        jalankan(Penulis(Klien(*bahaya * 3)), tmp_path, KINI, FEED, banyak)


@pytest.mark.parametrize("jumlah,tata", [(0, "bawah"), (2, "bawah"), (1, "tengah"), (3, "tengah")])
def test_teks_panjang_tetap_muat(tmp_path, jumlah, tata):
    n = naskah(
        judul=" ".join(["PERTANGGUNGJAWABAN"] * 10), subjudul=" ".join(["internasional"] * 12),
        poin=[Poin(sorotan="Penyelenggaraan internasional berkelanjutan sepenuhnya", keterangan=" ".join(["internasional"] * 16))] * 3,
        judul_penutup=" ".join(["PERTANGGUNGJAWABAN"] * 6), isi_penutup=" ".join(["internasional"] * 30))
    for html in susun(n, "Rolling Stone, CNBC Indonesia, CNN Indonesia", [Foto(PNG)] * jumlah, tata):
        dom = chrome(html, "--dump-dom", kerja=tmp_path)
        muat = re.findall(r'data-muatkah="(\w+)"', dom)
        assert muat and set(muat) == {"true"}
        assert 'data-tumpang="0"' in dom


def test_risiko_tinggi_diganti_berita_lain(tmp_path):
    satu = Pilihan(nomor=1, terkait=[], alasan="")
    k = Klien(satu, naskah(risiko="tinggi"), satu, naskah(topik="SEPAK BOLA"), Temuan(masalah=[]), nilai())
    hasil = jalankan(Penulis(k), tmp_path, KINI, FEED, ambil)
    assert json.loads((hasil / "draf.json").read_text("utf-8"))["tautan"] == ["http://a/2"]
    assert json.loads((tmp_path / "riwayat.json").read_text("utf-8"))["topik"] == ["SEPAK BOLA"]


# --- unggah ---
class Instagram:
    def __init__(self, akun="rvkfeed", status="FINISHED", putus=False):
        self.akun, self.status, self.putus, self.kirim = akun, status, putus, []

    def __call__(self, metode, url, token, data=None):
        if metode == "GET":
            return {"data": [{"id": "9", "username": "lain"}, {"id": "7", "username": self.akun}]} if "/me/assigned" in url else {"status_code": self.status}
        assert "/7/media" in url
        self.kirim.append((url.rsplit("/", 1)[-1], data))
        if self.putus and url.endswith("media_publish"):
            raise TimeoutError("lama")
        return {"id": str(len(self.kirim))}


def test_terbitkan():
    ig = Instagram()
    assert terbitkan(["a", "b", "c"], "halo", "t", ig) == "5"
    assert [u for u, _ in ig.kirim] == ["media"] * 4 + ["media_publish"]
    assert ig.kirim[0][1] == {"image_url": "a", "is_carousel_item": True}
    assert ig.kirim[3][1] == {"media_type": "CAROUSEL", "children": "1,2,3", "caption": "halo", "is_ai_generated": True}
    assert ig.kirim[4][1] == {"creation_id": "4"}


@pytest.mark.parametrize("ig,terkirim", [(Instagram(akun="lain"), 0), (Instagram(status="ERROR"), 1), (Instagram(putus=True), 5)])
def test_terbitkan_gagal_tanpa_diulang(ig, terkirim):
    with pytest.raises(GagalUnggah):
        terbitkan(["a", "b", "c"], "halo", "t", ig)
    assert len(ig.kirim) == terkirim


def test_repo_harus_publik(tmp_path):
    (tmp_path / "x").write_bytes(b"x")
    alamat = {"GET": {"sha": "1"}, "PUT": {"content": {"download_url": "https://raw/x?token=abc"}}}
    with pytest.raises(GagalUnggah, match="publik"):
        simpan_github(tmp_path / "x", "x", "a/b", "t", lambda m, *_: alamat[m])


def test_riwayat_disimpan_sebelum_terbit(tmp_path):
    urut = []
    (tmp_path / "caption.txt").write_text("halo", "utf-8")
    env = {"GITHUB_REPOSITORY": "a/b", "GITHUB_TOKEN": "x", "IG_TOKEN": "y"}
    unggah_draf(tmp_path, tmp_path / "r.json", env, lambda f, j, *_: urut.append(j) or j, lambda *a: urut.append("terbit"))
    assert urut[0] == "draf/riwayat.json" and urut[-1] == "terbit" and len(urut) == 5
    with pytest.raises(GagalUnggah, match="IG_TOKEN"):
        unggah_draf(tmp_path, tmp_path / "r.json", {})


def test_karakter_khusus():
    html = susun(naskah(judul='<b>A&B</b> "x"'), "H&M", [])[0]
    assert "&lt;b&gt;A&amp;B&lt;/b&gt;" in html and "H&amp;M" in html


def test_skor_tidak_terpenggal():
    assert "2\u2060-\u20603" in susun(naskah(judul="Manchester United kalah 2-3"), "X", [])[0]


def test_berita_tertentu_boleh_terbit_ulang(tmp_path):
    (tmp_path / "riwayat.json").write_text('{"tautan": ["http://a/2"]}', "utf-8")
    k = Klien(naskah(), Temuan(masalah=[]), nilai())
    hasil = jalankan(Penulis(k), tmp_path, KINI, FEED, ambil, ["http://a/2"])
    assert json.loads((hasil / "draf.json").read_text("utf-8"))["tautan"] == ["http://a/2"]
    with pytest.raises(GagalMenulis, match="tidak ada lagi"):
        jalankan(Penulis(Klien()), tmp_path, KINI, FEED, ambil, ["http://a/9"])
