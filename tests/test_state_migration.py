"""Tests for state persistence and Local <-> NAS migration diff detection."""

from pathlib import Path

from arr_installer.models import NasConfig, StackState, StorageConfig
from arr_installer.state import diff_states, load_state, save_state


def test_state_round_trip(tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    original = StackState(
        apps=["radarr", "sonarr", "lidarr", "prowlarr", "sabnzbd", "jellyfin", "recyclarr"],
        storage=StorageConfig(
            mode="nas",
            local_path="/home/testuser/ARR",
            nas=NasConfig(
                protocol="nfs",
                host="192.168.1.50",
                share_path="/volume1/media",
                mount_point="/mnt/media",
                subfolder="arr",
            ),
            sabnzbd_incomplete_mode="local_ssd",
            sabnzbd_local_incomplete_path="/opt/arr-stack/incomplete",
        ),
        puid=1000,
        pgid=1000,
        username="testuser",
        timezone="Europe/London",
        recyclarr_preset="uhd_4k",
        render_gid=991,
        video_gid=44,
    )
    save_state(original, state_file)
    loaded = load_state(state_file)
    assert loaded == original
    assert loaded is not None
    assert loaded.storage.media_root == "/mnt/media/arr"
    assert loaded.storage.sabnzbd_download_dir_container == "/incomplete"


def test_diff_local_to_nas_migration() -> None:
    old = StackState(
        apps=["radarr", "sonarr", "prowlarr", "sabnzbd", "jellyfin"],
        storage=StorageConfig(mode="local", local_path="/home/testuser/ARR"),
    )
    new = StackState(
        apps=["radarr", "sonarr", "lidarr", "prowlarr", "sabnzbd"],
        storage=StorageConfig(
            mode="nas",
            local_path="/home/testuser/ARR",
            nas=NasConfig(protocol="nfs", host="192.168.1.50", share_path="/export/media"),
            sabnzbd_incomplete_mode="local_ssd",
        ),
    )
    diff = diff_states(old, new)
    assert not diff.is_first_install
    assert diff.added_apps == ["lidarr"]
    assert diff.removed_apps == ["jellyfin"]
    assert diff.storage_changed is True
    assert diff.nas_mount_changed is True
    assert diff.incomplete_mode_changed is True
    assert diff.needs_stack_stop_before_storage is True
    assert diff.old_media_root == "/home/testuser/ARR"
    assert diff.new_media_root == "/mnt/media"
