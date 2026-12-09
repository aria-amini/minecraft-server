# Aria's Server

Modded Minecraft survival: Distant Horizons, shaders, big terrain, real
rivers.

## Join

1. Install [Prism Launcher](https://prismlauncher.org) and sign in.
2. Download
   **[`clubhouse-discord-minecraft.zip`](../../releases/download/latest/clubhouse-discord-minecraft.zip)**
   and drag it onto Prism.
3. Launch. The first launch downloads the mods (about a minute).
4. **Multiplayer → Add Server** with the address from Discord.

Send Aria your Minecraft username to get whitelisted. Mods update
automatically on every launch.

Shaders start on (Photon). If the game stutters, open **Options → Video
Settings → Shader Packs** and pick `complementary-reimagined.zip`, or turn
shaders off.

Using the Modrinth App? Import the
[`.mrpack`](../../releases/download/latest/clubhouse-discord-minecraft.mrpack) instead
(no auto-updates).

## Operate

Setup: Docker, `mise install`, playit tunnel to `172.30.0.10:25565`. Secrets
live in OpenBao at `secret/minecraft/production` (see `.env.schema`); give the
machine a token with `mise run dev-token minecraft` in
[aria-amini/infra](https://github.com/aria-amini/infra). `server:env` saves
them to `.env`, so the server still starts if OpenBao is down or the token
lapses.

```sh
mise run server:up               # start
mise run pack:add <slug>         # add mod; set side in its .pw.toml
mise run pack:update             # update unpinned mods (packwiz pin <mod> holds one)
mise run pack:refresh            # after any pack/ edit
mise run server:update           # after CI: pull + restart
mise run server:console          # whitelist add / op
```

Change the pack in a PR and bump `version` in `pack/pack.toml`. CI builds
the downloads on the PR (Actions → run → Artifacts → `clubhouse-discord-minecraft.zip`) so you can
test them in Prism before merging. Merging publishes `latest`, which friends
and the server install from, plus a `v<version>` release for the record.
To roll back, revert the merge.

Backups: a restic repository in `backups/restic`, every 6 h while people play.
It keeps every backup from the last 2 days, one a day for a week, and one a
week for a month, storing only what changed. Backups skip the BlueMap tiles
and Distant Horizons LODs, which rebuild themselves. The repository is
encrypted with `.restic-password`: keep a copy somewhere safe, because without
it no backup can be restored. `docker compose exec backup restic snapshots`
lists them.

Web map: BlueMap serves a 3D map on port 8100 inside the server container. A
second playit tunnel (TCP, local 172.30.0.10:8100) makes it public. The agent
and the server share a small `tunnel` network where the server has a fixed
address, so the tunnels survive server restarts and reach nothing else. Pre-generate with
`chunky` (in `server:console`) to map land nobody has explored yet.
