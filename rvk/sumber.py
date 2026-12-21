"""Mengambil berita dari RSS dan mencatat berita yang pernah diusulkan."""
import calendar
import html
import json
import re
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import feedparser

FEEDS = [
    ("Hypebeast", "https://hypebeast.com/feed"),
    ("Sneaker News", "https://sneakernews.com/feed/"),
    ("Billboard", "https://www.billboard.com/feed/"),
    ("Pitchfork", "https://pitchfork.com/feed/feed-news/rss"),
    ("Rolling Stone", "https://www.rollingstone.com/feed/"),
    ("Variety", "https://variety.com/feed/"),
    ("Deadline", "https://deadline.com/feed/"),
    ("Soompi", "https://www.soompi.com/feed"),
    ("CNN Indonesia", "https://www.cnnindonesia.com/hiburan/rss"),
    ("CNBC Indonesia", "https://www.cnbcindonesia.com/lifestyle/rss"),
    ("detikSport", "https://sport.detik.com/sepakbola/rss"),
    ("CNN Indonesia", "https://www.cnnindonesia.com/olahraga/rss"),
    ("ESPN", "https://www.espn.com/espn/rss/soccer/news"),
    ("The Guardian", "https://www.theguardian.com/football/rss"),
]
UMUR_MAKS = timedelta(hours=24)
MAKS_PER_SUMBER = 15
BUKAN_BERITA = re.compile(
    r"wordle|zodiak|ramalan|answers? (today|and hints)|gift guide|buyer.s guide|"
    r"how to watch|where to watch|/politics/|"
    r"\bodds\b|prediksi|live streaming|link nonton|jadwal|/videos?/|^(foto|video) ?:",
    re.I,
)


@dataclass(frozen=True)
class Berita:
    judul: str
    tautan: str
    sumber: str
    waktu: datetime
    ringkasan: str


def unduh(url: str, maks: int = 15_000_000) -> bytes:
    if not url.startswith(("https://", "http://")):
        raise ValueError(f"alamat tidak didukung: {url[:80]}")
    minta = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; FeedReader/1.0)"})
    with urllib.request.urlopen(minta, timeout=20) as r:
        isi = r.read(maks + 1)
    if len(isi) > maks:
        raise ValueError("berkas terlalu besar")
    return isi


def _bersih(teks: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", teks or ""))).strip()


def baca_feed(nama: str, isi: bytes, sekarang: datetime) -> list[Berita]:
    hasil = []
    for e in feedparser.parse(isi).entries:
        t = e.get("published_parsed") or e.get("updated_parsed")
        if not t or not e.get("link") or not e.get("title"):
            continue
        waktu = datetime.fromtimestamp(calendar.timegm(t), timezone.utc)
        judul = _bersih(e.title)
        if sekarang - waktu > UMUR_MAKS or BUKAN_BERITA.search(f"{judul} {e.link}"):
            continue
        hasil.append(Berita(judul, e.link, nama, waktu, _bersih(e.get("summary", ""))[:300]))
    return sorted(hasil, key=lambda b: b.waktu, reverse=True)[:MAKS_PER_SUMBER]


def ambil_semua(sekarang: datetime, feeds=FEEDS, ambil=unduh) -> tuple[list[Berita], list[str]]:
    """Mengembalikan berita dan nama sumber yang gagal dibaca."""
    berita, gagal = [], []
    for nama, url in feeds:
        try:
            isi = ambil(url)
            if not feedparser.parse(isi).entries:
                raise ValueError("RSS kosong")
            berita += baca_feed(nama, isi, sekarang)
        except Exception as e:  # satu sumber mati tidak boleh menghentikan yang lain
            gagal.append(f"{nama}: {e}")
    return berita, gagal


class Riwayat:
    def __init__(self, path: Path):
        self.path = Path(path)
        isi = json.loads(self.path.read_text("utf-8")) if self.path.exists() else {}
        self.tautan, self.topik = isi.get("tautan", []), isi.get("topik", [])
        self.tata = isi.get("tata", "bawah")  # letak kotak judul untuk sampul berikutnya

    def sudah(self, tautan: str) -> bool:
        return tautan in self.tautan

    def catat(self, *tautan: str, topik: str | None = None) -> None:
        if topik:
            self.topik = (self.topik + [topik])[-6:]
            self.tata = "tengah" if self.tata == "bawah" else "bawah"
        self.tautan = (self.tautan + [t for t in tautan if t not in self.tautan])[-2000:]
        self.path.write_text(json.dumps({"topik": self.topik, "tata": self.tata, "tautan": self.tautan}, indent=0), "utf-8")
