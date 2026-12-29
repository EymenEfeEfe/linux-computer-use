#!/usr/bin/env bash
# install.sh            get ready for this desktop and add the server to Codex
# install.sh build      only get ready, for other MCP clients
# install.sh remove     take it out again
set -euo pipefail
dir=$(dirname "$(realpath "$0")")
data="${XDG_DATA_HOME:-$HOME/.local/share}"
out="$data/linux-computer-use"
name=computer
extension=linux-computer-use@EymenEfeEfe.github.io
keys=org.gnome.settings-daemon.plugins.media-keys
key=/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/linux-computer-use/

# Adds a text to a list in the settings of GNOME, or takes it out.
gnome_list() { # add|remove SCHEMA KEY TEXT
    python3 - "$1" "$4" "$(gsettings get "$2" "$3")" <<'EOF' | { read -r list; gsettings set "$2" "$3" "$list"; }
import ast, sys
what, text, now = sys.argv[1:]
items = [i for i in ast.literal_eval(now.removeprefix("@as ")) if i != text]
print(items + [text] if what == "add" else items or "@as []")
EOF
}

desktop=$(tr '[:upper:]' '[:lower:]' <<<"${XDG_CURRENT_DESKTOP:-}")
if [ -z "${WAYLAND_DISPLAY:-}" ]; then
    [ -n "${DISPLAY:-}" ] || { echo "Run this inside your graphical session." >&2; exit 1; }
    kind=x11
elif [ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]; then kind=hyprland
elif [ -n "${SWAYSOCK:-}" ]; then kind=sway
elif [[ $desktop == *gnome* ]]; then kind=gnome
elif [[ $desktop == *kde* ]]; then kind=kde
else kind=other; fi

if [ "${1:-}" = remove ]; then
    command -v codex >/dev/null && codex mcp remove "$name" || true
    if [ "$kind" = gnome ]; then
        gnome_list remove org.gnome.shell enabled-extensions "$extension"
        gnome_list remove $keys custom-keybindings "$key"
        rm -rf "${data:?}/gnome-shell/extensions/$extension"
    fi
    rm -f "$out/input" "$out/permission"
    rmdir "$out" 2>/dev/null || true
    echo "Removed. ~/.config/linux-computer-use is still there, and so is a key you bound yourself."
    exit
fi

# --- what this desktop needs ---------------------------------------------------------------------------------------------
missing=()
need() { command -v "$1" >/dev/null || missing+=("$1"); }
need_python() { python3 -c "$1" 2>/dev/null || missing+=("$2"); }
need python3
need gtk-launch
need_python 'import tomllib' "Python 3.11"
case $kind in
hyprland | sway | other)
    need cc; need pkg-config; need wayland-scanner; need grim
    pkg-config --exists wayland-client xkbcommon 2>/dev/null || missing+=("wayland-client and xkbcommon headers")
    pacman_="base-devel wayland libxkbcommon grim gtk3"
    apt_="build-essential pkg-config libwayland-dev libxkbcommon-dev grim libgtk-3-bin"
    dnf_="gcc pkgconf-pkg-config wayland-devel libxkbcommon-devel grim gtk3"
    zypper_="gcc pkgconf-pkg-config wayland-devel libxkbcommon-devel grim gtk3-tools" ;;
gnome | kde)
    need_python 'import gi
for n in ("Gst", "GstVideo"): gi.require_version(n, "1.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gst, GstVideo, GdkPixbuf
Gst.init(None)
assert Gst.ElementFactory.find("pipewiresrc") and Gst.ElementFactory.find("appsink")' "PyGObject with GStreamer and its PipeWire plugin"
    pacman_="python-gobject gst-plugins-base gst-plugin-pipewire gtk3"
    apt_="python3-gi gir1.2-gst-plugins-base-1.0 gir1.2-gdkpixbuf-2.0 gstreamer1.0-plugins-base gstreamer1.0-pipewire libgtk-3-bin"
    dnf_="python3-gobject gstreamer1-plugins-base pipewire-gstreamer gdk-pixbuf2 gtk3"
    zypper_="python3-gobject typelib-1_0-GstVideo-1_0 typelib-1_0-GdkPixbuf-2_0 gstreamer-plugins-base gstreamer-plugin-pipewire gtk3-tools" ;;
x11)
    need_python 'import gi, Xlib
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf' "PyGObject and python-xlib"
    pacman_="python-gobject python-xlib gtk3"
    apt_="python3-gi gir1.2-gdkpixbuf-2.0 python3-xlib libgtk-3-bin"
    dnf_="python3-gobject python3-xlib gdk-pixbuf2 gtk3"
    zypper_="python3-gobject typelib-1_0-GdkPixbuf-2_0 python3-python-xlib gtk3-tools" ;;
