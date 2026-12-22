"""Verify the built-in microphone without opening it."""

import os
import subprocess

from core import APP, check

SRC = (APP / "source-name").read_text().strip()


def source_ready():
    def pactl(*cmd):
        return subprocess.check_output(
            ["pactl", *cmd], timeout=5, text=True, env=dict(os.environ, LC_ALL="C")
        )

    src = [r.split() for r in pactl("list", "short", "sources").splitlines() if r.split()[1] == SRC]
    check(
        len(src) == 1
        and src[0][-1] != "RUNNING"
        and not pactl("list", "short", "source-outputs").strip(),
        "audio_busy",
    )
    check(pactl("get-source-mute", SRC).strip().endswith("no"), "muted")
