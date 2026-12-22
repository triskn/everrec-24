"""Shared Mac connection settings. Use an existing, verified OpenSSH alias."""

import os
import re
from pathlib import Path

HOME = Path.home() / "Library" / "Application Support" / "EverRec24"
HOST = HOME / "pocket"
ROOT = '"$HOME/.local/share/everrec24"'
IDENTITY = 'test "$(cat .identity)" = everrec-24-v1'
OPTIONS = [
    "/usr/bin/ssh",
    "-o",
    "BatchMode=yes",
    "-o",
    "StrictHostKeyChecking=yes",
    "-o",
    "ClearAllForwardings=yes",
    "-o",
    "ForwardAgent=no",
    "-o",
    "ForwardX11=no",
    "-o",
    "ConnectTimeout=8",
    "-o",
    "ServerAliveInterval=12",
    "-o",
    "ServerAliveCountMax=2",
]


def connection(alias, tty=False):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,120}", alias):
        raise ValueError("Use a plain SSH alias from ~/.ssh/config, such as pocket.")
    return [*OPTIONS, "-t" if tty else "-T", alias]


def private_home():
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    if HOME.is_symlink() or HOME.stat().st_uid != os.getuid() or HOME.stat().st_mode & 0o077:
        raise ValueError("EverRec24 preferences need a private directory owned by this user.")
    return HOME


def paired():
    if not HOST.exists():
        return None
    private_home()
    if HOST.is_symlink() or HOST.stat().st_uid != os.getuid() or HOST.stat().st_mode & 0o077:
        raise ValueError("Unsafe Pocket alias file")
    value = HOST.read_text().strip()
    connection(value)
    return value


def connect(tty=False):
    alias = paired()
    if alias is None:
        raise ConnectionError("No Pocket paired. Run python3 everrec.py setup pocket first.")
    return connection(alias, tty)
