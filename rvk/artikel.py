"""Mengambil teks dan alamat foto dari halaman artikel."""
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import unquote, urljoin, urlparse

from rvk.sumber import unduh

LEWATI = {"script", "style", "nav", "header", "footer", "aside", "form", "noscript"}
MAKS_TEKS = 8000


@dataclass(frozen=True)
class Artikel:
    teks: str
    foto: list[str]


class _Pembaca(HTMLParser):
    def __init__(self, dasar: str):
        super().__init__(convert_charrefs=True)
        self.dasar, self.paragraf, self.foto, self.utama = dasar, [], [], []
        self.lewat, self.di_artikel, self.buf = 0, 0, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta" and a.get("property") == "og:image" and a.get("content"):
            self.utama.append(urljoin(self.dasar, a["content"]))
        if tag in LEWATI:
            self.lewat += 1
        elif tag == "article":
            self.di_artikel += 1
        elif tag == "p" and not self.lewat:
            self.buf = []
        elif tag == "img" and self.di_artikel and not self.lewat:
            src = a.get("data-src") or a.get("src") or ""
            if re.search(r"\.(jpe?g|png|webp)", src, re.I):
                self.foto.append(urljoin(self.dasar, src))

    def handle_endtag(self, tag):
        if tag in LEWATI:
            self.lewat = max(0, self.lewat - 1)
        elif tag == "article":
            self.di_artikel = max(0, self.di_artikel - 1)
        elif tag == "p" and self.buf is not None:
            teks = re.sub(r"\s+", " ", "".join(self.buf)).strip()
            if len(teks) > 60:
                self.paragraf.append(teks)
            self.buf = None

    def handle_data(self, data):
        if self.buf is not None and not self.lewat:
            self.buf.append(data)


def _nama(url: str) -> str:
    return unquote(urlparse(url).path).rsplit("/", 1)[-1].lower()


def _besar(url: str) -> str:
    """Meminta ukuran lebih besar dari situs yang memang menyediakannya lewat alamat foto."""
    if "akcdn.detik.net.id/" in url or "/wp-content/uploads/" in url:
        return re.sub(r"\?w=\d+(&h=\d+)?(&crop=1)?", "?w=1200", url)
    return url


def urai(isi: str, dasar: str) -> Artikel:
    p = _Pembaca(dasar)
    p.feed(isi)
    # Foto lain hanya dipakai kalau namanya semirip foto utama, supaya
    # gambar iklan dan artikel terkait tidak ikut.
    foto, dilihat = [], set()
    awalan = _nama(p.utama[0])[:20] if p.utama else None
    mirip = [f for f in p.foto if awalan and _nama(f).startswith(awalan)]
    for f in (mirip or p.utama[:1]):
        if _nama(f) not in dilihat:
            dilihat.add(_nama(f))
            foto.append(_besar(f))
    return Artikel("\n".join(dict.fromkeys(p.paragraf))[:MAKS_TEKS], foto[:3])


def baca(tautan: str, ambil=unduh) -> Artikel:
    return urai(ambil(tautan).decode("utf-8", "replace"), tautan)
