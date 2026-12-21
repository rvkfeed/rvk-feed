"""Mengubah naskah menjadi 3 slide JPEG lewat Chrome tanpa jendela."""
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from html import escape as escape_html
from pathlib import Path

from rvk.penulis import Naskah

ASET = Path(__file__).resolve().parent / "templat"
LEBAR, TINGGI = 1080, 1350


@dataclass(frozen=True)
class Foto:
    berkas: Path
    x: int = 50  # titik penting, dalam persen, supaya tidak terpotong
    y: int = 50
    utuh: bool = False

CSS = """
@font-face{font-family:Judul;src:url('ASET/Anton-Regular.ttf')}
@font-face{font-family:Isi;src:url('ASET/Barlow-SemiBold.ttf')}
:root{--r:#b3201f;--c:#f7eee4;--k:#0e0d0d}
*{box-sizing:border-box;margin:0;padding:0}
body{width:1080px;height:1350px;overflow:hidden;position:relative;font:600 40px/1.3 Isi;color:var(--k);background:var(--c)}
body.merah{background:var(--r);color:var(--c)}body.foto{background:var(--k)}
h1{font:400 112px/1.16 Judul;text-transform:uppercase;overflow-wrap:break-word}
.kotak{position:absolute;left:64px;width:952px;overflow:hidden}
.tag{position:absolute;left:64px;top:68px;font-size:42px}
.wm{position:absolute;right:56px;top:52px;width:138px}
.src{position:absolute;left:64px;bottom:52px;font-size:28px}
.lantai{position:absolute;left:0;right:0;bottom:0;height:330px;background:var(--c);border-top:10px solid var(--k)}
.maskot{position:absolute;left:520px}
.baris{position:absolute;left:64px;width:952px;border-top:8px solid var(--k);padding-top:14px}
.baris b{display:block;font:400 112px/1.22 Judul;color:var(--r);white-space:nowrap}
.bidang{position:absolute;left:0;width:1080px;overflow:hidden;background:#fff}
.bidang img{position:absolute;inset:0;width:100%;height:100%}
.bidang .buram{object-fit:cover;filter:blur(36px);transform:scale(1.15)}
.dasar{position:absolute;inset:0;width:1080px;height:1350px;object-fit:cover;filter:blur(30px) brightness(.45);transform:scale(1.1)}
.ghost{position:absolute;right:64px;width:300px;opacity:.42;filter:drop-shadow(0 0 1px #000)}
.panel{position:absolute;left:0;right:0;bottom:0;background:var(--r);color:var(--c);border-top:12px solid var(--k)}
.pita{border-bottom:12px solid var(--k)}
.melayang{position:absolute;top:930px;left:64px;width:936px;transform:translateY(-50%);background:var(--r);color:var(--c);padding:30px 40px 36px;box-shadow:16px 16px 0 var(--k)}
.melayang h1{font-size:92px;margin-bottom:14px}
.foto .tag{top:56px;background:var(--r);color:var(--c);font-size:36px;line-height:1;padding:12px 18px 14px;box-shadow:8px 8px 0 var(--k)}
.foto .src{top:140px;bottom:auto;background:rgba(14,13,13,.72);color:var(--c);font-size:22px;line-height:1;padding:8px 12px;text-transform:uppercase}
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


def escape(teks: str) -> str:
    # Penyambung kata tak terlihat, supaya skor seperti 2-3 tidak terpenggal di ujung baris.
    return escape_html(re.sub(r"(?<=\d)([-\u2013])(?=\d)", "\u2060\\1\u2060", teks))


def _kotak(tag: str, teks: str, atas: int, tinggi: int, gaya: str = "") -> str:
    return f'<{tag} class="kotak" data-muat="{tinggi}" style="top:{atas}px;{gaya}">{escape(teks)}</{tag}>'


def _halaman(kelas: str, topik: str, isi: str, sumber: str) -> str:
    aset = ASET.as_uri()
    return (f'<!doctype html><html lang="id"><meta charset="utf-8"><style>{CSS.replace("ASET", aset)}</style>'
            f'<body class="{kelas}">{isi}<div class="tag">{escape(topik)}</div>'
            f'<img class="wm" src="{aset}/watermark.png"><div class="src">Courtesy of {escape(sumber)}</div>'
            f'<script>{JS}</script></body></html>')


def _maskot(atas: int, tinggi: int) -> str:
    return f'<img class="maskot" style="top:{atas}px;height:{tinggi}px" src="{ASET.as_uri()}/maskot.png">'


def _bidang(f: Foto, atas: int, tinggi: int) -> str:
    """Satu foto selebar slide. Foto yang tidak boleh dipotong tampil utuh di atas salinan buramnya."""
    url = f.berkas.resolve().as_uri()
    buram = f'<img class="buram" src="{url}">' if f.utuh else ""
    return (f'<div class="bidang" style="top:{atas}px;height:{tinggi}px">{buram}'
            f'<img style="object-fit:{"contain" if f.utuh else "cover"};object-position:{f.x}% {f.y}%" src="{url}"></div>')


def _hantu(atas: int) -> str:
    return f'<img class="ghost" style="top:{atas}px" src="{ASET.as_uri()}/watermark-foto.png">'


def _bawah(f: Foto, judul: str, teks: str, tinggi: int = 462) -> str:
    """Foto besar dengan panel merah penuh di bawah. Panel lebih tinggi menyisakan tempat untuk teks panjang."""
    atas = TINGGI - tinggi
    return (_bidang(f, 0, atas + 12) + _hantu(atas - 88) + f'<div class="panel" style="height:{tinggi}px">{_kotak("h1", judul, 34, 250, "font-size:92px")}'
            f'{_kotak("div", teks, 304, tinggi - 358)}</div>')


def _tengah(foto: list[Foto], judul: str, teks: str) -> str:
    """Pita merah di antara dua foto, atau kotak merah melayang di tepi bawah satu foto."""
    if len(foto) > 1:
        return (_bidang(foto[0], 0, 490) + _bidang(foto[1], 860, 490) + _hantu(1250)
                + f'<div class="panel pita" style="top:478px;height:394px">{_kotak("h1", judul, 28, 200, "font-size:84px")}'
                f'{_kotak("div", teks, 242, 104)}</div>')
    return (f'<img class="dasar" src="{foto[0].berkas.resolve().as_uri()}">' + _bidang(foto[0], 0, 880) + _hantu(1250)
            + f'<div class="melayang"><h1 data-muat="250">{escape(judul)}</h1><div data-muat="104">{escape(teks)}</div></div>')


def susun(n: Naskah, sumber: str, foto: list[Foto], tata: str = "bawah") -> list[str]:
    """HTML tiap slide. `tata` menentukan letak kotak judul di sampul: "bawah" atau "tengah"."""
    if foto:
        dipakai = foto[:2] if tata == "tengah" else foto[:1]
        isi = _tengah(dipakai, n.judul, n.subjudul) if tata == "tengah" else _bawah(foto[0], n.judul, n.subjudul)
        satu = _halaman("foto", n.topik, isi, sumber)
    else:
        dipakai = []
        satu = _halaman("merah", n.topik, '<div class="lantai"></div>' + _maskot(590, 1290)
                        + _kotak("h1", n.judul, 170, 400) + _kotak("div", n.subjudul, 610, 330, "width:440px"), sumber)
        satu = satu.replace('class="src"', 'class="src" style="width:440px;color:var(--k)"')
    sisa = foto[len(dipakai):]
    if sisa:
        tiga = _halaman("foto", n.topik, _bawah(sisa[0], n.judul_penutup, n.isi_penutup, 580), sumber)
    else:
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


def render(n: Naskah, sumber: str, foto: list[Foto], tata: str, tujuan: Path) -> list[Path]:
    tujuan.mkdir(parents=True, exist_ok=True)
    hasil = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for i, html in enumerate(susun(n, sumber, foto, tata), 1):
            sementara = Path(tmp) / f"slide-{i}.jpg"
            chrome(html, f"--screenshot={sementara}", kerja=Path(tmp))
            if not sementara.exists():
                raise RuntimeError(f"Chrome gagal membuat slide {i}.")
            hasil.append(Path(shutil.copy(sementara, tujuan / sementara.name)))
    return hasil
