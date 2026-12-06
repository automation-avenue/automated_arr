# automated_arr

Interactive, TRaSH-Guides-compliant `*arr` stack installer, NAS share discoverer, and auto-configurator for Ubuntu Server (tested on **Ubuntu Server 26.04.1 LTS**).

## Features

- **Guided TUI Wizard with Checkboxes ("Ticks")**: Toggle which services to install or remove:
  - **Radarr** (`:7878`) — Movies
  - **Sonarr** (`:8989`) — TV Shows
  - **Lidarr** (`:8686`) — Music
  - **Prowlarr** (`:9696`) — Central Indexer Manager (auto-synced to Radarr, Sonarr & Lidarr)
  - **SABnzbd** (`:8080`) — Usenet Downloader
  - **qBittorrent** (`:8081`) — Torrent Downloader (runs cleanly alongside SABnzbd with Auto TMM & TRaSH categories)
  - **Jellyfin** (`:8096`) — Media Server with automatic `/dev/dri` hardware transcoding passthrough
  - **Recyclarr** (daily cron) — Official TRaSH Guides Quality Profiles & Custom Formats sync for Radarr & Sonarr
- **Single Unified Login Chosen Upfront**:
  - Choose one admin username and password at the very start of the wizard — automatically applied across Radarr, Sonarr, Lidarr, Prowlarr, SABnzbd, qBittorrent, and Jellyfin so there's no per-app password setup needed later.
- **Optional Guided Indexer Setup (Prowlarr)**:
  - Tick popular Usenet indexers (**NZBgeek, NzbPlanet, DrunkenSlug, NZBFinder, DOGnzb, altHUB**, or Custom Newznab) and/or Torrent indexers (**YTS, EZTV, 1337x, Nyaa.si**, or Custom Torznab) right in the wizard — Prowlarr automatically syncs them straight into Radarr, Sonarr, and Lidarr.
- **Local or Auto-Discovered NAS Storage**:
  - Choose a local folder on your mini PC, **or** enter your NAS IP/hostname to auto-discover both **NFS** (`showmount`) and **SMB/CIFS** (`smbclient`) shares.
  - Configures boot-safe `/etc/fstab` (`x-systemd.automount,_netdev,nofail`), root-only `0600` SMB credentials, and a Docker systemd mount drop-in (`RequiresMountsFor=`) so containers never write to the local SSD if the NAS is offline.
  - When using a NAS with SABnzbd, choose whether to keep SABnzbd's `incomplete` unpack folder on the mini PC's local SSD or on the NAS share.
- **Full [TRaSH Guides](https://trash-guides.info/) Auto-Configuration**:
  - Unified `/data` container mount for instant atomic moves and hardlinks (`/data/usenet/{incomplete,complete/{movies,tv,music}}`, `/data/torrents`, `/data/media/{movies,tv,music}`).
  - Local SSD config/SQLite storage (`/opt/arr-stack/config/<app>`).
  - Jellyfin-compatible TRaSH naming schemes, `copyUsingHardlinks=true`, `downloadPropersAndRepacks=doNotPrefer`, SABnzbd TRaSH settings & categories, Prowlarr full sync, Recyclarr v8 TRaSH profiles/CFs, and Jellyfin libraries.
- **Re-runnable & Live Storage Migration**:
  - Re-run `sudo ./install.sh` anytime to add/remove apps or migrate storage (e.g. Local → NAS or NAS → Local). Existing settings are pre-selected from `/opt/arr-stack/state.json`, mounts and `docker-compose.yml` are updated cleanly, and an optional `rsync -aH` step copies or moves existing media while preserving hardlinks.

## Quick Start (on Ubuntu Server)

```bash
git clone https://github.com/automation-avenue/automated_arr.git
cd automated_arr
sudo ./install.sh
```

### Optional CLI Flags

- **Preview without making changes**:
  ```bash
  sudo ./install.sh --dry-run
  ```
- **Unattended / reproducible run from a JSON config**:
  ```bash
  sudo ./install.sh --config my-stack.json
  ```

## Architecture & Paths on Server

| Path | Purpose |
| :--- | :--- |
| `/opt/arr-stack/docker-compose.yml` | Generated Compose stack |
| `/opt/arr-stack/.env` | PUID/PGID, TZ, `MEDIA_ROOT`, `CONFIG_DIR` |
| `/opt/arr-stack/state.json` | Persisted wizard selections for re-runs & migrations |
| `/opt/arr-stack/config/<app>` | App configs & SQLite databases (always on local SSD) |
| `/etc/arr-stack/.smbcredentials` | Root-only (`0600`) SMB credentials when SMB auth is used |
| `/etc/systemd/system/docker.service.d/arr-mounts.conf` | Ensures Docker waits for NAS mount before starting containers |

## Development & Tests

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -v
```
