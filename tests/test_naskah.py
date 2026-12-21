from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from types import SimpleNamespace

import pytest

from rvk.artikel import Artikel, urai
from rvk.penulis import GagalMenulis, Naskah, Penulis, Pilihan, Poin, Temuan, angka, periksa
from rvk.sumber import Berita, Riwayat, ambil_semua, baca_feed

KINI = datetime(2026, 12, 21, 12, tzinfo=timezone.utc)


def rss(*item):
    isi = "".join(
        f"<item><title>{j}</title><link>{t}</link><pubDate>{format_datetime(KINI - timedelta(hours=h))}</pubDate></item>"
        for j, t, h in item
    )
    return f"<rss version='2.0'><channel><title>x</title>{isi}</channel></rss>".encode()


def naskah(**ubah):
    d = dict(
        topik="FILM", alasan_risiko="", risiko="rendah", judul="Avengers: Doomsday pecahkan rekor pembukaan Amerika",
        subjudul="US$365 juta dalam satu akhir pekan.",
        poin=[Poin(sorotan="US$365 juta", keterangan="Pendapatan akhir pekan perdana."),
              Poin(sorotan="US$1,2 miliar", keterangan="Rekor global milik Endgame.")],
        judul_penutup="Penonton tetap datang", isi_penutup="Kamu sudah nonton?",
        caption="Film ini tayang di 4.020 bioskop.", hashtag=["#Avengers", "#Marvel", "#RVKFeed"],
    )
    return Naskah(**{**d, **ubah})


MATERI = "grossed $365 million USD across 4,020 theaters, second to Endgame ($1.2 billion USD)"


# --- sumber ---
def test_umur_berita():
    hasil = baca_feed("X", rss(("Lama", "http://a/1", 25), ("Baru", "http://a/2", 23)), KINI)
    assert [b.judul for b in hasil] == ["Baru"]


def test_saring_bukan_berita():
    hasil = baca_feed("X", rss(("Wordle answer and hints", "http://a/1", 1), ("6 Zodiak Sial", "http://a/2", 1),
                               ("Trump polling", "http://a/politics/3", 1),
                               ("FOTO: Laga seru", "http://a/5", 1), ("Prediksi Persib vs Arema", "http://a/6", 1), ("Album baru", "http://a/4", 1)), KINI)
    assert [b.judul for b in hasil] == ["Album baru"]


def test_satu_sumber_mati():
    def ambil(url):
        if url == "mati":
            raise OSError("putus")
        return b"<html>bukan rss</html>" if url == "rusak" else rss(("Album baru", "http://a/1", 1))

    berita, gagal = ambil_semua(KINI, [("A", "mati"), ("B", "hidup"), ("C", "rusak")], ambil)
    assert [b.sumber for b in berita] == ["B"]
    assert [g.split(":")[0] for g in gagal] == ["A", "C"]


def test_riwayat_bertahan(tmp_path):
    Riwayat(tmp_path / "r.json").catat("http://a/1", topik="FILM")
    r = Riwayat(tmp_path / "r.json")
    assert r.sudah("http://a/1") and not r.sudah("http://a/2") and r.topik == ["FILM"]


# --- artikel ---
P = "Paragraf artikel yang cukup panjang untuk dianggap sebagai isi berita sungguhan, bukan menu."


def test_artikel():
    a = urai(f"""<meta property="og:image" content="/img/sepatu-merah-keren-banget-tw.jpg"><nav><p>{P} MENU</p></nav>
    <article><p>{P}</p><img src="/img/sepatu-merah-keren-banget-1.jpg?w=1"><img src="/img/sepatu-merah-keren-banget-1.jpg?w=2">
    <img src="/img/iklan.jpg"></article>""", "https://x.com/a")
    assert a.teks == P
    assert a.foto == ["https://x.com/img/sepatu-merah-keren-banget-1.jpg?w=1"]


