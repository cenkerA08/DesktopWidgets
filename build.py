"""Build and optionally release DesktopWidget with PyInstaller."""
from __future__ import annotations

import importlib.util
import json
import re
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from desktop_widgets.services.safe_io import sha256_file, write_sha256_file
from desktop_widgets.version import APP_NAME, COMPANY_NAME, FILE_DESCRIPTION, GITHUB_REPO, LEGAL_COPYRIGHT, PRODUCT_NAME, VERSION, bump_semver, parse_semver, write_version

PROJECT_DIR = Path(__file__).resolve().parent
DIST_DIR = PROJECT_DIR / "dist"
BUILD_DIR = PROJECT_DIR / "build"
SPEC_FILE = PROJECT_DIR / "DesktopWidget.spec"
VERSION_INFO_FILE = BUILD_DIR / "version_info.txt"
EXE_PATH = DIST_DIR / APP_NAME / f"{APP_NAME}.exe"
TIMESTAMP_URL = "http://timestamp.digicert.com"
NOTES_DIR = PROJECT_DIR / "release_notes"
DRAFT_NOTES = NOTES_DIR / "next.md"


def read_release_draft() -> tuple[str, str]:
    text = DRAFT_NOTES.read_text(encoding="utf-8")
    heading, _, body = text.partition("\n")
    match = re.fullmatch(r"# DesktopWidget (\d+\.\d+\.\d+)", heading.strip())
    if not match or not body.strip():
        raise ValueError("Release notes need '# DesktopWidget X.Y.Z' and a non-empty body.")
    return match.group(1), body.strip()


def prepare_release(part: str = "patch") -> Path:
    target = bump_semver(VERSION, part)
    if DRAFT_NOTES.exists():
        draft_version, _ = read_release_draft()
        print(f"Existing draft targets {draft_version}: {DRAFT_NOTES}")
        print("Your notes were kept. Edit or archive that draft before preparing another release.")
        return DRAFT_NOTES
    NOTES_DIR.mkdir(parents=True, exist_ok=True)
    DRAFT_NOTES.write_text(f"# DesktopWidget {target}\n\n"
                          "## Improvements\n\n- Describe your changes here.\n", encoding="utf-8")
    print(f"Installed/source version: {VERSION}\nNext {part} release: {target}\nEdit: {DRAFT_NOTES}")
    return DRAFT_NOTES


def _run(cmd: list[str], *, cwd: Path = PROJECT_DIR, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, check=check)


def clean() -> None:
    for path in (DIST_DIR, BUILD_DIR):
        if path.exists():
            shutil.rmtree(path)
    BUILD_DIR.mkdir(parents=True, exist_ok=True)


def find_tcl_tk() -> tuple[Path | None, Path | None]:
    try:
        import tkinter as tk

        root = tk.Tk()
        root.withdraw()
        tcl_dir = Path(root.tk.exprstring("$tcl_library"))
        tk_dir = Path(root.tk.exprstring("$tk_library"))
        root.destroy()
        return tcl_dir if tcl_dir.is_dir() else None, tk_dir if tk_dir.is_dir() else None
    except Exception:
        return None, None


def _version_tuple(version: str) -> tuple[int, int, int, int]:
    major, minor, patch = parse_semver(version)
    return major, minor, patch, 0


def write_version_info(version: str) -> Path:
    major, minor, patch, build = _version_tuple(version)
    text = f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=({major}, {minor}, {patch}, {build}),
    prodvers=({major}, {minor}, {patch}, {build}),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable(
        '040904B0',
        [
          StringStruct('CompanyName', '{COMPANY_NAME}'),
          StringStruct('FileDescription', '{FILE_DESCRIPTION}'),
          StringStruct('FileVersion', '{version}'),
          StringStruct('InternalName', '{APP_NAME}'),
          StringStruct('LegalCopyright', '{LEGAL_COPYRIGHT}'),
          StringStruct('OriginalFilename', '{APP_NAME}.exe'),
          StringStruct('ProductName', '{PRODUCT_NAME}'),
          StringStruct('ProductVersion', '{version}')
        ]
      )
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
    VERSION_INFO_FILE.parent.mkdir(parents=True, exist_ok=True)
    VERSION_INFO_FILE.write_text(text, encoding="utf-8")
    return VERSION_INFO_FILE


