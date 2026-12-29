#!/usr/bin/env bash
# Takes the computer back from the agent, or gives it back. Bind this to a key.
# While the file is there, nothing happens. It is looked for before every action and between any two key presses.
flag="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/linux-computer-use.stop"
say() {
    if [ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]; then hyprctl notify "$1" 5000 0 "$2"
    else notify-send -a "Computer use" "$2"; fi >/dev/null 2>&1 &  # may take long without a notification service
}
if [ -e "$flag" ]; then rm -f "$flag"; say 5 "The agent may continue"
else touch "$flag"; say 3 "Agent stopped. The same key lets it continue"; fi
exit 0
