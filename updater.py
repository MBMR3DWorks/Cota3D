"""
updater.py — GitHub Releases Auto-Updater for Cota3D (Windows, Linux, macOS).
Stdlib-only networking & SHA-256 verification + QThread workers (QtNetwork-free).
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import platform
import re
import shutil
import ssl
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
import zipfile
from typing import Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QThread, Signal

GITHUB_REPO = "MBMR3DWorks/Cota3D"
GITHUB_API_LATEST_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_RELEASES_URL = f"https://github.com/{GITHUB_REPO}/releases"
USER_AGENT = "Cota3D-Updater"


class UpdateCancelled(Exception):
    """Raised when an active update download is cancelled by the user."""


@dataclasses.dataclass
class ReleaseAsset:
    name: str
    download_url: str
    size: int
    digest_sha256: str = ""


@dataclasses.dataclass
class UpdateInfo:
    current_version: str
    latest_version: str
    tag_name: str
    release_name: str
    release_notes: str
    html_url: str
    published_at: str
    has_update: bool
    asset: Optional[ReleaseAsset]
    checksums_url: str
    install_mode: str


def parse_version(ver: str) -> Tuple[int, ...]:
    """Parse a semver-like string such as 'v1.3.0' or '1.3.1-beta' into an int tuple."""
    s = str(ver or "").strip()
    if s.lower().startswith("v"):
        s = s[1:].strip()
    # Strip pre-release / build suffixes (-rc1, +build)
    s = re.split(r"[-+]", s, maxsplit=1)[0].strip()
    parts: List[int] = []
    for tok in s.split("."):
        m = re.match(r"^(\d+)", tok.strip())
        if m:
            parts.append(int(m.group(1)))
    return tuple(parts) if parts else (0,)


def is_newer_version(latest: str, current: str) -> bool:
    """Return True when latest represents a strictly higher numeric version than current."""
    lt = parse_version(latest)
    ct = parse_version(current)
    n = max(len(lt), len(ct))
    lt_pad = lt + (0,) * (n - len(lt))
    ct_pad = ct + (0,) * (n - len(ct))
    return lt_pad > ct_pad


def _is_dir_writable(path: str) -> bool:
    if not path or not os.path.isdir(path):
        return False
    probe = os.path.join(path, f".cota3d_write_test_{os.getpid()}")
    try:
        with open(probe, "w", encoding="utf-8") as fh:
            fh.write("ok")
        os.remove(probe)
        return True
    except Exception:
        try:
            if os.path.exists(probe):
                os.remove(probe)
        except Exception:
            pass
        return False


def detect_install_mode(
    frozen: Optional[bool] = None,
    plat: Optional[str] = None,
    exe_dir: Optional[str] = None,
) -> str:
    """Detect how Cota3D is installed: win_installer, win_portable, linux_portable, macos_dmg, or manual."""
    is_frozen = getattr(sys, "frozen", False) if frozen is None else bool(frozen)
    sys_plat = (sys.platform if plat is None else plat).lower()
    if exe_dir is None:
        exe_dir = os.path.dirname(sys.executable) if is_frozen else os.path.dirname(os.path.abspath(__file__))

    if not is_frozen:
        return "manual"

    if sys_plat.startswith("win"):
        if os.path.isfile(os.path.join(exe_dir, "unins000.exe")):
            return "win_installer"
        return "win_portable" if _is_dir_writable(exe_dir) else "win_installer"

    if sys_plat.startswith("linux"):
        return "linux_portable" if _is_dir_writable(exe_dir) else "manual"

    if sys_plat == "darwin":
        return "macos_dmg"

    return "manual"


def select_release_asset(
    assets: List[ReleaseAsset],
    install_mode: str,
    plat: Optional[str] = None,
    machine: Optional[str] = None,
) -> Optional[ReleaseAsset]:
    """Choose the best matching release asset for the detected install mode & platform."""
    if not assets:
        return None

    sys_plat = (sys.platform if plat is None else plat).lower()
    arch = (platform.machine() if machine is None else machine).lower()

    def _find(pred: Callable[[str], bool]) -> Optional[ReleaseAsset]:
        for a in assets:
            if pred(a.name.lower()):
                return a
        return None

    if install_mode == "win_installer":
        return (
            _find(lambda n: n.endswith(".exe") and ("instalar" in n or "setup" in n))
            or _find(lambda n: n.endswith(".exe"))
        )

    if install_mode == "win_portable":
        return (
            _find(lambda n: n.endswith(".zip") and "portable" in n and "win" in n)
            or _find(lambda n: n.endswith(".exe") and ("instalar" in n or "setup" in n))
            or _find(lambda n: n.endswith(".exe"))
        )

    if install_mode == "linux_portable":
        return (
            _find(lambda n: n.endswith(".tar.gz") and "linux" in n)
            or _find(lambda n: n.endswith(".tar.gz"))
        )

    if install_mode == "macos_dmg":
        is_arm = ("arm64" in arch) or ("aarch64" in arch)
        if is_arm:
            return (
                _find(lambda n: n.endswith(".dmg") and "applesilicon" in n)
                or _find(lambda n: n.endswith(".dmg"))
            )
        return (
            _find(lambda n: n.endswith(".dmg") and "intel" in n)
            or _find(lambda n: n.endswith(".dmg"))
        )

    # "manual" fallback (running from source or read-only directory)
    if sys_plat.startswith("win"):
        return (
            _find(lambda n: n.endswith(".exe") and ("instalar" in n or "setup" in n))
            or _find(lambda n: n.endswith(".zip") and "portable" in n and "win" in n)
            or _find(lambda n: n.endswith(".exe"))
        )
    if sys_plat.startswith("linux"):
        return (
            _find(lambda n: n.endswith(".tar.gz") and "linux" in n)
            or _find(lambda n: n.endswith(".tar.gz"))
        )
    if sys_plat == "darwin":
        is_arm = ("arm64" in arch) or ("aarch64" in arch)
        if is_arm:
            return _find(lambda n: n.endswith(".dmg") and "applesilicon" in n) or _find(lambda n: n.endswith(".dmg"))
        return _find(lambda n: n.endswith(".dmg") and "intel" in n) or _find(lambda n: n.endswith(".dmg"))
    return None


def parse_sha256sums(text: str) -> Dict[str, str]:
    """Parse sha256sum-style text mapping lowercase filename basename -> 64-char hex digest."""
    out: Dict[str, str] = {}
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.match(r"^([0-9a-fA-F]{64})\s+[* ]?(.+)$", line)
        if not m:
            continue
        digest = m.group(1).lower()
        fname = os.path.basename(m.group(2).strip().replace("\\", "/")).lower()
        if fname:
            out[fname] = digest
    return out


def compute_file_sha256(path: str) -> str:
    """Compute SHA-256 hex digest of a file using 256 KB streaming chunks."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(262144)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def _find_ca_bundle(extra_candidates: Optional[List[str]] = None) -> Optional[str]:
    """Locate a readable CA certificate bundle across certifi and Linux/macOS/Windows paths."""
    try:
        import certifi  # type: ignore

        cafile = certifi.where()
        if cafile and os.path.isfile(cafile):
            return cafile
    except Exception:
        pass

    candidates: List[str] = []
    if extra_candidates:
        candidates.extend(extra_candidates)
    env_cert = (os.environ.get("SSL_CERT_FILE") or "").strip()
    if env_cert:
        candidates.append(env_cert)
    candidates.extend([
        "/etc/pki/tls/certs/ca-bundle.crt",               # Fedora / Bazzite / RHEL
        "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",  # Fedora Atomic / Bazzite
        "/etc/ssl/certs/ca-certificates.crt",             # Debian / Ubuntu / Arch
        "/etc/ssl/ca-bundle.pem",                         # openSUSE
        "/etc/ssl/cert.pem",                              # Alpine / macOS / FreeBSD
    ])
    for cand in candidates:
        if cand and os.path.isfile(cand):
            return cand
    return None


