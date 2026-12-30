#!/usr/bin/env python3
"""Mark HarmonyOS 7 OOBE (HwStartupGuide) complete in settingsdata.db.

Run this while the HarmonyOS container is STOPPED so datamgr_service does not
overwrite WAL state. After booting, pass --kill-running if hwstartupguide still
launched once in the foreground; sceneboard will immediately reveal the desktop.
"""

import argparse
import os
import signal
import sqlite3
import subprocess
import sys
from pathlib import Path


def update_settings_db(container: Path) -> None:
    base = container / "root/data/app/el1/0/database/com.ohos.settingsdata/entry/rdb"
    dbs = [base / "settingsdata.db", base / "settingsdata_slave.db"]
    updated = 0

    for db in dbs:
        if not db.is_file():
            continue
        conn = sqlite3.connect(str(db))
        cur = conn.cursor()
        cur.execute(
            "UPDATE SETTINGSDATA SET VALUE='1' "
            "WHERE KEYWORD IN ('device_provisioned','basic_statement_agreed','oobe_device_activation','oobe_state')"
        )
        cur.execute(
            "UPDATE USER_SETTINGSDATA_SECURE_100 SET VALUE='1' "
            "WHERE KEYWORD IN ('user_setup_complete','oobe_active_lock_finish','basic_statement_agreed','oobe_device_activation','oobe_state')"
        )
        conn.commit()
        try:
            cur.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except Exception as e:
            print(f"[WARN] wal_checkpoint note on {db.name}: {e}")

        s1 = cur.execute(
            "SELECT KEYWORD, VALUE FROM SETTINGSDATA WHERE KEYWORD IN ('device_provisioned','basic_statement_agreed')"
        ).fetchall()
        s2 = cur.execute(
            "SELECT KEYWORD, VALUE FROM USER_SETTINGSDATA_SECURE_100 WHERE KEYWORD IN ('user_setup_complete','oobe_active_lock_finish')"
        ).fetchall()
        conn.close()
        print(f"[OK] Updated {db.name}: SETTINGSDATA={s1}, SECURE_100={s2}")
        updated += 1

    if updated == 0:
        print(
            "[WARN] settingsdata.db does not exist yet (container has not booted once). "
            "Boot once, stop the container, then run skip_oobe.py again.",
            file=sys.stderr,
        )


def kill_running_oobe() -> None:
    out = subprocess.check_output(["ps", "-eo", "pid,args"], text=True)
    pids = []
    for line in out.splitlines():
        if "com.huawei.hmos.hwstartupguide" in line and "skip_oobe" not in line:
            parts = line.strip().split(None, 1)
            if parts and parts[0].isdigit():
                pids.append(int(parts[0]))
    if not pids:
        print("[INFO] com.huawei.hmos.hwstartupguide is not running.")
        return
    for pid in pids:
        try:
            os.kill(pid, signal.SIGKILL)
            print(f"[OK] Killed hwstartupguide PID {pid}")
        except ProcessLookupError:
            pass


def main() -> None:
    ap = argparse.ArgumentParser(description="Skip HarmonyOS 7 OOBE activation wizard")
    ap.add_argument("--container", default="/opt/padmony/container", help="Padmony container path")
    ap.add_argument("--kill-running", action="store_true", help="Kill running hwstartupguide process")
    args = ap.parse_args()

    if args.kill_running:
        kill_running_oobe()
    else:
        update_settings_db(Path(args.container))


if __name__ == "__main__":
    main()
