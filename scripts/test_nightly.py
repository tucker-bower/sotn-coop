"""Manual: which of players' savestates nightly.py deletes, and disk_space.py naming the short drive.

    python3 scripts/test_nightly.py
"""
import os
import sys
import tempfile
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import disk_space  # noqa: E402
import nightly  # noqa: E402

OLD, NEW = nightly.STATE_DAYS + 1, nightly.STATE_DAYS - 1


def report(root, name, days, change=None, zipped=True, bad_zip=False):
    """A report as fetch_reports.py unpacks it, `days` ago. `change` replaces its savestate's bytes."""
    d = root / name
    (d / "now").mkdir(parents=True)
    state, note = d / "now/A.state", d / "now/A.png"
    state.write_bytes(b"savestate")
    note.write_bytes(b"picture")
    if zipped:
        with zipfile.ZipFile(d / f"{name}.zip", "w") as z:
            z.write(state, "now/A.state")
            z.write(note, "now/A.png")
    if bad_zip:
        (d / f"{name}.zip").write_bytes(b"not a zip")
    if change:
        state.write_bytes(change)
    for p in (state, note):
        os.utime(p, (time.time() - days * 86400,) * 2)
    return state


def test_prune():
    with tempfile.TemporaryDirectory() as t:
        root = Path(t)
        gone = report(root, "old", OLD)
        kept = {
            "a recent one": report(root, "recent", NEW),
            "one whose zip has other bytes (same size)": report(root, "differs", OLD, change=b"SAVESTATE"),
            "one with no zip": report(root, "no-zip", OLD, zipped=False),
            "one whose zip is damaged": report(root, "bad-zip", OLD, bad_zip=True),
            "one in an item carried over": report(root, "carried", OLD),
        }
        moved = root / "old/before"  # in the zip, but under another path
        moved.mkdir()
        (moved / "A.state").write_bytes(b"savestate")
        os.utime(moved / "A.state", (time.time() - OLD * 86400,) * 2)
        kept["one at another path"] = moved / "A.state"

        assert nightly.prune_states(root, {"carried"}, dry=True) == (1, 9) and gone.exists(), "a dry run deletes nothing"
        assert nightly.prune_states(root, {"carried"}) == (1, 9), "one savestate, 9 bytes"
        assert not gone.exists(), "the old one went"
        for what, p in kept.items():
            assert p.exists(), f"{what} stays"
        assert (root / "old/old.zip").exists() and (root / "old/now/A.png").exists(), "its zip and the rest stay"
        zipfile.ZipFile(root / "old/old.zip").extractall(root / "old")
        assert gone.read_bytes() == b"savestate", "and it comes back from the zip"
        assert nightly.prune_states(root / "missing") == (0, 0), "no reports yet"


def test_short_drive():
    big = Path("/big")
    for room, free, named, other in ((10, 100, "/big", "/small"), (100, 5, "/small", "/big")):
        disk_space.big_files, disk_space.where = lambda: big, lambda: "/small"
        disk_space.free_gb = lambda at=None, room=room, free=free: room if at == big else free
        try:
            disk_space.check()
        except SystemExit as e:
            assert f"{named} is short" in str(e) and other not in str(e), e
        else:
            raise AssertionError("it should have stopped")
    disk_space.free_gb = lambda at=None: 100
    assert disk_space.check() == 100


if __name__ == "__main__":
    test_prune()
    test_short_drive()
    print("ok")