def _make_ssl_context() -> ssl.SSLContext:
    cafile = _find_ca_bundle()
    if cafile:
        try:
            return ssl.create_default_context(cafile=cafile)
        except Exception:
            pass
    return ssl.create_default_context()


def _format_http_error(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code == 403:
            return "GitHub alcanzó temporalmente el límite de consultas sin autenticar (HTTP 403). Probá en unos minutos."
        if exc.code == 404:
            return "No se encontraron releases publicados en el repositorio de GitHub (HTTP 404)."
        return f"Error del servidor GitHub (HTTP {exc.code})."
    if isinstance(exc, (urllib.error.URLError, TimeoutError, OSError)):
        reason = getattr(exc, "reason", exc)
        return f"No se pudo conectar con GitHub ({reason}). Verificá tu conexión a internet."
    return str(exc)


def fetch_latest_release(
    current_version: str,
    api_url: str = GITHUB_API_LATEST_URL,
    timeout: float = 10.0,
    frozen: Optional[bool] = None,
    plat: Optional[str] = None,
    machine: Optional[str] = None,
    exe_dir: Optional[str] = None,
) -> UpdateInfo:
    """Query GitHub Releases latest endpoint and return structured UpdateInfo."""
    req = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"{USER_AGENT}/{current_version}",
        },
    )
    ctx = _make_ssl_context()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            raw_bytes = resp.read()
    except Exception as exc:
        raise RuntimeError(_format_http_error(exc)) from exc

    try:
        data = json.loads(raw_bytes.decode("utf-8"))
    except Exception as exc:
        raise RuntimeError(f"Respuesta inválida desde GitHub Releases: {exc}") from exc

    tag_name = str(data.get("tag_name") or "").strip()
    latest_version = tag_name.lstrip("vV").strip() or str(data.get("name") or "").lstrip("vV").strip()
    release_name = str(data.get("name") or tag_name or f"v{latest_version}").strip()
    release_notes = str(data.get("body") or "").strip()
    html_url = str(data.get("html_url") or GITHUB_RELEASES_URL).strip()
    published_at = str(data.get("published_at") or "").strip()

    assets: List[ReleaseAsset] = []
    checksums_url = ""
    for item in data.get("assets") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        dl_url = str(item.get("browser_download_url") or "").strip()
        if not name or not dl_url:
            continue
        raw_digest = str(item.get("digest") or "").strip()
        if raw_digest.lower().startswith("sha256:"):
            raw_digest = raw_digest.split(":", 1)[1].strip().lower()
        else:
            raw_digest = ""
        if name.lower() == "sha256sums.txt":
            checksums_url = dl_url
            continue
        assets.append(
            ReleaseAsset(
                name=name,
                download_url=dl_url,
                size=int(item.get("size") or 0),
                digest_sha256=raw_digest,
            )
        )

    mode = detect_install_mode(frozen=frozen, plat=plat, exe_dir=exe_dir)
    selected = select_release_asset(assets, mode, plat=plat, machine=machine)
    has_upd = bool(latest_version) and is_newer_version(latest_version, current_version)

    return UpdateInfo(
        current_version=str(current_version),
        latest_version=latest_version,
        tag_name=tag_name,
        release_name=release_name,
        release_notes=release_notes,
        html_url=html_url,
        published_at=published_at,
        has_update=has_upd,
        asset=selected,
        checksums_url=checksums_url,
        install_mode=mode,
    )


