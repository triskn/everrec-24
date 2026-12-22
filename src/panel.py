"""Visible local control for the managed microphone. Closing during capture pauses it."""

import sys
import time
from pathlib import Path

import gi

sys.path.insert(0, str(Path(__file__).resolve().parent))
import privacy
from live import STATE, atom, control, fresh, peek, window

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

ok, _ = Gtk.init_check(None)
if not ok:
    raise SystemExit(1)
w = Gtk.Window(title="EverRec 24 · Recording controls")
w.set_keep_above(True)
w.set_accept_focus(False)
w.set_resizable(False)
box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
box.set_border_width(15)
w.add(box)
badge = Gtk.Label()
info = Gtk.Label()
action = Gtk.Button()
for el in (badge, info, action):
    box.pack_start(el, False, False, 0)


def update():
    mode, t = window()
    r = peek("input")
    p = r.get("phase") if fresh(r) else "fault"
    if mode == "armed":
        title, col = {
            "listening": ("Microphone on", "#a65c00"),
            "recording": ("Recording", "#c02515"),
            "fault": ("Check input", "#c02515"),
        }.get(p, ("Starting", "#956011"))
    elif mode == "paused":
        title, col = ("Paused" if p in ("closed", "paused") else "Stopping", "#146447")
    else:
        title, col = ("Off", "#146447")
    badge.set_markup(f'<span size="large" weight="bold" foreground="{col}">● {title}</span>')
    limited = mode == "paused" and privacy.permitted() < 3
    info.set_text(
        ("Outside schedule · " if limited else "EverRec 24 · Until ")
        + peek("lease").get("until_local", "")[5:19].replace("T", " ")
    )
    action.set_label("Pause" if mode == "armed" else "Resume from Mac")
    action.set_sensitive(mode == "armed")
    if mode == "armed" and not w.get_visible():
        w.show_all()
    if mode not in ("armed", "paused") or t <= 0:
        w.hide()
    atom(
        STATE / "display.json",
        dict(time=time.time(), mode=mode, visible=w.get_visible() and w.get_mapped()),
    )
    if mode == "expired":
        w.hide()
    return True


def click(*args):
    mode, _ = window()
    if mode == "armed":
        control("pause")
    update()


def close(*args):
    control("pause")
    w.hide()
    update()
    return True


action.connect("clicked", click)
w.connect("delete-event", close)
GLib.timeout_add(650, update)
update()
Gtk.main()
