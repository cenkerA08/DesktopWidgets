"""
updater.py — Finds a newer release on GitHub, downloads and installs it, then
restarts. When that happens is decided in updates.py.
Only active inside a PyInstaller frozen build.
"""
from __future__ import annotations
import os, sys, json, shutil, tempfile, subprocess
import urllib.request

from desktop_widgets.services.safe_io import parse_sha256_text, safe_extract_zip, verify_sha256

try:
    from desktop_widgets.version import VERSION, GITHUB_REPO, compare_versions
except ImportError:
    VERSION = "0.0.0"
    GITHUB_REPO = ""
    def compare_versions(left: str, right: str) -> int:
        return 0

API_URL     = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
TIMEOUT     = 8
UPDATE_FLAG = "--updated"


def _fetch_latest() -> dict:
    req = urllib.request.Request(API_URL, headers={"User-Agent": "DesktopWidget-Updater",
                                                   "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode())


def _find_zip(release: dict):
    for asset in release.get("assets", []):
        if asset.get("name", "").lower().endswith(".zip"):
            return asset["browser_download_url"], asset["name"]
    return None, None


def _find_checksum(release: dict, zip_name: str):
    wanted = {f"{zip_name}.sha256".lower(), "desktopwidget.sha256"}
    for asset in release.get("assets", []):
        name = asset.get("name", "")
        if name.lower() in wanted or name.lower().endswith(".sha256"):
            return asset.get("browser_download_url"), name
    return None, None


def _download(url: str, dest: str, progress=None) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "DesktopWidget-Updater"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as response, open(dest, "wb") as out:
        total = int(response.headers.get('Content-Length') or 0)
        received = 0
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)
            received += len(chunk)
            if progress:
                progress('Downloading update', received / total if total else None)
    if not os.path.isfile(dest) or os.path.getsize(dest) <= 0:
        raise RuntimeError("Downloaded update is empty.")


def _download_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "DesktopWidget-Updater"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as response:
        return response.read(64 * 1024).decode("utf-8", errors="replace")


def _extract_and_replace(zip_path: str, install_dir: str) -> list[str]:
    """
    Extract zip and copy files over current install.
    Returns list of files that need swapping after restart (locked exes).
    """
    SKIP     = {"data.json"}
    pending  = []   # files that couldn't be replaced (locked)

    tmp = tempfile.mkdtemp(prefix="dw_upd_")
    try:
        safe_extract_zip(zip_path, tmp)

        # Handle single top-level folder in zip
        entries = os.listdir(tmp)
        src_dir = tmp
        if len(entries) == 1 and os.path.isdir(os.path.join(tmp, entries[0])):
            src_dir = os.path.join(tmp, entries[0])

        for root, dirs, files in os.walk(src_dir):
            rel      = os.path.relpath(root, src_dir)
            dst_root = os.path.join(install_dir, rel) if rel != "." else install_dir
            os.makedirs(dst_root, exist_ok=True)

            for fname in files:
                if fname in SKIP:
                    continue
                src_f = os.path.join(root, fname)
                dst_f = os.path.join(dst_root, fname)
                try:
                    if os.path.isfile(dst_f):
                        os.replace(src_f, dst_f)
                    else:
                        shutil.copy2(src_f, dst_f)
                except PermissionError:
                    # File is locked (running exe) — stage it as .new
                    new_f = dst_f + ".new"
                    shutil.copy2(src_f, new_f)
                    pending.append((new_f, dst_f))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    return pending


def _write_swap_bat(install_dir: str, pending: list, exe_path: str) -> str:
    """Write a batch file that swaps .new files and restarts the exe."""
    bat = os.path.join(install_dir, "_dw_swap.bat")
    lines = ["@echo off", "setlocal enabledelayedexpansion", "timeout /t 2 /nobreak >nul"]
    for new_f, dst_f in pending:
        lines.append(f'move /y "{new_f}" "{dst_f}" >nul 2>&1')
    lines += [
        f'start "" "{exe_path}" {UPDATE_FLAG}',
        'del "%~f0"',
    ]
    with open(bat, "w") as f:
        f.write("\r\n".join(lines) + "\r\n")
    return bat


def log(message: str) -> None:
    try:
        print(f"[updater] {message}")
    except Exception:
        pass


def can_update() -> bool:
    """Only the installed app updates itself, not a copy that runs from source."""
    return bool(getattr(sys, "frozen", False) and GITHUB_REPO and not GITHUB_REPO.startswith("YOUR_"))


def just_updated() -> bool:
    return UPDATE_FLAG in sys.argv


def find_update() -> dict | None:
    """The newer release, or None. Reads its details only; raises when GitHub
    can't be reached."""
    release = _fetch_latest()
    if compare_versions(release.get("tag_name", ""), VERSION) <= 0:
        return None
    url, fname = _find_zip(release)
    if not url:
        return None      # still being uploaded
    if not _find_checksum(release, fname)[0]:
        log("Release has no SHA-256 checksum asset; refusing automatic update.")
        return None
    return release


def apply_update(release: dict, progress=None, restart=True):
    """Install an update only after the UI has obtained consent."""
    url, fname = _find_zip(release)
    checksum_url, _ = _find_checksum(release, fname or "")
    if not url or not checksum_url or not fname or os.path.basename(fname) != fname:
        return False

    install_dir = os.path.dirname(sys.executable)
    exe_path    = sys.executable

    with tempfile.TemporaryDirectory(prefix="dw_upd_") as staging:
        tmp_zip = os.path.join(staging, fname)
        try:
            if progress: progress('Preparing download', None)
            checksum_text = _download_text(checksum_url)
            expected_sha = parse_sha256_text(checksum_text, expected_filename=fname)
            if progress:
                _download(url, tmp_zip, progress)
                progress('Verifying download', None)
            else:
                _download(url, tmp_zip)
            actual_sha = verify_sha256(tmp_zip, expected_sha)
            log(f"Verified update SHA-256: {actual_sha}")
        except Exception as e:
            try:
                os.remove(tmp_zip)
            except Exception:
                pass
            log(f"Update verification failed: {e}")
            return False

        try:
            if progress: progress('Installing update', None)
            pending = _extract_and_replace(tmp_zip, install_dir)
        except Exception as e:
            log(f"Update extraction failed: {e}")
            return False

    try:
        from desktop_widgets.config import DATA_DIR
        from desktop_widgets.services.safe_io import atomic_write_json
        atomic_write_json(os.path.join(DATA_DIR, "release_notes.json"),
                          {"version": release["tag_name"].lstrip("v"),
                           "body": release.get("body") or ""})
    except Exception as exc:
        log(f"Could not save release notes: {exc}")

    if progress: progress('Ready to restart', 1.0)
    if not restart:
        return lambda: _restart(install_dir, pending, exe_path)
    _restart(install_dir, pending, exe_path)


def _restart(install_dir, pending, exe_path):
    if pending:
        # Some files were locked — use swap bat to finish after exit
        bat = _write_swap_bat(install_dir, pending, exe_path)
        subprocess.Popen(["cmd", "/c", bat],
                         creationflags=0x08000000, close_fds=True)
    else:
        # All files replaced — just restart
        subprocess.Popen([exe_path, UPDATE_FLAG], close_fds=True)

    sys.exit(0)