def _fetch_text_url(url: str, current_version: str, timeout: float = 10.0) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": f"{USER_AGENT}/{current_version}"},
    )
    with urllib.request.urlopen(req, timeout=timeout, context=_make_ssl_context()) as resp:
        return resp.read().decode("utf-8", errors="replace")


def download_and_verify_asset(
    info: UpdateInfo,
    dest_dir: str,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
    timeout: float = 30.0,
) -> Tuple[str, str]:
    """Download info.asset into dest_dir, verify SHA-256 when available, and return (path, status)."""
    if info.asset is None:
        raise ValueError("No hay un paquete compatible disponible para este sistema operativo.")

    os.makedirs(dest_dir, exist_ok=True)
    safe_name = os.path.basename(info.asset.name)
    final_path = os.path.join(dest_dir, safe_name)
    part_path = os.path.join(dest_dir, safe_name + ".part")

    req = urllib.request.Request(
        info.asset.download_url,
        headers={"User-Agent": f"{USER_AGENT}/{info.current_version}"},
    )
    ctx = _make_ssl_context()
    downloaded = 0
    total = max(0, int(info.asset.size or 0))

    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            if total <= 0:
                try:
                    total = max(0, int(resp.headers.get("Content-Length") or 0))
                except Exception:
                    total = 0
            with open(part_path, "wb") as out_fh:
                while True:
                    if cancel_check and cancel_check():
                        raise UpdateCancelled("Descarga cancelada por el usuario.")
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    out_fh.write(chunk)
                    downloaded += len(chunk)
                    if progress_cb:
                        progress_cb(downloaded, total)
    except UpdateCancelled:
        if os.path.exists(part_path):
            try:
                os.remove(part_path)
            except Exception:
                pass
        raise
    except Exception as exc:
        if os.path.exists(part_path):
            try:
                os.remove(part_path)
            except Exception:
                pass
        raise RuntimeError(_format_http_error(exc)) from exc

    expected_sha = (info.asset.digest_sha256 or "").strip().lower()
    if not expected_sha and info.checksums_url:
        try:
            sums_txt = _fetch_text_url(info.checksums_url, info.current_version, timeout=min(15.0, timeout))
            sums_map = parse_sha256sums(sums_txt)
            expected_sha = sums_map.get(safe_name.lower(), "")
        except Exception:
            expected_sha = ""

    actual_sha = compute_file_sha256(part_path)
    if expected_sha and actual_sha != expected_sha:
        try:
            os.remove(part_path)
        except Exception:
            pass
        raise ValueError(
            "Error de integridad SHA-256: el archivo descargado no coincide con el checksum oficial."
        )

    os.replace(part_path, final_path)
    return final_path, ("verified" if expected_sha else "unverified")


