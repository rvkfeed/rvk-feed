"""Mengubah naskah menjadi 3 slide JPEG lewat Chrome tanpa jendela."""
import os
import shutil
import subprocess
import tempfile
from html import escape
from pathlib import Path

from rvk.penulis import Naskah

ASET = Path(__file__).resolve().parent / "templat"
TOPIK_FOTO = {"SNEAKER", "FASHION"}
LEBAR, TINGGI = 1080, 1350

CSS = """
@font-face{font-family:Judul;src:url('ASET/Anton-Regular.ttf')}
@font-face{font-family:Isi;src:url('ASET/Barlow-SemiBold.ttf')}
:root{--r:#b3201f;--c:#f7eee4;--k:#0e0d0d}
*{box-sizing:border-box;margin:0;padding:0}
body{width:1080px;height:1350px;overflow:hidden;position:relative;font:600 40px/1.3 Isi;color:var(--k);background:var(--c)}
body.merah{background:var(--r);color:var(--c)}body.foto{background:#fff}
h1{font:400 112px/1.16 Judul;text-transform:uppercase;overflow-wrap:break-word}
.kotak{position:absolute;left:64px;width:952px;overflow:hidden}
.tag{position:absolute;left:64px;top:68px;font-size:42px}
.wm{position:absolute;right:56px;top:52px;width:138px}
.src{position:absolute;left:64px;bottom:52px;font-size:28px}
.lantai{position:absolute;left:0;right:0;bottom:0;height:330px;background:var(--c);border-top:10px solid var(--k)}
.maskot{position:absolute;left:520px}
.baris{position:absolute;left:64px;width:952px;border-top:8px solid var(--k);padding-top:14px}
.baris b{display:block;font:400 112px/1.22 Judul;color:var(--r);white-space:nowrap}
.ph{position:absolute;left:0;top:0;width:1080px;object-fit:cover}
.pita{position:absolute;left:0;top:0;width:1080px;height:160px;background:#fff}
.ghost{position:absolute;right:64px;width:414px;opacity:.42;filter:drop-shadow(0 0 1px #000)}
.kredit{position:absolute;right:0;background:#fff;color:#444;font-size:24px;padding:4px 64px 4px 16px}
.panel{position:absolute;left:0;right:0;bottom:0;background:var(--r);color:var(--c);border-top:12px solid var(--k)}
.foto .src{color:var(--c)}
"""

# Mengecilkan huruf sampai muat di kotaknya, supaya judul panjang tidak menimpa elemen lain.
JS = """
document.fonts.ready.then(()=>{document.querySelectorAll('[data-muat]').forEach(e=>{
 let s=parseFloat(getComputedStyle(e).fontSize);const t=+e.dataset.muat;
 while((e.scrollHeight>t||e.scrollWidth>e.clientWidth+1)&&s>20){s-=2;e.style.fontSize=s+'px'}
 e.dataset.muatkah=e.scrollHeight<=t&&e.scrollWidth<=e.clientWidth+1});
 // Hitung elemen yang saling menimpa supaya pengujian bisa menangkapnya.
 const k=s=>[...document.querySelectorAll(s)].map(e=>e.getBoundingClientRect());
 const kena=(a,b)=>a.left<b.right&&b.left<a.right&&a.top<b.bottom&&b.top<a.bottom;let n=0;
 k('.src').forEach(a=>k('[data-muat],.maskot').forEach(b=>n+=kena(a,b)));
 k('.wm').forEach(a=>k('[data-muat]').forEach(b=>n+=kena(a,b)));
 const m=k('[data-muat]');m.forEach((a,i)=>m.slice(i+1).forEach(b=>n+=kena(a,b)));
 document.body.dataset.tumpang=n});
"""


def _kotak(tag: str, teks: str, atas: int, tinggi: int, gaya: str = "") -> str:
    return f'<{tag} class="kotak" data-muat="{tinggi}" style="top:{atas}px;{gaya}">{escape(teks)}</{tag}>'


