# linux-computer-use

Computer use for Linux desktops. It lets Codex, or any other MCP client, see your screen and use the mouse and keyboard.

It is an MCP server in Python. It needs no root and adds nothing to your compositor, except a small window extension on GNOME.

> [!WARNING]
> The agent works on your real desktop, with your open apps and logins. The limits below lower the risk but are not a sandbox. Stay at the computer while it works, and set up the stop key first.

## Desktops

| Desktop | State |
|---|---|
| Sway | Tested |
| X11 (Cinnamon, Xfce, MATE, i3 and others) | Tested with Openbox and Xfwm on a virtual screen |
| Hyprland with a Lua config | Tested on 0.57.2 |
| KDE Plasma on Wayland | Tested on 6.8, except for the last fixes to scrolling |
| GNOME on Wayland, 45 or newer | **Not tested yet.** The permission window and the extension load, input has not been tried |
| Other Wayland compositors | Not tested. It can look, but acts only with `without_fences` (see Settings) |

Reports are welcome, above all from GNOME.

## What it can do

| Tool | |
|---|---|
| `screenshot` | The whole screen, or a part in full detail. On Hyprland also a single window |
| `list_windows`, `focus_window`, `open_app` | Find, switch to and start apps |
| `click`, `move`, `drag`, `scroll` | Mouse |
| `type_text` | Text in any language |
| `press_key` | Keys and shortcuts inside apps |
| `wait` | Wait, then look again |

## Limits

- **You can stop it at any moment.** The stop key cuts it off, even in the middle of a word, and it stays stopped until you press the key again.
- It does nothing while the screen is locked. Where the desktop tells where the pointer is, it also waits while you move the mouse.
- It can look at terminals, password managers, permission dialogs and AI apps, but not click or type in them. They are recognised by the name of the program, so an unusual one can slip through.
- It cannot press shortcuts with Super or Ctrl+Alt, the usual run dialog keys, or shortcuts bound in Hyprland, Sway or i3.
- If the desktop does not say which windows are open, it can look but not act.

Screenshots go to the agent, and so to the company that runs its model. Close what you do not want to share.

## Install

You need Python 3.11 or newer. Run this inside your desktop session:

```bash
git clone https://github.com/EymenEfeEfe/linux-computer-use
cd linux-computer-use
./install.sh
```

The script finds out which desktop you have. If something is missing, it shows the command to install it on Arch, Debian, Ubuntu, Fedora or openSUSE. Then it adds the server to Codex as `computer` and tells you how to set the stop key.

Check it with `python3 -I server.py --check`, restart Codex, and ask it to take a screenshot.

**GNOME:** log out and in once after installing, so that the window extension loads. The stop key is set for you: Super+Shift+Escape.

**GNOME and KDE** ask for permission the first time. In the window of GNOME, turn on **Allow Remote Interaction**, then press Share. If you end the sharing from the desktop, that counts as a stop: press the stop key to allow it again.

For another MCP client, run `./install.sh build` and use this command: `python3 -I /path/to/linux-computer-use/server.py`

`./install.sh remove` takes it out again.

## Settings

Optional, in `~/.config/linux-computer-use/config.toml`:

```toml
# More programs it may only look at. Regular expressions for the name that list_windows shows.
look_only = ["thunderbird", "steam.*"]

# Desktop shortcuts it may press after all.
allow_keys = ["super+1", "super+2"]

# Act even if the desktop does not say which windows are open.
# Then nothing keeps the agent away from terminals and password windows.
without_fences = false
```

If this file has a mistake in it, the server refuses to act until you fix it.

## Good to know

- It works on the monitor in use. GNOME and KDE let you pick the monitor in the permission window.
- Typing goes to the focused window. If the focus moves while it types, it stops within 40 characters.
- `python3 -m unittest discover tests` runs the tests. They do not touch your desktop.

## License

GPL-3.0. The files in `protocols/` come from the wlroots and Wayland projects and keep their own MIT style license.

Not affiliated with OpenAI, GNOME, KDE or any other project named here.
