#!/usr/bin/env bash
# install.sh            build the input helper and add the server to Codex
# install.sh build      only build
# install.sh remove     take it out of Codex and delete the helper
set -euo pipefail
dir=$(dirname "$(realpath "$0")")
out="${XDG_DATA_HOME:-$HOME/.local/share}/hypr-computer-use"
name=computer

if [ "${1:-}" = remove ]; then
    command -v codex >/dev/null && codex mcp remove "$name" || true
    rm -f "$out/input"
    rmdir "$out" 2>/dev/null || true
    echo "Removed. Your key binding and ~/.config/hypr-computer-use are still there."
    exit
fi

missing=()
for program in cc pkg-config wayland-scanner python3 grim hyprctl gtk-launch; do
    command -v "$program" >/dev/null || missing+=("$program")
done
if [ ${#missing[@]} -gt 0 ]; then echo "Install these first: ${missing[*]}" >&2; exit 1; fi
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "Python 3.11 or newer is needed" >&2; exit 1; }

tmp=$(mktemp -d)
trap 'rm -r "$tmp"' EXIT
for p in kb:virtual-keyboard-unstable-v1 pt:wlr-virtual-pointer-unstable-v1; do
    wayland-scanner client-header "$dir/protocols/${p#*:}.xml" "$tmp/${p%%:*}.h"
    wayland-scanner private-code "$dir/protocols/${p#*:}.xml" "$tmp/${p%%:*}.c"
done
mkdir -p "$out"
# shellcheck disable=SC2046
cc -O2 -Wall -Wextra -I"$tmp" -o "$tmp/input" "$dir/input.c" "$tmp/kb.c" "$tmp/pt.c" $(pkg-config --cflags --libs wayland-client xkbcommon)
install -m 755 "$tmp/input" "$out/input"
echo "Built $out/input"
[ "${1:-}" = build ] && exit

if command -v codex >/dev/null; then
    codex mcp add "$name" -- "$(command -v python3)" -I "$dir/server.py"
    echo "Added to Codex. Restart Codex."
else
    echo "Codex was not found. For another MCP client, the command is: python3 -I $dir/server.py"
fi
cat <<EOF

Now bind the stop key in ~/.config/hypr/hyprland.lua. Do this before you use it:
  hl.bind("SUPER + Escape", hl.dsp.exec_cmd("$dir/toggle.sh"), { locked = true })
EOF
