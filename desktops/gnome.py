"""GNOME on Wayland. GNOME tells nobody which windows there are, so our own small extension (gnome-extension/) does."""
import json

from gi.repository import GLib

from .base import Refused, Window
from .portal import Portal

NAME, OBJECT, INTERFACE = "org.gnome.Shell", "/org/linux_computer_use", "org.linux_computer_use"


class Gnome(Portal):
    name = "GNOME"

    def __init__(self):
        super().__init__()
        self.pointer = None

    def extension(self, method, values=None):
        return self.bus.call_sync(NAME, OBJECT, INTERFACE, method, values, None, 0, 3000, None).unpack()[0]

    @property
    def knows_windows(self):
        try:
            self.extension("Look")
            return True
        except GLib.Error:
            return False

    def told(self):
        try:
            return json.loads(self.extension("Look"))
        except GLib.Error:
            return {"windows": [], "modal": False, "cursor": None}

    def every(self):
        return [(Window(str(w["id"]), tuple(dict.fromkeys(n for n in w["names"] if n)) or ("unknown",), w["title"] or "", w["place"], tuple(w["box"]), w["visible"]), w["active"])
                for w in reversed(self.told()["windows"])]

    def windows(self):
        return [w for w, _ in self.every()]

    def focused(self):
        return next((w for w, active in self.every() if active), None)

    def modal(self):
        return self.told()["modal"]

    def focus(self, window):
        try:
            self.extension("Focus", GLib.Variant("(u)", (int(window.id),)))
        except GLib.Error:
            raise Refused("The window extension for GNOME is not on. See the README.")

    def cursor(self):
        return self.told()["cursor"]
