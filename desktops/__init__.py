"""Finds out which desktop this is."""
import os

from .base import RUN, Desktop, Refused, run

WANTED = ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE", "HYPRLAND_INSTANCE_SIGNATURE", "SWAYSOCK", "I3SOCK",
          "XDG_DATA_DIRS", "XDG_SESSION_ID")


def complete_environment():
    """Agents start servers with a bare environment. The programs of the session know the rest."""
    os.environ.setdefault("XDG_RUNTIME_DIR", RUN)
    os.environ.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path={RUN}/bus")
    if os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"):
        return
    best, when = {}, 0
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            started = os.stat(f"/proc/{pid}").st_ctime
            with open(f"/proc/{pid}/environ", "rb") as f:
                there = dict(e.split("=", 1) for e in f.read().decode(errors="replace").split("\0") if "=" in e)
        except OSError:
            continue
        # the oldest session is the real one, a nested one for tests is younger
        if there.get("XDG_CURRENT_DESKTOP") and (there.get("WAYLAND_DISPLAY") or there.get("DISPLAY")) and there.get("XDG_RUNTIME_DIR") == RUN:
            if not when or started < when:
                best, when = there, started
    if not best:
        raise Refused("There is no graphical session.")
    os.environ.update({k: best[k] for k in WANTED if k in best})


def find() -> Desktop:
    complete_environment()
    env = os.environ
    names = env.get("XDG_CURRENT_DESKTOP", "").lower().split(":")
    try:
        if env.get("WAYLAND_DISPLAY"):
            from . import wlroots
            if env.get("HYPRLAND_INSTANCE_SIGNATURE"):
                return wlroots.Hyprland()
            if env.get("SWAYSOCK") and run("swaymsg", "-t", "get_version").returncode == 0:
                return wlroots.Sway()
            if "gnome" in names:
                from .gnome import Gnome
                return Gnome()
            if "kde" in names:
                from .kde import Kde
                return Kde()
            if wlroots.usable():
                return wlroots.Wlroots()
            from .portal import Portal
            return Portal()
        from .x11 import X11
        return X11()
    except (ImportError, ValueError) as e:
        raise Refused(f"A Python package is missing: {e}. The README says which ones this desktop needs.")
