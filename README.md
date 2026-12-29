# hypr-computer-use

Computer use for Hyprland. It lets Codex, or any other MCP client, see your screen and use the mouse and keyboard.

It is an MCP server in one Python file, with a small C helper for input. It uses `grim` for pictures and Wayland's virtual pointer and keyboard protocols for input. It loads nothing into Hyprland and needs no root.

> [!WARNING]
> The agent works on your real desktop, with your open apps and logins. The limits below lower the risk but are not a sandbox. Stay at the computer while it works, and bind the stop key first.

## What it can do

| Tool | |
|---|---|
| `screenshot` | The whole screen, one window, or a part in full detail |
| `list_windows`, `focus_window`, `open_app` | Find, switch to and start apps |
| `click`, `move`, `drag`, `scroll` | Mouse |
| `type_text` | Any language, whatever your keyboard layout is |
| `press_key` | Keys and shortcuts inside apps |
| `wait` | Wait, then look again |

## Limits

- **You can stop it at any moment.** The stop key cuts it off, even in the middle of a word, and it stays stopped until you press the key again.
- It does nothing while the screen is locked, or while you are moving the mouse.
- It can look at terminals, password managers, permission dialogs and AI apps, but not click or type in them. They are recognised by window class, so an app with an unusual class can slip through.
- It cannot press shortcuts that Hyprland uses, or any shortcut with Super.
- Hyprland shows a notification when it starts working.

Screenshots go to the agent, and so to the company that runs its model. Close what you do not want to share.

## Install

You need Hyprland with a Lua config (tested on 0.57.2 with Arch Linux), Python 3.11 or newer, and a C compiler.

```bash
sudo pacman -S --needed base-devel wayland libxkbcommon grim gtk3 python
git clone https://github.com/EymenEfeEfe/hypr-computer-use
cd hypr-computer-use
./install.sh
```

This builds the helper and adds the server to Codex as `computer`. Then bind the stop key in `~/.config/hypr/hyprland.lua`, with the path to your copy:

```lua
hl.bind("SUPER + Escape", hl.dsp.exec_cmd("/path/to/hypr-computer-use/toggle.sh"), { locked = true })
```

Restart Codex and ask it to take a screenshot.

For another MCP client, run `./install.sh build` and use this command: `python3 -I /path/to/hypr-computer-use/server.py`

`./install.sh remove` takes it out again.

## Settings

Optional, in `~/.config/hypr-computer-use/config.toml`:

```toml
# More windows it may only look at. Regular expressions for the window class (see hyprctl clients).
look_only = ["thunderbird", "steam.*"]

# Desktop shortcuts it may press after all.
allow_keys = ["super+1", "super+2"]
```

If this file has a mistake in it, the server refuses to act until you fix it.

## Good to know

- It works on the focused monitor.
- Typing goes to the focused window. If the focus moves while it types, it stops within 40 characters.
- `python3 -m unittest discover tests` runs the tests. They do not touch your desktop.

## License

GPL-3.0. The files in `protocols/` come from wlroots and Wayland contributors and keep their own MIT style license.

Not affiliated with OpenAI or Hyprland.