esac
if [ ${#missing[@]} -gt 0 ]; then
    { printf 'Missing: %s\n' "${missing[@]}"
      echo "Install it, then run this again:"
      if command -v pacman >/dev/null; then echo "  sudo pacman -S --needed $pacman_"
      elif command -v apt >/dev/null; then echo "  sudo apt install $apt_"
      elif command -v dnf >/dev/null; then echo "  sudo dnf install $dnf_"
      elif command -v zypper >/dev/null; then echo "  sudo zypper install $zypper_"
      else echo "  the packages your distribution has for these: $pacman_"; fi; } >&2
    exit 1
fi

# --- the parts -----------------------------------------------------------------------------------------------------------
mkdir -p "$out"
if [[ $kind == hyprland || $kind == sway || $kind == other ]]; then
    tmp=$(mktemp -d)
    trap 'rm -r "$tmp"' EXIT
    for p in kb:virtual-keyboard-unstable-v1 pt:wlr-virtual-pointer-unstable-v1 xo:xdg-output-unstable-v1; do
        wayland-scanner client-header "$dir/protocols/${p#*:}.xml" "$tmp/${p%%:*}.h"
        wayland-scanner private-code "$dir/protocols/${p#*:}.xml" "$tmp/${p%%:*}.c"
    done
    # shellcheck disable=SC2046
    cc -O2 -Wall -Wextra -I"$tmp" -o "$tmp/input" "$dir/input.c" "$tmp"/{kb,pt,xo}.c $(pkg-config --cflags --libs wayland-client xkbcommon)
    install -m 755 "$tmp/input" "$out/input"
fi
again=
if [ "$kind" = gnome ]; then
    mkdir -p "$data/gnome-shell/extensions/$extension"
    cp "$dir"/gnome-extension/* "$data/gnome-shell/extensions/$extension/"
    gnome_list add org.gnome.shell enabled-extensions "$extension"
    gsettings set "$keys.custom-keybinding:$key" name "Stop the AI agent"
    gsettings set "$keys.custom-keybinding:$key" command "$dir/toggle.sh"
    gsettings set "$keys.custom-keybinding:$key" binding "<Super><Shift>Escape"
    gnome_list add $keys custom-keybindings "$key"
    gnome-extensions info "$extension" 2>/dev/null | grep -qE "State: (ACTIVE|ENABLED)" || again=yes
fi
echo "Ready for: $kind"

if [ "${1:-}" != build ]; then
    if command -v codex >/dev/null; then
        codex mcp add "$name" -- "$(command -v python3)" -I "$dir/server.py"
        echo "Added to Codex. Restart Codex."
    else
        echo "Codex was not found. For another MCP client, the command is: python3 -I $dir/server.py"
    fi
fi

echo
case $kind in
gnome) echo "Super+Shift+Escape now stops the agent, and lets it continue."
       [ -z "$again" ] || echo "Log out and in once: only then does GNOME load the window extension, and without it the agent can look but not act." ;;
hyprland) echo "Now bind the stop key in ~/.config/hypr/hyprland.lua. Do this before you use it:"
          echo "  hl.bind(\"SUPER + Escape\", hl.dsp.exec_cmd(\"$dir/toggle.sh\"), { locked = true })" ;;
sway) echo "Now bind the stop key in ~/.config/sway/config. Do this before you use it:"
      echo "  bindsym Mod4+Escape exec $dir/toggle.sh" ;;
*) echo "Now bind the stop key. Do this before you use it: in the keyboard settings of your desktop, add a custom shortcut"
   echo "(Super+Escape, for example) for this command:"
   echo "  $dir/toggle.sh" ;;
esac
echo "Then try: python3 -I $dir/server.py --check"
