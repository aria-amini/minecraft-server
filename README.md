# Aria's Server

Modded Minecraft survival: Distant Horizons, shaders, big terrain, real
rivers.

## Join

1. Install [Prism Launcher](https://prismlauncher.org) and sign in.
2. Download
   **[`Arias-Server-prism.zip`](../../releases/download/latest/Arias-Server-prism.zip)**
   and drag it onto Prism.
3. Launch. The first launch downloads the mods (about a minute).
4. **Multiplayer → Add Server** with the address from Discord.

Send Aria your Minecraft username to get whitelisted. Mods update
automatically on every launch.

Using the Modrinth App? Import the
[`.mrpack`](../../releases/download/latest/Arias-Server.mrpack) instead
(no auto-updates).

## Operate

Setup: Docker Desktop, `mise install`, playit tunnel to `127.0.0.1:25565`,
`.env` from `.env.example`.

```sh
docker compose up -d             # start
mise run pack:add <slug>         # add mod; set side in its .pw.toml
mise run pack:refresh            # after any pack/ edit, then push
mise run server:update           # after CI: pull + restart
mise run server:console          # whitelist add / op
```

Backups: `backups/`, every 6 h, kept 7 days.