def write_release_notes(version: str) -> Path:
    """Bundle commit subjects since the last tag; no handwritten version table."""
    body = "Improvements and fixes in this release."
    try:
        tag = subprocess.run(['git', 'describe', '--tags', '--abbrev=0'],
                             cwd=PROJECT_DIR, capture_output=True, text=True)
        revision = [f'{tag.stdout.strip()}..HEAD'] if tag.returncode == 0 else []
        result = subprocess.run(['git', 'log', '--format=%s', '--no-merges', '-30', *revision],
                                cwd=PROJECT_DIR, capture_output=True, text=True, encoding='utf-8')
        if result.returncode == 0 and result.stdout.strip():
            body = '\n'.join('- ' + line for line in result.stdout.splitlines())
    except OSError:
        pass
    if DRAFT_NOTES.exists():
        draft_version, draft_body = read_release_draft()
        if draft_version == version:
            body = draft_body
    archived = NOTES_DIR / f'{version}.md'
    if archived.exists():
        body = archived.read_text(encoding='utf-8').partition('\n')[2].strip()
    path = BUILD_DIR / 'release_notes.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'version': version, 'body': body, 'history': notes_history()}),
                    encoding='utf-8')
    return path


def _version_key(version: str) -> tuple:
    try:
        return tuple(int(part) for part in version.split('.'))
    except ValueError:
        return ()


def notes_history(limit: int = 25) -> list:
    """Every archived release's notes (newest first), so someone who skipped an
    update still sees what it brought in "What's new"."""
    entries = []
    for note in NOTES_DIR.glob('*.md'):
        if note.stem == 'next' or not _version_key(note.stem):
            continue
        body = note.read_text(encoding='utf-8').partition(chr(10))[2].strip()
        if body:
            entries.append({'version': note.stem, 'body': body})
    entries.sort(key=lambda e: _version_key(e['version']), reverse=True)
    return entries[:limit]


def write_spec(tcl_dir: Path | None, tk_dir: Path | None, version: str) -> None:
    notes_path = write_release_notes(version)
    data_lines: list[str] = [f"        (r'{notes_path}', '.'),"]
    data_lines.append(f"        (r'{PROJECT_DIR / 'desktop_widgets' / 'assets'}', 'desktop_widgets/assets'),")
    if tcl_dir and tcl_dir.is_dir():
        data_lines.append(f"        (r'{tcl_dir}', '_tcl_data'),")
    if tk_dir and tk_dir.is_dir():
        data_lines.append(f"        (r'{tk_dir}', '_tk_data'),")

    hidden_lines = [
        "        'PIL', 'PIL.Image', 'PIL.ImageTk', 'PIL.ImageDraw',",
        "        'PIL.ImageFont', 'PIL.ImageFilter',",
        "        'psutil', 'win32gui', 'win32con', 'win32api',",
        "        'wmi', 'comtypes', 'pystray', 'tkinterdnd2',",
    ]
    if importlib.util.find_spec("winsdk"):
        hidden_lines.append("        'winsdk',")

    icon = PROJECT_DIR / "desktop_widgets" / "assets" / "icon.ico"
    icon_line = f"    icon=r'{icon}'," if icon.is_file() else "    icon=None,"
    version_info = write_version_info(version)
    datas = "\n".join(data_lines)
    hidden = "\n".join(hidden_lines)

    text = f"""# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

tk_datas, tk_binaries, tk_hiddenimports = collect_all('tkinter')
try:
    dnd_datas, dnd_binaries, dnd_hiddenimports = collect_all('tkinterdnd2')
except Exception:
    dnd_datas, dnd_binaries, dnd_hiddenimports = [], [], []

a = Analysis(
    [r'{PROJECT_DIR / "main.py"}'],
    pathex=[r'{PROJECT_DIR}'],
    binaries=tk_binaries + dnd_binaries,
    datas=tk_datas + dnd_datas + [
{datas}
    ],
    hiddenimports=tk_hiddenimports + dnd_hiddenimports + [
{hidden}
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=['matplotlib', 'numpy', 'scipy', 'pandas', 'pytest'],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='{APP_NAME}',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
{icon_line}
    version=r'{version_info}',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='{APP_NAME}',
)
"""
    SPEC_FILE.write_text(text, encoding="utf-8")
    print("Spec written")


