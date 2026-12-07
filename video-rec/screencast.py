#!/usr/bin/env python3
"""Record the screen through GNOME Shell's Screencast D-Bus API.

GNOME stops a screencast as soon as the D-Bus caller goes away, so this
process stays alive while recording. SIGTERM or SIGINT stops it cleanly.

    screencast.py OUTPUT.mp4 [FRAMERATE]
"""
import signal
import sys

from gi.repository import Gio, GLib

out = sys.argv[1]
fps = int(sys.argv[2]) if len(sys.argv) > 2 else 30
bus = Gio.bus_get_sync(Gio.BusType.SESSION)


def call(method, args, reply):
    return bus.call_sync("org.gnome.Shell.Screencast", "/org/gnome/Shell/Screencast",
                         "org.gnome.Shell.Screencast", method, args,
                         GLib.VariantType(reply), Gio.DBusCallFlags.NONE, -1, None)


# GNOME appends its own extension: pass the name without ".mp4".
base = out[:-4] if out.endswith(".mp4") else out
opts = {"framerate": GLib.Variant("i", fps), "draw-cursor": GLib.Variant("b", True)}
ok, path = call("Screencast", GLib.Variant("(sa{sv})", (base, opts)), "(bs)").unpack()
if not ok:
    sys.exit("screencast refused by GNOME Shell")
print(path, flush=True)

loop = GLib.MainLoop()


def stop(*_):
    call("StopScreencast", None, "(b)")
    loop.quit()
    return GLib.SOURCE_REMOVE


signal.signal(signal.SIGTERM, lambda *_: GLib.idle_add(stop))
signal.signal(signal.SIGINT, lambda *_: GLib.idle_add(stop))
loop.run()