def _halaman(kelas: str, topik: str, isi: str, sumber: str) -> str:
    aset = ASET.as_uri()
    return (f'<!doctype html><html lang="id"><meta charset="utf-8"><style>{CSS.replace("ASET", aset)}</style>'
            f'<body class="{kelas}">{isi}<div class="tag">{escape(topik)}</div>'
            f'<img class="wm" src="{aset}/watermark.png"><div class="src">Sumber: {escape(sumber)}</div>'
            f'<script>{JS}</script></body></html>')


def _maskot(atas: int, tinggi: int) -> str:
    return f'<img class="maskot" style="top:{atas}px;height:{tinggi}px" src="{ASET.as_uri()}/maskot.png">'


def _foto(foto: Path, kredit: str, judul: str, teks: str) -> str:
    return (f'<div class="pita"></div><img class="ph" style="top:160px;height:690px" src="{foto.resolve().as_uri()}">'
            f'<img class="ghost" style="top:760px" src="{ASET.as_uri()}/watermark-foto.png">'
            f'<div class="kredit" style="top:842px">Foto: {escape(kredit)}</div>'
            f'<div class="panel" style="height:462px">{_kotak("h1", judul, 26, 215, "font-size:92px")}'
            f'{_kotak("div", teks, 246, 104)}</div>')


def susun(n: Naskah, sumber: str, foto: list[Path], kredit: str) -> list[str]:
    """HTML tiap slide. Foto hanya dipakai untuk berita produk."""
    foto = foto if n.topik in TOPIK_FOTO else []
    if foto:
        satu = _halaman("foto", n.topik, _foto(foto[0], kredit, n.judul, n.subjudul), sumber)
        tiga = _halaman("foto", n.topik, _foto(foto[-1], kredit, n.judul_penutup, n.isi_penutup), sumber)
    else:
        satu = _halaman("merah", n.topik, '<div class="lantai"></div>' + _maskot(590, 1290)
                        + _kotak("h1", n.judul, 170, 400) + _kotak("div", n.subjudul, 610, 330, "width:440px"), sumber)
        satu = satu.replace('class="src"', 'class="src" style="width:440px;color:var(--k)"')
        tiga = _halaman("merah", n.topik, _maskot(560, 1500) + _kotak("h1", n.judul_penutup, 170, 380)
                        + _kotak("div", n.isi_penutup, 610, 600, "width:440px"), sumber).replace('class="src"', 'class="src" style="width:440px"')
    jarak = 355 if len(n.poin) == 3 else 480
    baris = "".join(
        f'<div class="baris" style="top:{175 + i * jarak}px"><b data-muat="140">{escape(p.sorotan)}</b>'
        f'<div data-muat="160">{escape(p.keterangan)}</div></div>' for i, p in enumerate(n.poin[:3]))
    return [satu, _halaman("", n.topik, baris, sumber), tiga]


def cari_chrome() -> str:
    calon = [os.environ.get("CHROME_PATH"), shutil.which("google-chrome"), shutil.which("chromium"),
             r"C:\Program Files\Google\Chrome\Application\chrome.exe",
             r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"]
    for c in calon:
        if c and Path(c).exists():
            return c
    raise RuntimeError("Chrome tidak ditemukan. Isi CHROME_PATH dengan alamat programnya.")


def chrome(html: str, *opsi: str, kerja: Path) -> str:
    hal = kerja / "slide.html"
    hal.write_text(html, "utf-8")
    r = subprocess.run(
        [cari_chrome(), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
         f"--user-data-dir={kerja / 'profil'}", f"--window-size={LEBAR},{TINGGI}", "--virtual-time-budget=8000",
         *opsi, hal.as_uri()], capture_output=True, timeout=90)
    return r.stdout.decode("utf-8", "replace")


def render(n: Naskah, sumber: str, foto: list[Path], kredit: str, tujuan: Path) -> list[Path]:
    tujuan.mkdir(parents=True, exist_ok=True)
    hasil = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for i, html in enumerate(susun(n, sumber, foto, kredit), 1):
            sementara = Path(tmp) / f"slide-{i}.jpg"
            chrome(html, f"--screenshot={sementara}", kerja=Path(tmp))
            if not sementara.exists():
                raise RuntimeError(f"Chrome gagal membuat slide {i}.")
            hasil.append(Path(shutil.copy(sementara, tujuan / sementara.name)))
    return hasil
