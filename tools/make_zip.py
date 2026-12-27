"""Make the zip to send to another computer.

    python tools/make_zip.py path/to/hospital-resource-planning.zip

Holds the code, the data, the saved results and the one-click files. Installed packages and logs stay out.
"""
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "hospital-resource-planning"
LEAVE_OUT = (".git", "outputs/questionnaire/", "tools/")
WAREHOUSE = "warehouse/hospital_bi.sqlite"


def clean_copy(target: Path):
    """Copy the warehouse without the rows left by earlier dashboard sessions."""
    with closing(sqlite3.connect(ROOT / WAREHOUSE)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
        for (table,) in dst.execute("select name from sqlite_master where name in ('live_feed', 'ui_update_delay')").fetchall():
            dst.execute(f"delete from {table}")
        dst.commit()
        dst.execute("vacuum")
        dst.execute("pragma wal_checkpoint(truncate)")


def main(out: Path):
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    files = [f for f in listed.split("\0") if f and not f.startswith(LEAVE_OUT)]
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        copy = Path(tmp) / "warehouse.sqlite"
        clean_copy(copy)
        for name in sorted(files) + [WAREHOUSE]:
            info = zipfile.ZipInfo.from_file(copy if name == WAREHOUSE else ROOT / name, f"{NAME}/{name}")
            info.create_system = 3
            info.external_attr = (0o100755 if name.endswith((".command", ".sh")) else 0o100644) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            data = (copy if name == WAREHOUSE else ROOT / name).read_bytes()
            if name.endswith((".command", ".sh")):
                data = data.replace(b"\r\n", b"\n")
            z.writestr(info, data)
    print(f"{out}  {out.stat().st_size / 1e6:.1f} MB, {len(files) + 1} files")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
