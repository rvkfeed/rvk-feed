"""Menaruh gambar di repositori GitHub publik lalu menerbitkannya ke Instagram."""
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

IG = "https://graph.instagram.com"
VERSI = "v27.0"
AKUN = "rvkfeed"


class GagalUnggah(Exception):
    pass


def panggil(metode: str, url: str, token: str, data: dict | None = None) -> dict:
    minta = urllib.request.Request(
        url, method=metode, data=json.dumps(data).encode() if data is not None else None,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json", "User-Agent": "rvkfeed"})
    try:
        with urllib.request.urlopen(minta, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        isi = e.read().decode("utf-8", "replace")
        try:
            j = json.loads(isi)
            pesan = j["error"]["message"] if "error" in j else j["message"]
        except (ValueError, KeyError, TypeError):
            pesan = isi[:200]
        raise GagalUnggah(f"{urllib.parse.urlparse(url).netloc} {e.code}: {pesan}") from None


def simpan_github(berkas: Path, jalur: str, repo: str, token: str, panggil=panggil) -> str:
    """Menyimpan berkas di repositori dan mengembalikan alamat publiknya."""
    url = f"https://api.github.com/repos/{repo}/contents/{jalur}"
    data = {"message": f"Simpan {jalur}", "content": base64.b64encode(berkas.read_bytes()).decode()}
    try:
        data["sha"] = panggil("GET", url, token)["sha"]
    except GagalUnggah as e:
        if " 404:" not in str(e):
            raise
    alamat = panggil("PUT", url, token, data)["content"]["download_url"]
    if "token=" in alamat:
        raise GagalUnggah("Repositori GitHub harus publik supaya Instagram bisa mengambil gambarnya.")
    return alamat


def terbitkan(gambar: list[str], caption: str, token: str, panggil=panggil, tidur=time.sleep) -> str:
    dasar = f"{IG}/{VERSI}"
    saya = panggil("GET", f"{dasar}/me?fields=user_id,username", token)
    if saya["username"] != AKUN:
        raise GagalUnggah(f"Token ini milik @{saya['username']}, bukan @{AKUN}. Tidak ada yang diunggah.")
    media = f"{dasar}/{saya['user_id']}/media"

    def tunggu(wadah: str) -> str:
        for _ in range(30):
            status = panggil("GET", f"{dasar}/{wadah}?fields=status_code", token)["status_code"]
            if status == "FINISHED":
                return wadah
            if status in ("ERROR", "EXPIRED"):
                raise GagalUnggah(f"Instagram gagal memproses gambar ({status}).")
            tidur(4)
        raise GagalUnggah("Instagram terlalu lama memproses gambar.")

    anak = [tunggu(panggil("POST", media, token, {"image_url": g, "is_carousel_item": True})["id"]) for g in gambar]
    induk = tunggu(panggil("POST", media, token, {
        "media_type": "CAROUSEL", "children": ",".join(anak), "caption": caption, "is_ai_generated": True})["id"])
    try:
        return panggil("POST", f"{media}_publish", token, {"creation_id": induk})["id"]
    except OSError as e:  # sambungan putus: bisa jadi sudah terbit, jadi jangan diulang
        raise GagalUnggah(f"Sambungan putus saat menerbitkan. Cek akunnya, mungkin sudah terbit. ({e})") from e


def unggah_draf(folder: Path, riwayat: Path, env=os.environ, simpan=simpan_github, terbit=terbitkan) -> str:
    kurang = [k for k in ("GITHUB_REPOSITORY", "GITHUB_TOKEN", "IG_TOKEN") if not env.get(k)]
    if kurang:
        raise GagalUnggah("Belum diatur: " + ", ".join(kurang))
    repo, gh = env["GITHUB_REPOSITORY"], env["GITHUB_TOKEN"]
    # Riwayat disimpan lebih dulu: lebih baik satu berita terlewat daripada terbit dua kali.
    simpan(riwayat, "draf/riwayat.json", repo, gh)
    alamat = [simpan(folder / f"slide-{i}.jpg", f"gambar/{folder.name}/slide-{i}.jpg", repo, gh) for i in (1, 2, 3)]
    return terbit(alamat, (folder / "caption.txt").read_text("utf-8").strip(), env["IG_TOKEN"])


if __name__ == "__main__":  # perbarui token; hasilnya langsung disalurkan ke "gh secret set"
    q = urllib.parse.urlencode({"grant_type": "ig_refresh_token", "access_token": os.environ["IG_TOKEN"]})
    try:
        baru = panggil("GET", f"{IG}/refresh_access_token?{q}", os.environ["IG_TOKEN"])["access_token"]
    except (GagalUnggah, OSError) as e:
        sys.exit(f"Token gagal diperbarui: {e}")
    sys.stdout.write(baru)
