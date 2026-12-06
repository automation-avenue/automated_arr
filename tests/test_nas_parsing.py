"""Tests for NFS/SMB share discovery parsing and managed /etc/fstab editing."""

from pathlib import Path

from arr_installer.constants import FSTAB_BEGIN_MARKER, FSTAB_END_MARKER
from arr_installer.models import NasConfig
from arr_installer.system.nas import (
    build_fstab_entry,
    parse_showmount_output,
    parse_smbclient_output,
    update_fstab_managed_block,
)


def test_parse_showmount_output() -> None:
    sample = """\
Export list for 192.168.1.50:
/volume1/media   192.168.1.0/24
/volume1/backups *
/mnt/tank/data   (everyone)
"""
    shares = parse_showmount_output("192.168.1.50", sample)
    assert [s.share_path for s in shares] == [
        "/volume1/media",
        "/volume1/backups",
        "/mnt/tank/data",
    ]
    assert all(s.protocol == "nfs" for s in shares)
    assert shares[0].description == "Allowed: 192.168.1.0/24"


def test_parse_smbclient_output_filters_admin_and_non_disk() -> None:
    sample = """\
Anonymous login successful

\tSharename       Type      Comment
\t---------       ----      -------
\tmedia           Disk      Media Library
\tMy Movies       Disk      Movies share with space
\tprint$          Disk      Printer Drivers
\tADMIN$          Disk      Remote Admin
\tIPC$            IPC       IPC Service (Samba NAS)
\tPrinter1        Printer   Office Printer

SMB1 disabled -- no workgroup available
"""
    shares = parse_smbclient_output("192.168.1.50", sample)
    assert [(s.share_path, s.description) for s in shares] == [
        ("media", "Media Library"),
        ("My Movies", "Movies share with space"),
    ]
    assert all(s.protocol == "smb" for s in shares)


def test_build_fstab_entry_nfs_and_smb() -> None:
    nfs = NasConfig(
        protocol="nfs",
        host="192.168.1.50",
        share_path="/volume1/media",
        mount_point="/mnt/media",
    )
    nfs_line = build_fstab_entry(nfs, puid=1000, pgid=1000)
    assert nfs_line.startswith("192.168.1.50:/volume1/media /mnt/media nfs ")
    assert "x-systemd.automount" in nfs_line
    assert "_netdev" in nfs_line

    smb = NasConfig(
        protocol="smb",
        host="192.168.1.50",
        share_path="My Media",
        mount_point="/mnt/media",
        smb_username="testuser",
        smb_guest=False,
    )
    smb_line = build_fstab_entry(
        smb, puid=1000, pgid=1000, credentials_file=Path("/etc/arr-stack/.smbcredentials")
    )
    assert smb_line.startswith(r"//192.168.1.50/My\040Media /mnt/media cifs ")
    assert "credentials=/etc/arr-stack/.smbcredentials" in smb_line
    assert "uid=1000,gid=1000" in smb_line
    assert "vers=3.0" in smb_line


def test_update_fstab_managed_block_insert_replace_remove() -> None:
    base = "UUID=abc / ext4 defaults 0 1\n"
    entry1 = "192.168.1.50:/volume1/media /mnt/media nfs defaults 0 0"
    entry2 = "//192.168.1.60/media /mnt/media cifs guest 0 0"

    inserted = update_fstab_managed_block(base, entry1)
    assert FSTAB_BEGIN_MARKER in inserted
    assert entry1 in inserted
    assert FSTAB_END_MARKER in inserted

    replaced = update_fstab_managed_block(inserted, entry2)
    assert entry1 not in replaced
    assert entry2 in replaced
    assert replaced.count(FSTAB_BEGIN_MARKER) == 1

    removed = update_fstab_managed_block(replaced, None)
    assert FSTAB_BEGIN_MARKER not in removed
    assert entry2 not in removed
    assert removed == base