def _find_signtool() -> Path | None:
    candidates: list[Path] = []
    for root_name in ("ProgramFiles(x86)", "ProgramFiles"):
        root = os.environ.get(root_name)
        if not root:
            continue
        kits = Path(root) / "Windows Kits" / "10" / "bin"
        if kits.is_dir():
            candidates.extend(sorted(kits.glob(r"*\x64\signtool.exe"), reverse=True))
            candidates.extend(sorted(kits.glob(r"*\x86\signtool.exe"), reverse=True))
    path_ext = ".exe" if os.name == "nt" else ""
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        candidate = Path(folder) / f"signtool{path_ext}"
        if candidate.is_file():
            candidates.append(candidate)
    return candidates[0] if candidates else None


def sign_executable(exe_path: Path) -> bool:
    certificate = os.environ.get("SIGN_CERTIFICATE")
    cert_password = os.environ.get("SIGN_CERTIFICATE_PASSWORD")
    thumbprint = os.environ.get("SIGN_CERTIFICATE_THUMBPRINT")

    if not certificate and not thumbprint:
        print("Signing not configured; leaving executable unsigned.")
        return False

    signtool = _find_signtool()
    if not signtool:
        raise RuntimeError("Signing was configured, but signtool.exe was not found.")

    cmd = [str(signtool), "sign", "/fd", "SHA256", "/td", "SHA256", "/tr", TIMESTAMP_URL]
    if thumbprint:
        cmd.extend(["/sha1", thumbprint])
    else:
        cert_path = Path(certificate)
        if not cert_path.is_file():
            raise RuntimeError("SIGN_CERTIFICATE does not point to a certificate file.")
        cmd.extend(["/f", str(cert_path)])
        if cert_password:
            cmd.extend(["/p", cert_password])
    cmd.append(str(exe_path))

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"signtool sign failed: {result.stderr or result.stdout}")

    verify = subprocess.run(
        [str(signtool), "verify", "/pa", "/v", str(exe_path)],
        capture_output=True,
        text=True,
    )
    if verify.returncode != 0:
        raise RuntimeError(f"signtool verify failed: {verify.stderr or verify.stdout}")
    return True


def build(version: str = VERSION) -> tuple[Path, bool, str]:
    print("Build")
    clean()
    tcl_dir, tk_dir = find_tcl_tk()
    write_spec(tcl_dir, tk_dir, version)
    _run([sys.executable, "-m", "PyInstaller", "--noconfirm", str(SPEC_FILE)])
    if not EXE_PATH.is_file():
        raise RuntimeError(f"Expected executable was not produced: {EXE_PATH}")
    signed = sign_executable(EXE_PATH)
    digest = sha256_file(EXE_PATH)
    checksum_file = write_sha256_file(EXE_PATH)
    print(f"Checksum written: {checksum_file}")
    print_summary(version, EXE_PATH, digest, signed)
    return EXE_PATH, signed, digest


def print_summary(version: str, executable: Path, digest: str, signed: bool) -> None:
    print()
    print("Build complete")
    print(f"Version: {version}")
    print(f"Executable: {executable}")
    print(f"SHA-256: {digest}")
    print(f"Signed: {'yes' if signed else 'no'}")


def make_zip(version: str) -> Path:
    zip_path = DIST_DIR / f"{APP_NAME}_v{version}.zip"
    app_dir = DIST_DIR / APP_NAME
    print(f"Zipping: {zip_path.name}")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for path in app_dir.rglob("*"):
            if path.is_file():
                z.write(path, path.relative_to(app_dir.parent))
    write_sha256_file(zip_path)
    print(f"Release ZIP SHA-256: {sha256_file(zip_path)}")
    return zip_path


