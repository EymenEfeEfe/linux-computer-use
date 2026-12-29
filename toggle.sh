#!/usr/bin/env bash
# Takes the computer back from the agent, or gives it back. Bind this to a key. server.py looks for the file before every action.
flag="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/hypr-computer-use.stop"
input="${XDG_DATA_HOME:-$HOME/.local/share}/hypr-computer-use/input"
if [ -e "$flag" ]; then
    rm -f "$flag"
    hyprctl notify 5 3000 0 "The agent may continue" >/dev/null
else
    touch "$flag"
    # whatever it is doing right now; it lets go of all keys and buttons first
    for pid in $(pgrep -x input -u "$(id -u)"); do
        [ "$(readlink "/proc/$pid/exe")" = "$(realpath "$input")" ] && kill "$pid"
    done
    hyprctl notify 3 5000 0 "Agent stopped. Same shortcut to let it continue" >/dev/null
fi