def test_foto_diminta_lebih_besar():
    foto = lambda u: urai(f'<meta property="og:image" content="{u}">', "https://x.com/a").foto[0]
    assert foto("https://variety.com/wp-content/uploads/a.jpg?w=1000&amp;h=667&amp;crop=1").endswith("a.jpg?w=1200")
    assert foto("https://akcdn.detik.net.id/visual/a.jpeg?w=650&amp;q=80").endswith("a.jpeg?w=1200&q=80")
    assert foto("https://lain.com/a.jpg?w=650").endswith("?w=650")


def test_artikel_tanpa_foto():
    assert urai(f"<article><p>{P}</p></article>", "https://x.com/a").foto == []


# --- pemeriksaan ---
def test_angka_seragam():
    assert angka("US$1,2 miliar, 4.020 layar, 17,90 dan 41%") == {"1.2", "4020", "17.9", "41"}


def test_naskah_baik_lolos():
    assert periksa(naskah(), MATERI) == []


def test_kata_angka_di_sumber():
    assert periksa(naskah(subjudul="Sudah 6 minggu di puncak."), MATERI + " for a sixth week") == []


@pytest.mark.parametrize("ubah,pesan", [
    (dict(judul="satu dua tiga empat lima enam tujuh delapan sembilan sepuluh sebelas"), "judul"),
    (dict(subjudul="Raup US$999 juta."), "999"),
    (dict(hashtag=["#a", "#b"]), "hashtag"),
    (dict(hashtag=["#a", "#b", "#c", "#d", "#e", "#f"]), "hashtag"),
    (dict(caption='Kata dia, "ini film terbaik sepanjang hidup saya".'), "kutipan"),
])
def test_naskah_buruk_ditolak(ubah, pesan):
    assert any(pesan in s for s in periksa(naskah(**ubah), MATERI))


# --- klien tiruan ---
class Klien:
    def __init__(self, *jawaban):
        self.jawaban, self.pesan, self.messages, self.beta = list(jawaban), [], self, self

    def parse(self, **k):
        self.pesan.append(k["messages"][0]["content"])
        j = self.jawaban.pop(0)
        stop = j if isinstance(j, str) else "end_turn"
        return SimpleNamespace(stop_reason=stop, parsed_output=None if isinstance(j, str) else j,
                               usage=SimpleNamespace(input_tokens=1000, output_tokens=100))


B = Berita("Avengers", "http://a/1", "Hypebeast", KINI, "")
BAHAN = [(B, Artikel(MATERI, []))]


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_jawaban_gagal(stop):
    with pytest.raises(GagalMenulis):
        Penulis(Klien(stop)).tulis(BAHAN)


def test_perbaiki_sekali_lalu_berhasil():
    k = Klien(naskah(subjudul="US$999 juta"), naskah(), Temuan(masalah=[]))
    p = Penulis(k)
    assert p.tulis(BAHAN) == naskah()
    assert "999" in k.pesan[1]
    assert p.biaya == pytest.approx((3000 * 4 + 300 * 20) / 1e6)


def test_tetap_salah_ditolak():
    buruk = naskah(subjudul="US$999 juta")
    with pytest.raises(GagalMenulis, match="999"):
        Penulis(Klien(buruk, buruk)).tulis(BAHAN)


def test_cek_fakta_oleh_ai():
    k = Klien(naskah(), Temuan(masalah=["salah tim"]), naskah(), Temuan(masalah=["salah tim"]))
    with pytest.raises(GagalMenulis, match="salah tim"):
        Penulis(k).tulis(BAHAN)
    assert "salah tim" in k.pesan[2]


def test_pilih():
    p = Penulis(Klien(Pilihan(nomor=None, terkait=[], alasan="sepi"), Pilihan(nomor=9, terkait=[], alasan=""),
                      Pilihan(nomor=1, terkait=[1, 2, 7], alasan="ramai")))
    assert p.pilih([B]) == (None, [], "sepi")
    with pytest.raises(GagalMenulis):
        p.pilih([B])
    assert p.pilih([B, B]) == (B, [B], "ramai")