def github_release(version: str, zip_path: Path) -> None:
    try:
        import requests
    except ImportError:
        raise RuntimeError("Install requests to upload releases.")

    token = os.environ.get("GITHUB_TOKEN", "")
    if not token:
        raise RuntimeError("Set GITHUB_TOKEN in your environment before releasing.")

    repo = GITHUB_REPO
    if not repo or repo.startswith("YOUR_"):
        raise RuntimeError("Set GITHUB_REPO in desktop_widgets/version.py first.")

    tag = f"v{version}"
    metadata = json.loads((BUILD_DIR / 'release_notes.json').read_text(encoding='utf-8'))
    if metadata.get('version') != version:
        raise ValueError('Bundled patch notes do not match the release version.')
    release_body = metadata['body']
    headers = {"Authorization": f"token {token}", "Accept": "application/vnd.github+json"}
    print(f"GitHub release {tag} -> {repo}")

    release_response = requests.post(
        f"https://api.github.com/repos/{repo}/releases",
        headers=headers,
        json={
            "tag_name": tag,
            "name": f"{APP_NAME} {tag}",
            "body": release_body,
            "draft": True,
            "prerelease": False,
            "generate_release_notes": False,
        },
        timeout=(8, 30),
    )
    if release_response.status_code not in (200, 201):
        # A failed asset upload may leave our draft behind; retry the same version.
        existing = requests.get(f"https://api.github.com/repos/{repo}/releases/tags/{tag}",
                                headers=headers, timeout=(8, 30))
        if existing.status_code != 200 or not existing.json().get("draft"):
            detail = release_response.text.strip()
            message = f"Could not create release {tag}: HTTP {release_response.status_code}"
            if detail:
                message += f" — {detail}"
            raise RuntimeError(message)
        release_response = existing

    upload_url = release_response.json()["upload_url"].split("{")[0]
    assets = [zip_path, zip_path.with_name("DesktopWidget.sha256")]
    cover = PROJECT_DIR / "desktop_widgets" / "assets" / "whats_new" / f"{version}.jpg"
    if cover.exists():                       # the update window of versions up to 1.1.15 shows it
        assets.append(Path(shutil.copy(cover, BUILD_DIR / "whats-new.jpg")))
    for asset in assets:
        for previous in release_response.json().get("assets", []):
            if previous.get("name") == asset.name:
                deleted = requests.delete(previous['url'], headers=headers, timeout=(8, 30))
                deleted.raise_for_status()
        content_type = {".zip": "application/zip", ".jpg": "image/jpeg"}.get(asset.suffix.lower(), "text/plain")
        with open(asset, "rb") as f:
            upload_response = requests.post(
                upload_url,
                headers={**headers, "Content-Type": content_type},
                params={"name": asset.name},
                data=f,
                timeout=(8, 120),
            )
        if upload_response.status_code in (200, 201):
            print(f"Uploaded {asset.name}")
        else:
            raise RuntimeError(f"Upload failed for {asset.name}: HTTP {upload_response.status_code}. "
                               "The release remains a draft; rerun the same release command to retry.")

    published = requests.patch(release_response.json()['url'], headers=headers,
                               json={'draft': False, 'body': release_body}, timeout=(8, 30))
    published.raise_for_status()

    print(f"https://github.com/{repo}/releases/tag/{tag}")


def _refuse_published_version(version: str) -> None:
    """Stop before building if GitHub already has this version published
    (e.g. version.py was not committed after an earlier release)."""
    import requests
    response = requests.get(f"https://api.github.com/repos/{GITHUB_REPO}/releases/tags/v{version}",
                            headers={"Authorization": f"token {os.environ['GITHUB_TOKEN']}",
                                     "Accept": "application/vnd.github+json"}, timeout=(8, 30))
    if response.status_code == 200 and not response.json().get("draft"):
        raise ValueError(f"v{version} is already published on GitHub. Set VERSION in "
                         f"desktop_widgets/version.py to {version} and retarget "
                         f"{DRAFT_NOTES.name} to the next version.")