def _ensure_within_dir(base_real: str, target_path: str) -> None:
    target_real = os.path.realpath(target_path)
    if os.path.commonpath([base_real, target_real]) != base_real:
        raise ValueError(f"Ruta peligrosa detectada dentro del paquete: {target_path}")


def _safe_extract_zip(zip_path: str, dest_dir: str) -> str:
    """Safely extract a zip archive preventing Zip Slip and return app root directory."""
    os.makedirs(dest_dir, exist_ok=True)
    base_real = os.path.realpath(dest_dir)
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            norm = info.filename.replace("\\", "/")
            if os.path.isabs(norm) or norm.startswith("/") or re.match(r"^[A-Za-z]:", norm):
                raise ValueError(f"Ruta absoluta no permitida en ZIP: {info.filename}")
            dest_target = os.path.join(base_real, *([p for p in norm.split("/") if p]))
            _ensure_within_dir(base_real, dest_target)
        zf.extractall(base_real)

    # Return folder containing Cota3D.exe (handles both flat and single Cota3D/ root)
    if os.path.isfile(os.path.join(base_real, "Cota3D.exe")):
        return base_real
    cota_sub = os.path.join(base_real, "Cota3D")
    if os.path.isdir(cota_sub) and os.path.isfile(os.path.join(cota_sub, "Cota3D.exe")):
        return cota_sub
    for entry in os.listdir(base_real):
        cand = os.path.join(base_real, entry)
        if os.path.isdir(cand) and os.path.isfile(os.path.join(cand, "Cota3D.exe")):
            return cand
    return base_real


def _safe_extract_tar_gz(tar_path: str, dest_dir: str) -> str:
    """Safely extract a .tar.gz archive preventing path/symlink traversal and return app root."""
    os.makedirs(dest_dir, exist_ok=True)
    base_real = os.path.realpath(dest_dir)
    with tarfile.open(tar_path, "r:gz") as tf:
        members = tf.getmembers()
        for m in members:
            norm = m.name.replace("\\", "/")
            if os.path.isabs(norm) or norm.startswith("/") or re.match(r"^[A-Za-z]:", norm):
                raise ValueError(f"Ruta absoluta no permitida en tar.gz: {m.name}")
            parts = [p for p in norm.split("/") if p]
            if ".." in parts:
                raise ValueError(f"Ruta de escape '..' no permitida en tar.gz: {m.name}")
            dest_target = os.path.join(base_real, *parts)
            _ensure_within_dir(base_real, dest_target)
            if m.issym() or m.islnk():
                link = m.linkname.replace("\\", "/")
                if os.path.isabs(link) or link.startswith("/"):
                    raise ValueError(f"Enlace simbólico absoluto no permitido: {m.name} -> {m.linkname}")
                link_parent = os.path.dirname(dest_target) if m.issym() else base_real
                _ensure_within_dir(base_real, os.path.join(link_parent, link))
        tf.extractall(base_real, members=members)

    if os.path.isfile(os.path.join(base_real, "Cota3D")):
        return base_real
    cota_sub = os.path.join(base_real, "Cota3D")
    if os.path.isdir(cota_sub) and os.path.isfile(os.path.join(cota_sub, "Cota3D")):
        return cota_sub
    for entry in os.listdir(base_real):
        cand = os.path.join(base_real, entry)
        if os.path.isdir(cand) and os.path.isfile(os.path.join(cand, "Cota3D")):
            return cand
    return base_real


