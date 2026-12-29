"""Hyprland, Sway and other compositors that let programs take pictures with grim and send input through Wayland protocols."""
import json
import os

from .base import DATA, STOP, Desktop, Refused, View, Window, bindings, run, shortcut, stopped

HELPER = os.path.join(DATA, "input")  # input.c


def ask(*command):
    done = run(*command)
    try:
        return json.loads(done.stdout)
    except ValueError:
        raise Refused(f"{' '.join(command[:3])} gave no answer: {done.stderr.decode(errors='replace').strip()[:200]}")


def usable():
    """Does this compositor offer what the helper needs?"""
    return os.path.exists(HELPER) and run(HELPER).returncode == 0


class Wlroots(Desktop):
    name = "a wlroots compositor"
    knows_windows = False

    def monitors(self):
        """All of them as (view, focused)."""
        done = run(HELPER, "outputs", text=True)
        found = [line.split(" ", 4) for line in done.stdout.splitlines()]
        return [(View(*map(int, o[:4]), o[4]), i == 0) for i, o in enumerate(found)]

    def view(self):
        monitors = self.monitors()
        if not monitors:
            raise Refused("No monitor is on.")
        return next((v for v, focused in monitors if focused), monitors[0][0])

    def picture(self, view, box, scale):
        x, y, w, h = map(round, box)
        done = run("grim", "-t", "jpeg", "-q", "82", "-g", f"{x},{y} {max(1, w)}x{max(1, h)}", "-s", f"{scale:.6f}", "-")
        if done.returncode or not done.stdout:
            raise Refused(f"No picture: {done.stderr.decode(errors='replace').strip()[:200]}")
        return done.stdout

    def perform(self, steps):
        views = [v for v, _ in self.monitors()]
        left, top = min(v.x for v in views), min(v.y for v in views)
        wide, high = max(v.x + v.w for v in views) - left, max(v.y + v.h for v in views) - top
        words = []
        for what, *more in steps:
            if what == "move":
                words += ["m", round(more[0] - left), round(more[1] - top), round(wide), round(high)]
            else:
                words += [{"down": "p", "up": "r", "wheel": "w", "rest": "s", "key": "k", "text": "t"}[what], *more]
        done = run(HELPER, *map(str, words), seconds=60, text=True, env=dict(os.environ, STOP_FILE=STOP))
        if done.returncode and not stopped():
            raise Refused(f"Input failed: {done.stderr.strip()[:200]}")


class Sway(Wlroots):
    name = "Sway"
    knows_windows = True

    def monitors(self):
        return [(View(*(o["rect"][k] for k in ("x", "y", "width", "height")), o["name"]), o["focused"])
                for o in ask("swaymsg", "-r", "-t", "get_outputs") if o["active"]]

    def tree(self):
        """Every window as (window, focused), the one on top first."""
        found = []

        def walk(node, place, floating):
            if node["type"] == "workspace":
                place = node["name"]
            here = node.get("app_id") or node.get("window_properties")
            if here:
                x11 = node.get("window_properties") or {}
                r, bar = node["rect"], node.get("deco_rect", {}).get("height", 0)
                names = tuple(n for n in (node.get("app_id"), x11.get("class"), x11.get("instance")) if n)
                window = Window(str(node["id"]), names or ("unknown",), node.get("name") or "", f"workspace {place}",
                                (r["x"], r["y"] - bar, r["width"], r["height"] + bar), bool(node.get("visible")))
                found.append(((not node.get("fullscreen_mode"), not floating, len(found)), window, node["focused"]))
            order = {n: i for i, n in enumerate(node.get("focus", []))}
            for kind in ("floating_nodes", "nodes"):
                for child in sorted(node.get(kind, []), key=lambda n: order.get(n["id"], 0)):
                    walk(child, place, floating or kind == "floating_nodes")

        walk(ask("swaymsg", "-r", "-t", "get_tree"), "", False)
        return [(w, focused) for _, w, focused in sorted(found, key=lambda f: f[0])]

    def windows(self):
        return [w for w, _ in self.tree()]

    def focused(self):
        return next((w for w, focused in self.tree() if focused), None)

    def focus(self, window):
        run("swaymsg", f"[con_id={int(window.id)}] focus")

    def shortcuts(self):
        return bindings(ask("swaymsg", "-r", "-t", "get_config").get("config", ""))


class Hyprland(Wlroots):
    name = "Hyprland"
    knows_windows = True

    def ask(self, what):
        return ask("hyprctl", "-j", what)

    def dispatch(self, what):
        done = run("hyprctl", "dispatch", what, text=True)
        if done.stdout.strip() != "ok":
            raise Refused(f"Hyprland refused: {(done.stdout + done.stderr).strip()[:200]}")

    def monitors(self):
        found = []
        for m in self.ask("monitors"):
            if m.get("disabled"):
                continue
            wide, high = (m["height"], m["width"]) if m.get("transform", 0) % 2 else (m["width"], m["height"])
            found.append((View(m["x"], m["y"], round(wide / m["scale"]), round(high / m["scale"]), m["name"]), m["focused"]))
        return found

    def locked(self):
        return bool(self.ask("locked").get("locked"))

    def clients(self):
        shown = set()
        for m in self.ask("monitors"):
            shown |= {m["activeWorkspace"]["name"], m["specialWorkspace"].get("name")}
        found = [c for c in self.ask("clients") if c["mapped"] and not c["hidden"]]
        # special workspaces lie above the others
        found.sort(key=lambda c: (not c["workspace"]["name"].startswith("special"), not c["fullscreen"], not c["floating"], c["focusHistoryID"]))
        return [(self.window(c, c["workspace"]["name"] in shown), c) for c in found]

    def window(self, c, visible=True):
        bar = 0 if c["fullscreen"] else 30  # plugins draw title bars there
        names = tuple(dict.fromkeys(n for n in (c["class"], c["initialClass"]) if n)) or ("unknown",)
        return Window(c["address"], names, c["title"], f"workspace {c['workspace']['name']}",
                      (c["at"][0], c["at"][1] - bar, c["size"][0], c["size"][1] + bar), visible)

    def windows(self):
        return [w for w, _ in self.clients()]

    def focused(self):
        c = self.ask("activewindow")
        return self.window(c) if c.get("address") else None

    def focus(self, window):
        self.dispatch(f'hl.dsp.focus({{ window = "address:{window.id}" }})')

    def picture_of(self, window):
        for w, c in self.clients():
            if w.id == window.id and c.get("monitor", -1) >= 0 and c.get("stableId"):
                done = run("grim", "-t", "jpeg", "-q", "82", "-T", c["stableId"], "-")
                if done.stdout and not done.returncode:
                    return done.stdout
        return super().picture_of(window)

    def shortcuts(self):
        names = {1: "shift", 4: "ctrl", 8: "alt", 64: "super"}
        return {shortcut("+".join([*(n for bit, n in names.items() if b["modmask"] & bit), b["key"]])) for b in self.ask("binds") if b["key"]}

    def cursor(self):
        return run("hyprctl", "cursorpos").stdout

    def launch(self, app):
        self.dispatch(f'hl.dsp.exec_cmd("gtk-launch {app}")')

    def notify(self, text):
        run("hyprctl", "notify", "0", "6000", "rgb(ff9f0a)", text)

