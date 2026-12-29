"""GNOME, KDE Plasma and others: the desktop asks the user for permission, then hands over a video of the screen and takes input.

This is the official way for remote control (xdg-desktop-portal, RemoteDesktop with ScreenCast). While it is on, the desktop
shows that the screen is shared, and the user can end it there.
"""
import os
import secrets
import time

import gi

gi.require_version("Gst", "1.0")
gi.require_version("GstVideo", "1.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, Gio, GLib, Gst, GstVideo  # noqa: E402

from .base import BUTTONS, DATA, STOP, Desktop, Hands, Refused, View, keysym_named, keysym_of, stopped  # noqa: E402

BUS, PATH = "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop"
REMOTE, CAST = "org.freedesktop.portal.RemoteDesktop", "org.freedesktop.portal.ScreenCast"
TOKEN = os.path.join(DATA, "permission")  # lets the desktop remember the answer, if the user ticked that
PATIENCE = 90  # seconds to answer the permission window
MODIFIERS = {"ctrl": 29, "shift": 42, "alt": 56, "super": 125}  # evdev


def jpeg(pixels, scale):
    if scale < 1:
        pixels = pixels.scale_simple(max(1, round(pixels.get_width() * scale)), max(1, round(pixels.get_height() * scale)), GdkPixbuf.InterpType.BILINEAR)
    return bytes(pixels.save_to_bufferv("jpeg", ["quality"], ["82"])[1])


def turn(until, seconds):
    """Lets D-Bus messages in until something is true."""
    end = time.monotonic() + seconds
    while not until():
        if time.monotonic() > end:
            return False
        if not GLib.MainContext.default().iteration(False):
            time.sleep(.004)
    return True


class Portal(Hands, Desktop):
    name = "a desktop with portals"
    knows_windows = False

    def __init__(self):
        Hands.__init__(self)
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        except GLib.Error as e:
            raise Refused(f"No session bus: {e.message}")
        self.session = self.player = None

    # --- permission ------------------------------------------------------------------------------------------------------

    def call(self, interface, method, values, answer=None, fds=False):
        try:
            if fds:
                return self.bus.call_with_unix_fd_list_sync(BUS, PATH, interface, method, values, answer, 0, 10000, None, None)
            return self.bus.call_sync(BUS, PATH, interface, method, values, answer, 0, 10000, None)
        except GLib.Error as e:
            raise Refused(f"The desktop refused {method}: {Gio.DBusError.get_remote_error(e) or e.message}. "
                          "It needs xdg-desktop-portal with a backend that supports remote control.")

    def request(self, interface, method, kind, *values, options=None, seconds=20):
        """A portal answers later, through a signal on an object whose name we choose."""
        token = "lcu" + secrets.token_hex(6)
        path = f"{PATH}/request/{self.bus.get_unique_name()[1:].replace('.', '_')}/{token}"
        got = []
        heard = self.bus.signal_subscribe(BUS, "org.freedesktop.portal.Request", "Response", path, None, Gio.DBusSignalFlags.NONE,
                                          lambda *a: got.append(a[5].unpack()))
        try:
            self.call(interface, method, GLib.Variant(kind, (*values, {**(options or {}), "handle_token": GLib.Variant("s", token)})))
            if not turn(lambda: got or stopped(), seconds) or not got:
                raise Refused("The user did not answer the permission window. Tell them to look for it, then try again.")
        finally:
            self.bus.signal_unsubscribe(heard)
        code, results = got[0]
        if code:
            raise Refused("The user did not allow remote control of the screen. Do not ask again unless they want it.")
        return results

    def start(self):
        if self.session and self.player:
            return
        Gst.init(None)
        if not Gst.ElementFactory.find("pipewiresrc"):
            raise Refused("GStreamer has no PipeWire plugin. The user has to install gst-plugin-pipewire (gstreamer1.0-pipewire on Debian and Ubuntu).")
        mine = {"session_handle_token": GLib.Variant("s", "lcu" + secrets.token_hex(6))}
        session = self.request(REMOTE, "CreateSession", "(a{sv})", options=mine)["session_handle"]
        devices = {"types": GLib.Variant("u", 3), "persist_mode": GLib.Variant("u", 2)}  # keyboard and pointer
        try:
            with open(TOKEN) as f:
                devices["restore_token"] = GLib.Variant("s", f.read().strip())
        except OSError:
            pass
        self.request(REMOTE, "SelectDevices", "(oa{sv})", session, options=devices)
        self.request(CAST, "SelectSources", "(oa{sv})", session, options={"types": GLib.Variant("u", 1), "cursor_mode": GLib.Variant("u", self.cursor_mode())})
        given = self.request(REMOTE, "Start", "(osa{sv})", session, "", seconds=PATIENCE)
        if given.get("devices", 0) & 3 != 3 or not given.get("streams"):
            raise Refused("The user allowed only a part of it. The screen, the pointer and the keyboard are all needed.")
        if given.get("restore_token"):
            os.makedirs(DATA, exist_ok=True)
            with open(os.open(TOKEN, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
                f.write(given["restore_token"])
        self.node, stream = given["streams"][0]
        self.size, self.origin = stream.get("size"), stream.get("position", (0, 0))
        _, fds = self.call(CAST, "OpenPipeWireRemote", GLib.Variant("(oa{sv})", (session, {})), fds=True)
        self.session = session
        self.bus.signal_subscribe(BUS, "org.freedesktop.portal.Session", "Closed", session, None, Gio.DBusSignalFlags.NONE, self.closed)
        self.player = Gst.parse_launch(f"pipewiresrc fd={fds.get(0)} path={self.node} always-copy=true ! video/x-raw ! appsink name=sink max-buffers=1 drop=true sync=false")
        self.sink = self.player.get_by_name("sink")
        self.player.set_state(Gst.State.PLAYING)
        self.frame()

    def cursor_mode(self):
        known = self.bus.call_sync(BUS, PATH, "org.freedesktop.DBus.Properties", "Get", GLib.Variant("(ss)", (CAST, "AvailableCursorModes")), None, 0, 5000, None).unpack()[0]
        return 2 if known & 2 else 1  # with the pointer in the picture

    def closed(self, *_):
        """The user ended it from the desktop. That is a stop like any other."""
        self.end()
        open(STOP, "w").close()

    def end(self):
        if self.player:
            self.player.set_state(Gst.State.NULL)
        self.session = self.player = None

    def events(self):
        while GLib.MainContext.default().iteration(False):
            pass

    # --- picture ---------------------------------------------------------------------------------------------------------

    def frame(self):
        """The newest picture. The desktop sends one only when something changes, so the last one stays valid."""
        if not turn(lambda: self.player is None or self.sink.get_property("last-sample"), 8) or not self.player:
            error = self.player and self.player.get_bus().pop_filtered(Gst.MessageType.ERROR)
            self.end()
            raise Refused(f"The desktop sends no picture. {error.parse_error()[0].message if error else ''}")
        sample = self.sink.get_property("last-sample")
        done = GstVideo.video_convert_sample(sample, Gst.Caps.from_string("video/x-raw,format=RGB"), 5 * Gst.SECOND)
        shape, buffer = done.get_caps().get_structure(0), done.get_buffer()
        w, h = shape.get_int("width")[1], shape.get_int("height")[1]
        data = GLib.Bytes.new(buffer.extract_dup(0, buffer.get_size()))
        return GdkPixbuf.Pixbuf.new_from_bytes(data, GdkPixbuf.Colorspace.RGB, False, 8, w, h, buffer.get_size() // h)

    def view(self):
        self.events()
        self.start()
        if not self.size:
            whole = self.frame()
            self.size = whole.get_width(), whole.get_height()
        return View(*self.origin, *self.size)

    def picture(self, view, box, scale):
        whole = self.frame()
        k = whole.get_width() / view.w  # real pixels for each unit of the desktop
        x, y = max(0, round((box[0] - view.x) * k)), max(0, round((box[1] - view.y) * k))
        w, h = min(whole.get_width() - x, round(box[2] * k)), min(whole.get_height() - y, round(box[3] * k))
        return jpeg(whole.new_subpixbuf(x, y, max(1, w), max(1, h)), scale / k)

    # --- input -----------------------------------------------------------------------------------------------------------

    def send(self, method, kind, *values):
        self.bus.call(BUS, PATH, REMOTE, method, GLib.Variant(f"(oa{{sv}}{kind})", (self.session, {}, *values)), None, 0, 5000, None, None)

    def flush(self):
        self.events()
        self.bus.flush_sync()
        if not self.session:
            raise Refused("The permission ended.")

    def move_to(self, x, y):
        self.send("NotifyPointerMotionAbsolute", "udd", self.node, x - self.origin[0], y - self.origin[1])

    def button(self, button, down):
        self.send("NotifyPointerButton", "iu", BUTTONS[button], int(down))

    def wheel(self, right, down):
        self.send("NotifyPointerAxisDiscrete", "ui", 0 if down else 1, down or right)

    def find_key(self, name):
        return ("code", MODIFIERS[name]) if name in MODIFIERS else ("sym", keysym_named(name))

    def key(self, key, down):
        kind, number = key
        self.send("NotifyKeyboardKeycode" if kind == "code" else "NotifyKeyboardKeysym", "iu", number, int(down))

    def write(self, text):
        for char in text:
            self.tap(("sym", keysym_of(char)))

    def perform(self, steps):
        self.events()
        self.start()
        if self.session:
            Hands.perform(self, steps)
