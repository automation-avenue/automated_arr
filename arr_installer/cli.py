"""CLI entrypoint and end-to-end orchestration for arr-installer."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from rich.console import Console

from arr_installer.configurators.jellyfin import configure_jellyfin
from arr_installer.configurators.lidarr import configure_lidarr
from arr_installer.configurators.prowlarr import configure_prowlarr
from arr_installer.configurators.qbittorrent import configure_qbittorrent
from arr_installer.configurators.radarr import configure_radarr
from arr_installer.configurators.recyclarr import configure_recyclarr
from arr_installer.configurators.sabnzbd import configure_sabnzbd
from arr_installer.configurators.sonarr import configure_sonarr
from arr_installer.constants import CONFIG_DIR
from arr_installer.docker.compose import compose_down, compose_up, write_compose_files
from arr_installer.models import IndexerSpec, MigrationAction, RuntimeSecrets, StackState
from arr_installer.state import diff_states, load_state, save_state
from arr_installer.system.nas import apply_nas_mount
from arr_installer.system.storage import ensure_trash_directories, migrate_storage_data
from arr_installer.system.ubuntu import (
    detect_system_info,
    ensure_docker_installed,
    ensure_system_packages,
)
from arr_installer.ui.wizard import WizardResult, run_wizard
from arr_installer.verify import run_verification


def _load_non_interactive(
    config_path: Path,
    existing: StackState | None,
    sys_info,
) -> WizardResult:
    """Load desired configuration from a JSON file for unattended/CI runs."""
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    state = StackState.from_dict(raw)
    # Fill detected host defaults if omitted
    if "puid" not in raw:
        state.puid = sys_info.default_uid
    if "pgid" not in raw:
        state.pgid = sys_info.default_gid
    if "username" not in raw:
        state.username = sys_info.default_user
    if "render_gid" not in raw:
        state.render_gid = sys_info.render_gid
    if "video_gid" not in raw:
        state.video_gid = sys_info.video_gid

    secrets_raw = raw.get("secrets", {})
    admin_user = secrets_raw.get("admin_username") or state.admin_username or "admin"
    state.admin_username = admin_user
    indexers = [
        IndexerSpec(
            schema_name=item["schema_name"],
            display_name=item.get("display_name") or item["schema_name"],
            protocol=item.get("protocol", "usenet"),
            api_key=item.get("api_key", ""),
            base_url=item.get("base_url", ""),
        )
        for item in secrets_raw.get("indexers", [])
    ]
    secrets = RuntimeSecrets(
        admin_username=admin_user,
        admin_password=secrets_raw.get("admin_password", ""),
        smb_password=secrets_raw.get("smb_password", ""),
        jellyfin_username=secrets_raw.get("jellyfin_username", ""),
        jellyfin_password=secrets_raw.get("jellyfin_password", ""),
        usenet_host=secrets_raw.get("usenet_host", ""),
        usenet_port=int(secrets_raw.get("usenet_port", 563)),
        usenet_ssl=bool(secrets_raw.get("usenet_ssl", True)),
        usenet_username=secrets_raw.get("usenet_username", ""),
        usenet_password=secrets_raw.get("usenet_password", ""),
        usenet_connections=int(secrets_raw.get("usenet_connections", 20)),
        indexers=indexers,
    )
    migration_action: MigrationAction = raw.get("migration_action", "copy_keep")
    purge_removed = bool(raw.get("purge_removed_configs", False))
    diff = diff_states(existing, state)
    return WizardResult(
        state=state,
        secrets=secrets,
        diff=diff,
        migration_action=migration_action,
        purge_removed_configs=purge_removed,
    )


def execute_deployment(
    result: WizardResult,
    existing: StackState | None,
    sys_info,
    console: Console,
    *,
    dry_run: bool = False,
) -> int:
    """Run all provisioning, storage/migration, compose, and TRaSH API steps."""
    state = result.state
    diff = result.diff

    console.rule("[bold cyan]Phase 1: System Prerequisites & Docker[/bold cyan]")
    ensure_system_packages(console, dry_run=dry_run)
    ensure_docker_installed(
        console,
        codename=sys_info.codename,
        username=state.username,
        dry_run=dry_run,
    )

    console.rule("[bold cyan]Phase 2: Storage, NAS Mounts & TRaSH Directories[/bold cyan]")
    if diff.needs_stack_stop_before_storage:
        compose_down(console, dry_run=dry_run)

    old_mount_point = existing.storage.mount_point if existing else None
    if diff.nas_mount_changed or state.storage.mode == "nas":
        apply_nas_mount(
            state.storage.nas if state.storage.mode == "nas" else None,
            old_mount_point=old_mount_point,
            puid=state.puid,
            pgid=state.pgid,
            smb_password=result.secrets.smb_password,
            console=console,
            dry_run=dry_run,
        )

    ensure_trash_directories(state, console, dry_run=dry_run)

    if diff.storage_changed and diff.old_media_root:
        migrate_storage_data(
            diff.old_media_root,
            diff.new_media_root,
            result.migration_action,
            console,
            dry_run=dry_run,
        )

    console.rule("[bold cyan]Phase 3: Docker Compose Stack[/bold cyan]")
    write_compose_files(state, console, dry_run=dry_run)
    compose_up(console, pull=True, dry_run=dry_run)

    # Optionally purge removed app configs only after compose --remove-orphans stops them
    if result.purge_removed_configs and diff.removed_apps and not dry_run:
        for app_id in diff.removed_apps:
            cfg = CONFIG_DIR / app_id
            if cfg.exists():
                shutil.rmtree(cfg)
                console.print(f"[dim]Removed config directory {cfg}[/dim]")

    if dry_run:
        console.print("\n[bold green]Dry-run completed without making system changes.[/bold green]")
        return 0

    console.rule("[bold cyan]Phase 4: TRaSH Guides Auto-Configuration[/bold cyan]")
    sab_key: str | None = None
    qbit_creds: tuple[str, str] | None = None
    admin_creds: tuple[str, str] | None = (
        (result.secrets.admin_username, result.secrets.admin_password)
        if result.secrets.admin_password
        else None
    )
    arr_keys: dict[str, str] = {}

    if "sabnzbd" in state.apps:
        sab_key = configure_sabnzbd(
            state,
            result.secrets,
            hostname=sys_info.hostname,
            primary_ip=sys_info.primary_ip,
            console=console,
        )

    if "qbittorrent" in state.apps:
        if (
            existing is not None
            and "qbittorrent" in existing.apps
            and not result.secrets.admin_password
        ):
            console.print(
                "[green]✓[/green] qBittorrent already configured "
                "(preserving existing settings & credentials)."
            )
        else:
            qbit_creds = configure_qbittorrent(
                result.secrets,
                console=console,
            )

    if "radarr" in state.apps:
        arr_keys["radarr"] = configure_radarr(
            sabnzbd_api_key=sab_key,
            qbittorrent_creds=qbit_creds,
            admin_creds=admin_creds,
            console=console,
        )

    if "sonarr" in state.apps:
        arr_keys["sonarr"] = configure_sonarr(
            sabnzbd_api_key=sab_key,
            qbittorrent_creds=qbit_creds,
            admin_creds=admin_creds,
            console=console,
        )

    if "lidarr" in state.apps:
        arr_keys["lidarr"] = configure_lidarr(
            sabnzbd_api_key=sab_key,
            qbittorrent_creds=qbit_creds,
            admin_creds=admin_creds,
            console=console,
        )

    if "prowlarr" in state.apps:
        configure_prowlarr(
            arr_api_keys=arr_keys,
            removed_apps=diff.removed_apps,
            admin_creds=admin_creds,
            indexers=result.secrets.indexers,
            console=console,
        )

    if "recyclarr" in state.apps and ("radarr" in state.apps or "sonarr" in state.apps):
        configure_recyclarr(
            state,
            radarr_api_key=arr_keys.get("radarr"),
            sonarr_api_key=arr_keys.get("sonarr"),
            console=console,
        )

    if "jellyfin" in state.apps:
        configure_jellyfin(
            state,
            result.secrets,
            console=console,
        )

    save_state(state)

    console.rule("[bold cyan]Phase 5: Verification[/bold cyan]")
    report = run_verification(state, primary_ip=sys_info.primary_ip, console=console)
    return 0 if report.all_critical_ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="arr-installer",
        description="Guided TRaSH-Guides *arr stack installer & configurator for Ubuntu Server",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview all changes without modifying the system or starting containers",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Run non-interactively using a JSON configuration file",
    )
    args = parser.parse_args(argv)

    console = Console()
    try:
        sys_info = detect_system_info()
        existing = load_state()

        if args.config:
            result = _load_non_interactive(args.config, existing, sys_info)
        else:
            # Ensure NFS/SMB tools exist before interactive NAS discovery runs
            ensure_system_packages(console, dry_run=args.dry_run)
            result = run_wizard(sys_info, existing, console)

        return execute_deployment(
            result,
            existing,
            sys_info,
            console,
            dry_run=args.dry_run,
        )
    except KeyboardInterrupt:
        console.print("\n[yellow]Cancelled by user.[/yellow]")
        return 130
    except Exception as exc:
        console.print(f"\n[bold red]Error:[/bold red] {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