def release(part: str = "patch") -> None:
    old_version = VERSION
    new_version = bump_semver(old_version, part)
    if not DRAFT_NOTES.exists():
        raise RuntimeError("Prepare your notes first: python build.py --prepare-release")
    draft_version, body = read_release_draft()
    if draft_version == old_version:
        new_version = old_version  # Retry an unfinished release without another bump.
    elif draft_version != new_version:
        raise ValueError(f"Notes target {draft_version}, but this command would release {new_version}. "
                         "Choose the matching --minor/--major option or correct the draft heading.")
    if 'Describe your changes here.' in body:
        raise ValueError(f"Replace the placeholder patch notes in {DRAFT_NOTES} before releasing.")
    if not os.environ.get('GITHUB_TOKEN'):
        raise RuntimeError("Set GITHUB_TOKEN in your environment before releasing.")
    if (NOTES_DIR / f'{new_version}.md').exists():
        raise ValueError(f"Release {new_version} already has archived notes. Prepare a new version.")
    _refuse_published_version(new_version)
    print(f"Bumping version {old_version} -> {new_version}")
    write_version(new_version)
    try:
        build(new_version)
    except Exception:
        write_version(old_version)
        raise
    zip_path = make_zip(new_version)
    github_release(new_version, zip_path)
    DRAFT_NOTES.replace(NOTES_DIR / f'{new_version}.md')
    print(f"Release workflow finished for {new_version}")


def _git(*args: str) -> str:
    result = subprocess.run(["git", *args], cwd=PROJECT_DIR, capture_output=True, text=True, encoding="utf-8")
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout.strip()


def ship(part: str = "patch") -> None:
    """Release from your PC with one command; GitHub Actions does the building.

    Checks the notes, bumps the version, archives the notes, commits, tags vX.Y.Z
    and pushes. The tag starts .github/workflows/release.yml, which runs the
    tests, builds the exe and publishes the GitHub release.
    """
    old_version = VERSION
    new_version = bump_semver(old_version, part)
    if not DRAFT_NOTES.exists():
        raise RuntimeError("Write your notes first: python build.py --prepare-release")
    draft_version, body = read_release_draft()
    if draft_version != new_version:
        raise ValueError(f"Notes target {draft_version}, but this command would release {new_version}. "
                         "Use --minor/--major or correct the heading in release_notes/next.md.")
    if 'Describe your changes here.' in body:
        raise ValueError(f"Replace the placeholder notes in {DRAFT_NOTES} first.")
    if (NOTES_DIR / f'{new_version}.md').exists():
        raise ValueError(f"Release {new_version} already has archived notes.")
    # Everything except the notes draft must be committed, so the tag builds what you tested.
    dirty = [line for line in _git("status", "--porcelain").splitlines()
             if not line.endswith("release_notes/next.md")]
    if dirty:
        raise RuntimeError("Commit or stash your changes first:\n" + "\n".join(dirty))
    if _git("ls-remote", "--tags", "origin", f"v{new_version}"):
        raise ValueError(f"v{new_version} already exists on GitHub.")
    print(f"Releasing {old_version} -> {new_version}")
    write_version(new_version)
    DRAFT_NOTES.replace(NOTES_DIR / f'{new_version}.md')
    _git("add", "desktop_widgets/version.py", "release_notes")
    _git("commit", "-m", f"Release {new_version}")
    _git("tag", "-a", f"v{new_version}", "-m", f"DesktopWidget {new_version}")
    _git("push", "origin", "HEAD")
    _git("push", "origin", f"v{new_version}")
    print(f"Pushed v{new_version}. GitHub is building it now:")
    print(f"https://github.com/{GITHUB_REPO}/actions")


def ci_release() -> None:
    """Run by GitHub Actions for a pushed vX.Y.Z tag: build, zip and publish."""
    tag = os.environ.get("GITHUB_REF_NAME", "")
    if tag != f"v{VERSION}":
        raise ValueError(f"Tag {tag!r} does not match version.py ({VERSION}).")
    if not (NOTES_DIR / f"{VERSION}.md").exists():
        raise ValueError(f"release_notes/{VERSION}.md is missing.")
    build(VERSION)
    write_release_notes(VERSION)
    github_release(VERSION, make_zip(VERSION))
    print(f"Published {tag}")


def _part_from_args(args: list[str]) -> str:
    if "--major" in args:
        return "major"
    if "--minor" in args:
        return "minor"
    return "patch"


if __name__ == "__main__":
    if "--prepare-release" in sys.argv:
        prepare_release(_part_from_args(sys.argv))
    elif "--ship" in sys.argv:
        ship(_part_from_args(sys.argv))
    elif "--ci-release" in sys.argv:
        ci_release()
    elif "--release" in sys.argv:          # old local build-and-upload path, still works
        release(_part_from_args(sys.argv))
    else:
        print(f"Building version {VERSION} (no release)")
        build(VERSION)
