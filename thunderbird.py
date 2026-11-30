"""Open a mail in Thunderbird.

Primary: show the original message via its Message-ID (`thunderbird.exe mid:<id>`,
supported since Thunderbird 91). Thunderbird must already have synced the folder.
Fallback: open a copy (.eml) that was fetched read-only with BODY.PEEK.
"""
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

from config import app_dir

# Printable ASCII without space, quotes, angle brackets and backslash; RFC 5322 line limit
MSGID_RE = re.compile(r'^[!#-;=?-\[\]-~]{3,998}$')
COPY_DIR_NAME = "kopien"


def clean_message_id(raw: str):
    """'<abc@host>' -> 'abc@host', or None if missing or suspicious."""
    mid = (raw or "").strip()
    if mid.startswith("<") and mid.endswith(">"):
        mid = mid[1:-1]
    return mid if "@" in mid and MSGID_RE.match(mid) else None


def find_thunderbird(configured: str = ""):
    """Path to thunderbird.exe: setting, registry, then the usual install folders."""
    if configured:
        return configured if Path(configured).is_file() else None
    if sys.platform != "win32":
        return None
    import winreg
    keys = [
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\thunderbird.exe"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\thunderbird.exe"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths\thunderbird.exe"),
    ]
    for hive, sub in keys:
        try:
            with winreg.OpenKey(hive, sub) as k:
                path = (winreg.QueryValue(k, None) or "").strip().strip('"')
            if path and Path(path).is_file():
                return path
        except OSError:
            continue
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if not base:
            continue
        for sub in (r"Mozilla Thunderbird\thunderbird.exe", r"Programs\Mozilla Thunderbird\thunderbird.exe"):
            p = Path(base) / sub
            if p.is_file():
                return str(p)
    return None


def is_running(tb_exe: str) -> bool:
    """True if Thunderbird is already running. Unknown -> True (open directly, as before)."""
    if sys.platform != "win32":
        return True
    image = Path(tb_exe).name
    try:
        out = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {image}", "/NH", "/FO", "CSV"],
            capture_output=True, text=True, errors="replace", timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return True
    return image.lower() in out.lower()


def start(tb_exe: str) -> None:
    """Start Thunderbird without a message (cold start)."""
    _launch([tb_exe])


def _launch(args: list) -> None:
    # argument list, no shell: header content cannot inject commands
    subprocess.Popen(args, close_fds=True)


def mid_url(message_id: str) -> str:
    mid = clean_message_id(message_id)
    if not mid:
        raise ValueError("Diese Nachricht hat keine gültige Kennung.")
    # RFC 2392: mid: URLs are percent-encoded
    return "mid:" + quote(mid, safe="@.-_+=!$~*'&,;:()")


def open_original(tb_exe: str, message_id: str) -> None:
    _launch([tb_exe, mid_url(message_id)])


def cleanup_copies() -> None:
    """Delete old .eml copies (they may carry phishing attachments)."""
    d = app_dir() / COPY_DIR_NAME
    if not d.is_dir():
        return
    for f in d.glob("*.eml"):
        try:
            f.unlink()
        except OSError:
            pass  # still open in Thunderbird; removed next time


def open_copy(tb_exe, raw: bytes, name_hint: str) -> Path:
    """Write the raw message to a .eml file and open it in Thunderbird (or the default app)."""
    d = app_dir() / COPY_DIR_NAME
    d.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", name_hint)[:60].strip("_") or "nachricht"
    path = d / f"{safe}.eml"
    path.write_bytes(raw)
    if tb_exe:
        _launch([tb_exe, str(path)])
    else:
        os.startfile(str(path))  # Windows only: default .eml handler
    return path
