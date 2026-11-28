# Packrat

Status: Live
Done when: no end goal, fixed as needed _(draft)_


Search your game asset hoard.

Packrat is a desktop library for the game assets you've bought: sprites, tilesets, UI, sound effects, music and fonts. It keeps your purchases downloaded and in one place, and lets you find any file in seconds.

## What it does

- **Browse your library.** Search by name and tag, preview images inside zips without unpacking them, and keep notes and license details per pack.
- **Sync your purchases** from itch.io and (experimental) Humble Bundle. Packrat downloads what you've bought into folders you choose, skipping packs you already have.
- **Add free assets.** Search itch.io from Packrat and add free packs in one click.
- **Connect AI agents.** A built-in [MCP](https://modelcontextprotocol.io) server lets agents such as Claude Code, Antigravity, and Cursor search your library and copy assets into a project.

## Screenshots

![Packrat library view](docs/screenshots/library.png)

![Packrat pack preview](docs/screenshots/pack-preview.png)

## What it doesn't do

Packrat only manages files **you** bought or downloaded. It never uploads, shares or redistributes assets, and never changes your library folders. Each asset stays under its creator's license.

## Platforms and stores

| | Now | Later |
| --- | --- | --- |
| Platforms | Linux, Windows | macOS |
| Stores | itch.io, Humble Bundle (experimental) | Others by request |

## Install

Download the latest installer from the [Releases](https://github.com/Adamshrugged/packrat-assets/releases) page:

- **Windows:** `Packrat-Setup-<version>.exe` installs for your user, no admin rights needed. It isn't code-signed, so Windows may warn about it: choose *More info → Run anyway*.
- **Linux:** `Packrat-x86_64.AppImage`. Make it executable (`chmod +x Packrat-x86_64.AppImage`) and run it.

Packrat opens in your browser, with a tray icon to reopen or quit it. The Guide inside Packrat covers everyday use.

## Run from source

Needs Python 3.11 or newer. Clone the repository and install with [`uv`](https://docs.astral.sh/uv/) (recommended, since modern Linux distros block system-wide `pip install`; installing inside a virtual environment works too):

```
git clone https://github.com/Adamshrugged/packrat-assets.git
cd packrat-assets
uv tool install .
packrat              # the desktop app: opens in your browser, with a tray icon
packrat serve        # server only (no browser, no tray), e.g. always on
packrat scan         # re-index the library folders
```

Settings are kept in `~/.config/packrat` on Linux and `%APPDATA%\packrat` on Windows; the database and previews in `~/.local/share/packrat` or `%LOCALAPPDATA%\packrat`.

## Connect AI agents (MCP)

Packrat includes an [MCP](https://modelcontextprotocol.io) server so AI agents can search your library, preview assets, check licenses, and copy files into your project.

### Same computer (local)

- **Claude Code:**
  ```
  claude mcp add packrat --scope user -- packrat mcp
  ```
- **Other MCP clients** (Antigravity, Cursor, Windsurf, Claude Desktop): add this to your client's MCP config file:
  ```json
  {
    "mcpServers": {
      "packrat": {
        "command": "packrat",
        "args": ["mcp"]
      }
    }
  }
  ```
  If `packrat` isn't on `PATH` (for example, the Windows installer's `packrat-cli.exe` or a Linux `.AppImage`), use the full path to the program instead. The **Guide** inside Packrat shows the exact command and JSON for your install.

### Another computer or Docker/NAS (remote)

The MCP server runs locally as a bridge to your Packrat server, so install Packrat on the computer running your AI agent too. Then open Packrat in a browser, go to **Settings → Network access**, and copy either the Claude Code command or the JSON config (pre-filled with `PACKRAT_URL` and `PACKRAT_TOKEN`). With the Linux AppImage, replace `packrat` with your AppImage path.

## Use it from other computers

Packrat normally only answers on its own computer. To open it to your network, set `host = "0.0.0.0"` under `[server]` in `config.toml`. Other computers then sign in with a password: on the first visit, enter the one-time setup code from Packrat's log and choose one (or run `packrat set-password`).

Don't put it behind a reverse proxy on the same machine: every visitor would look local and skip signing in.

## Run on a NAS or home server (Docker)

Copy [compose.yml](compose.yml), change the folder paths in it, and create the `itch.io` and `Humble Bundle` download folders on the host first (otherwise Docker creates them owned by root). Then:

```
docker compose up -d
docker compose logs packrat     # the setup code for choosing a password
```

Open `http://<server>:8765`, enter the code, choose a password, and add `/library` in Settings. Your library is mounted read-only. To connect AI tools to your Docker server, see [Connect AI agents (MCP)](#connect-ai-agents-mcp).

## Development

```
uv run pytest          # tests
uv run pytest -m live  # also checks that itch.io's pages still parse (needs internet)
```

Building the installers: see [packaging/README.md](packaging/README.md).

## License

The Packrat code is released under the [MIT License](LICENSE). This covers Packrat itself, not the assets it manages.