def _open_path_in_os(path: str) -> None:
    if sys.platform.startswith("win"):
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def _ps_quote(val: str) -> str:
    """Return a single-quoted PowerShell string literal safe for special characters."""
    return "'" + str(val).replace("'", "''") + "'"


def _win_powershell_exe() -> str:
    ps = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    return ps if os.path.isfile(ps) else "powershell.exe"


def _spawn_hidden_powershell(script_path: str) -> None:
    """Launch a detached hidden PowerShell updater without conflicting console flags."""
    flags = (
        getattr(subprocess, "CREATE_NO_WINDOW", 0)
        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    )
    subprocess.Popen(
        [
            _win_powershell_exe(),
            "-NoProfile",
            "-NonInteractive",
            "-WindowStyle",
            "Hidden",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            script_path,
        ],
        creationflags=flags,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )


def prepare_and_launch_install(
    downloaded_path: str,
    install_mode: str,
    exe_path: Optional[str] = None,
    pid: Optional[int] = None,
    launch: bool = True,
) -> Tuple[bool, str, str]:
    """
    Prepare (and optionally spawn) the update installer / portable replacer.
    Returns (should_close_app, status_message, artifact_or_script_path).
    """
    target_exe = os.path.abspath(exe_path or sys.executable)
    app_dir = os.path.dirname(target_exe)
    cur_pid = int(os.getpid() if pid is None else pid)

    if install_mode == "win_installer":
        script_path = os.path.join(tempfile.gettempdir(), f"cota3d_apply_update_{cur_pid}.ps1")
        dl_abs = os.path.abspath(downloaded_path)
        ps_lines = [
            "$ErrorActionPreference = 'Continue'",
            f"$oldPid = {cur_pid}",
            f"$installer = {_ps_quote(dl_abs)}",
            f"$appExe = {_ps_quote(target_exe)}",
            f"$appDir = {_ps_quote(app_dir)}",
            "$logPath = Join-Path ([System.IO.Path]::GetTempPath()) 'cota3d_updater.log'",
            "function Write-UpdLog([string]$m) { try { Add-Content -LiteralPath $logPath -Value \"$(Get-Date -Format 's') $m\" -Encoding UTF8 } catch {} }",
            'Write-UpdLog "START win_installer pid=$oldPid installer=$installer"',
            "for ($i = 0; $i -lt 120; $i++) {",
            "    if (-not (Get-Process -Id $oldPid -ErrorAction SilentlyContinue)) { break }",
            "    Start-Sleep -Milliseconds 500",
            "}",
            "Start-Sleep -Milliseconds 600",
            "$rc = -1",
            "try {",
            "    $p = Start-Process -FilePath $installer -ArgumentList '/SILENT','/SP-','/SUPPRESSMSGBOXES','/NORESTART','/CLOSEAPPLICATIONS' -Wait -PassThru",
            "    $rc = if ($null -ne $p) { [int]$p.ExitCode } else { 0 }",
            '    Write-UpdLog "installer exit=$rc"',
            "} catch {",
            '    Write-UpdLog "installer error=$($_.Exception.Message)"',
            "}",
            "if (Test-Path -LiteralPath $appExe) {",
            "    try {",
            "        Start-Process -FilePath $appExe -WorkingDirectory $appDir | Out-Null",
            '        Write-UpdLog "relaunched $appExe"',
            "    } catch {",
            '        Write-UpdLog "relaunch error=$($_.Exception.Message)"',
            "    }",
            "}",
            "Remove-Item -LiteralPath $installer -Force -ErrorAction SilentlyContinue",
            "$dlParent = Split-Path -Parent $installer",
            "if ($dlParent -and (Split-Path -Leaf $dlParent) -like 'cota3d_upd_*') {",
            "    Remove-Item -LiteralPath $dlParent -Recurse -Force -ErrorAction SilentlyContinue",
            "}",
            "Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue",
            "",
        ]
        with open(script_path, "w", encoding="utf-8-sig", newline="\r\n") as fh:
            fh.write("\n".join(ps_lines))
        if launch:
            _spawn_hidden_powershell(script_path)
        return (
            True,
            "Cerrando Cota3D para ejecutar el instalador silencioso y reiniciar automáticamente...",
            script_path,
        )

    if install_mode == "win_portable":
        stage_dir = tempfile.mkdtemp(prefix="cota3d_stage_")
        staged_root = _safe_extract_zip(downloaded_path, stage_dir)
        script_path = os.path.join(tempfile.gettempdir(), f"cota3d_apply_update_{cur_pid}.ps1")
        dl_abs = os.path.abspath(downloaded_path)
        ps_lines = [
            "$ErrorActionPreference = 'Continue'",
            f"$oldPid = {cur_pid}",
            f"$stageRoot = {_ps_quote(staged_root)}",
            f"$stageBase = {_ps_quote(stage_dir)}",
            f"$appDir = {_ps_quote(app_dir)}",
            f"$appExe = {_ps_quote(target_exe)}",
            f"$archive = {_ps_quote(dl_abs)}",
            "$logPath = Join-Path ([System.IO.Path]::GetTempPath()) 'cota3d_updater.log'",
            "function Write-UpdLog([string]$m) { try { Add-Content -LiteralPath $logPath -Value \"$(Get-Date -Format 's') $m\" -Encoding UTF8 } catch {} }",
            'Write-UpdLog "START win_portable pid=$oldPid appDir=$appDir"',
            "for ($i = 0; $i -lt 120; $i++) {",
            "    if (-not (Get-Process -Id $oldPid -ErrorAction SilentlyContinue)) { break }",
            "    Start-Sleep -Milliseconds 500",
            "}",
            "Start-Sleep -Milliseconds 600",
            "try {",
            "    & robocopy $stageRoot $appDir /MIR /R:5 /W:1 /NFL /NDL /NJH /NJS /XD logs autosave /XF config.json *.cota3d | Out-Null",
            '    Write-UpdLog "robocopy exit=$LASTEXITCODE"',
            "} catch {",
            '    Write-UpdLog "robocopy error=$($_.Exception.Message)"',
            "}",
            "if (Test-Path -LiteralPath $appExe) {",
            "    try {",
            "        Start-Process -FilePath $appExe -WorkingDirectory $appDir | Out-Null",
            '        Write-UpdLog "relaunched $appExe"',
            "    } catch {",
            '        Write-UpdLog "relaunch error=$($_.Exception.Message)"',
            "    }",
            "}",
            "Remove-Item -LiteralPath $stageBase -Recurse -Force -ErrorAction SilentlyContinue",
            "Remove-Item -LiteralPath $archive -Force -ErrorAction SilentlyContinue",
            "$dlParent = Split-Path -Parent $archive",
            "if ($dlParent -and (Split-Path -Leaf $dlParent) -like 'cota3d_upd_*') {",
            "    Remove-Item -LiteralPath $dlParent -Recurse -Force -ErrorAction SilentlyContinue",
            "}",
            "Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue",
            "",
        ]
        with open(script_path, "w", encoding="utf-8-sig", newline="\r\n") as fh:
            fh.write("\n".join(ps_lines))
        if launch:
            _spawn_hidden_powershell(script_path)
        return (
            True,
            "Cerrando Cota3D para actualizar la carpeta portable (conservando tu config.json y planos)...",
            script_path,
        )

    if install_mode == "linux_portable":
        stage_dir = tempfile.mkdtemp(prefix="cota3d_stage_")
        staged_root = _safe_extract_tar_gz(downloaded_path, stage_dir)
        script_path = os.path.join(tempfile.gettempdir(), f"cota3d_apply_update_{cur_pid}.sh")
        dl_abs = os.path.abspath(downloaded_path)
        sh_lines = [
            "#!/bin/sh",
            f'OLD_PID="{cur_pid}"',
            f'STAGE_ROOT="{staged_root}"',
            f'STAGE_BASE="{stage_dir}"',
            f'APP_DIR="{app_dir}"',
            f'APP_EXE="{target_exe}"',
            f'ARCHIVE="{dl_abs}"',
            "TRIES=0",
            'while kill -0 "$OLD_PID" 2>/dev/null; do',
            "    TRIES=$((TRIES + 1))",
            '    if [ "$TRIES" -ge 150 ]; then break; fi',
            "    sleep 0.3",
            "done",
            'rm -rf "$APP_DIR/_internal" "$APP_DIR/Cota3D"',
            'cp -a "$STAGE_ROOT/." "$APP_DIR/"',
            'chmod +x "$APP_DIR/Cota3D" 2>/dev/null || true',
            'chmod +x "$APP_DIR/instalar_icono.sh" 2>/dev/null || true',
            'rm -rf "$STAGE_BASE" "$ARCHIVE"',
            'nohup "$APP_EXE" >/dev/null 2>&1 &',
            'rm -f "$0"',
            "",
        ]
        with open(script_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(sh_lines))
        try:
            os.chmod(script_path, os.stat(script_path).st_mode | stat.S_IXUSR | stat.S_IRUSR | stat.S_IWUSR)
        except Exception:
            pass
        if launch:
            subprocess.Popen(
                ["/bin/sh", script_path],
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
            )
        return (
            True,
            "Cerrando Cota3D para aplicar la actualización portable y reiniciar...",
            script_path,
        )

    if install_mode == "macos_dmg":
        if launch:
            _open_path_in_os(downloaded_path)
        return (
            False,
            "Instalador .dmg descargado y verificado. Se abrió el archivo para que arrastres Cota3D a la carpeta Aplicaciones.",
            downloaded_path,
        )

    # "manual"
    dl_dir = os.path.dirname(os.path.abspath(downloaded_path))
    if launch and os.path.isdir(dl_dir):
        try:
            _open_path_in_os(dl_dir)
        except Exception:
            pass
    return (
        False,
        f"Paquete descargado y verificado en:\n{downloaded_path}\n\n"
        "(Modo código fuente / carpeta sin permisos de escritura: instalalo o descomprimilo manualmente).",
        downloaded_path,
    )


