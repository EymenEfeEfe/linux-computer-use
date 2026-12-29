"""KDE Plasma on Wayland. KWin runs a small script for us that says which windows there are."""
import json
import os
import secrets
import tempfile

from gi.repository import Gio, GLib

from .base import Refused, Window
from .portal import Portal, turn

LIST = """
const shown = w => !w.minimized && (w.onAllDesktops || w.desktops.includes(workspace.currentDesktop));
callDBus(BUS, "/windows", "org.linux_computer_use", "Tell", JSON.stringify({
    cursor: [workspace.cursorPos.x, workspace.cursorPos.y],
    windows: workspace.stackingOrder.filter(w => w.managed !== false && !w.deleted).map(w => ({
        id: String(w.internalId), names: [w.resourceClass, w.resourceName, w.desktopFileName].map(String), title: w.caption,
        box: [w.frameGeometry.x, w.frameGeometry.y, w.frameGeometry.width, w.frameGeometry.height],
        place: w.desktops.map(d => d.name).join(", "), visible: shown(w), active: w.active,
        listed: w.normalWindow || w.dialog }))
}));"""
FOCUS = """
const w = workspace.stackingOrder.find(w => String(w.internalId) === ID);
if (w) {
    if (w.desktops.length && !w.desktops.includes(workspace.currentDesktop)) workspace.currentDesktop = w.desktops[0];
    w.minimized = false;
    workspace.activeWindow = w;
}
callDBus(BUS, "/windows", "org.linux_computer_use", "Tell", "{}");"""
INTERFACE = '<node><interface name="org.linux_computer_use"><method name="Tell"><arg type="s" direction="in"/></method></interface></node>'


class Kde(Portal):
    name = "KDE Plasma"
    knows_windows = True

    def __init__(self):
        super().__init__()
        self.told = None
        self.bus.register_object("/windows", Gio.DBusNodeInfo.new_for_xml(INTERFACE).interfaces[0], self.tell, None, None)

    def tell(self, bus, sender, path, interface, method, values, invocation):
        # Only KWin may say which windows there are.
        owner = bus.call_sync("org.freedesktop.DBus", "/", "org.freedesktop.DBus", "GetNameOwner", GLib.Variant("(s)", ("org.kde.KWin",)), None, 0, 2000, None).unpack()[0]
        if sender == owner:
            self.told = json.loads(values.unpack()[0])
        invocation.return_value(None)

    def kwin(self, path, interface, method, values=None):
        try:
            return self.bus.call_sync("org.kde.KWin", path, interface, method, values, None, 0, 5000, None).unpack()
        except GLib.Error as e:
            raise Refused(f"KWin refused {method}: {e.message}")

    def script(self, code, **values):
        self.told, name = None, "lcu" + secrets.token_hex(6)
        with tempfile.NamedTemporaryFile("w", suffix=".js", dir=os.environ.get("XDG_RUNTIME_DIR")) as f:
            f.write("".join(f"const {k} = {json.dumps(v)};\n" for k, v in {"BUS": self.bus.get_unique_name(), **values}.items()) + code)
            f.flush()
            number, = self.kwin("/Scripting", "org.kde.kwin.Scripting", "loadScript", GLib.Variant("(ss)", (f.name, name)))
            try:
                self.kwin(f"/Scripting/Script{number}", "org.kde.kwin.Script", "run")
                if not turn(lambda: self.told is not None, 5):
                    raise Refused("KWin did not say which windows there are.")
            finally:
                self.kwin("/Scripting", "org.kde.kwin.Scripting", "unloadScript", GLib.Variant("(s)", (name,)))
        return self.told

    def every(self):
        """Every window with what KWin says about it, the one on top first. Panels and the wallpaper are windows too."""
        return [(Window(w["id"], tuple(n for n in w["names"] if n) or ("unknown",), w["title"], w["place"] or "all desktops", tuple(w["box"]), w["visible"], w["listed"]), w)
                for w in reversed(self.script(LIST)["windows"])]

    def windows(self):
        return [w for w, _ in self.every()]

    def focused(self):
        return next((w for w, more in self.every() if more["active"]), None)

    def focus(self, window):
        self.script(FOCUS, ID=window.id)

    def wheel(self, right, down):
        # xdg-desktop-portal-kde (seen in 6.x) takes a step for a fifteenth of one, and turns NotifyPointerAxis the wrong way round
        self.send("NotifyPointerAxisDiscrete", "ui", 0 if down else 1, 15 * (down or right))

    def cursor(self):
        return self.script(LIST)["cursor"]