class UpdateCheckWorker(QThread):
    """Background worker querying GitHub Releases without blocking UI."""

    result_ready = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        current_version: str,
        api_url: str = GITHUB_API_LATEST_URL,
        timeout: float = 10.0,
        parent=None,
    ):
        super().__init__(parent)
        self.current_version = current_version
        self.api_url = api_url
        self.timeout = timeout

    def run(self):
        try:
            info = fetch_latest_release(
                self.current_version,
                api_url=self.api_url,
                timeout=self.timeout,
            )
            self.result_ready.emit(info)
        except Exception as exc:
            self.failed.emit(str(exc))


class UpdateDownloadWorker(QThread):
    """Background worker downloading and SHA-256 verifying a release asset."""

    progress = Signal(int, int)
    finished_ok = Signal(str, str)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, info: UpdateInfo, dest_dir: str, timeout: float = 30.0, parent=None):
        super().__init__(parent)
        self.info = info
        self.dest_dir = dest_dir
        self.timeout = timeout
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def is_cancelled(self) -> bool:
        return self._cancelled

    def run(self):
        try:
            path, status = download_and_verify_asset(
                self.info,
                self.dest_dir,
                progress_cb=lambda cur, tot: self.progress.emit(int(cur), int(tot)),
                cancel_check=self.is_cancelled,
                timeout=self.timeout,
            )
            self.finished_ok.emit(path, status)
        except UpdateCancelled:
            self.cancelled.emit()
        except Exception as exc:
            self.failed.emit(str(exc))
