import csv
import datetime as dt
import msvcrt
import re
import sys
import time
import traceback

import requests

from storedb import (
    DB,
    GOAL,
    ROOT,
    TERMS,
    QuotaError,
    expire,
    export,
    inc,
    register,
    rows,
    run,
    search,
)


def work(limit, raw=True):
    with (ROOT / "worker.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        from vision import AI, Pause, counts, guard, process

        run("update sources set status='ready' where status='running'")
        ai = None
        for r in rows(
            "select * from sources where status='ready' and (? or day is not null) order by rowid limit ?",
            raw,
            limit,
        ):
            if not raw and (
                all(counts(k) >= v for k, v in GOAL.items())
                or rows("select 1 from batches where state='review'")
            ):
                break
            guard()
            if not raw and ai is None:
                ai = AI()
            src = r["id"]
            print(src, flush=True)
            run("update sources set status='running',msg='' where id=?", (src,))
            start = time.time()
            try:
                process(r, ai)
            except (Pause, requests.RequestException) as e:
                run(
                    "update sources set status='ready',msg=? where id=?",
                    (str(e).split("?")[0], src),
                )
                if isinstance(e, Pause):
                    break
                raise
            except Exception as e:
                run(
                    "update sources set status='error',msg=? where id=?",
                    (str(e).split("?")[0], src),
                )
                traceback.print_exc()
                if not isinstance(e, (OSError, ValueError)):
                    raise
            else:
                run(
                    "update sources set status=? where id=?",
                    ("extracted" if raw else "done", src),
                )
            finally:
                inc("elapsed_s", time.time() - start)


def ingest(file):
    return sum(
        register(r["id"], r["day"], r["license"], r["path"])
        for r in csv.DictReader(file)
    )


def audit_license(key):
    pending = rows(
        "select id from found where id not in (select id from yt_license) limit 50"
    )
    if not pending:
        return False
    resp = requests.get(
        "https://www.googleapis.com/youtube/v3/videos",
        params={
            "part": "status",
            "id": ",".join(r[0] for r in pending),
            "fields": "items(id,status/license)",
        },
        headers={"X-Goog-Api-Key": key},
        timeout=30,
    )
    if resp.status_code in (403, 429) and (
        resp.status_code == 429 or "quota" in resp.text.lower()
    ):
        raise QuotaError("quota")
    if not resp.ok:
        raise RuntimeError(f"License lookup HTTP {resp.status_code}")
    data = {x["id"]: x["status"]["license"] for x in resp.json()["items"]}
    for r in pending:
        run(
            "insert or replace into yt_license values(?,?,?)",
            (r[0], data.get(r[0], "unavailable"), time.time()),
        )
    print(
        "License checked",
        len(pending),
        "CC",
        list(data.values()).count("creativeCommon"),
        flush=True,
    )
    return True


if __name__ == "__main__":
    # Windows defaults to the system code page when output goes to a log.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    cmd = sys.argv[1]
    if cmd in ("run", "local-ai"):
        (ROOT / "pause").unlink(missing_ok=True)
        work(int(sys.argv[2]) if len(sys.argv) > 2 else 100, raw=cmd == "run")
    elif cmd == "pause":
        (ROOT / "pause").touch()
    elif cmd == "import":
        with open(sys.argv[2], encoding="utf-8-sig") as f:
            print(ingest(f))
    elif cmd == "hashes":
        with open(sys.argv[2]) as f, DB:
            run("begin")
            DB.executemany(
                "insert or ignore into old values(?)",
                (
                    (h.strip().lower(),)
                    for h in f
                    if re.fullmatch("[a-fA-F0-9]{64}", h.strip())
                ),
            )
    elif cmd == "export":
        print(export())
    elif cmd in ("discover", "cc"):
        from youtube_key import api_key

        key = api_key()
        cc = cmd == "cc"
        suffix = " [CC]" if cc else ""
        lock = (ROOT / ("cc.lock" if cc else "search.lock")).open("a+b")
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        for _ in range(
            sys.maxsize
            if sys.argv[2:] == ["all"]
            else int(sys.argv[2])
            if len(sys.argv) > 2
            else 10
        ):
            if (ROOT / "pause").exists():
                break
            expire()
            if cc:
                try:
                    if audit_license(key):
                        time.sleep(0.5)
                        continue
                except (QuotaError, requests.RequestException):
                    print("License lookup paused for an hour", flush=True)
                    time.sleep(3600)
                    continue
            searches = dict(run("select query,token from pages"))
            options = [
                (q, y, m)
                for y in range(2026, 2022, -1)
                for m in range(12, 0, -1)
                if dt.date(y, m, 1) <= dt.date.today()
                for pair in TERMS
                for q in pair.split("|")
            ]
            last = dict(run("select query,ts from pages"))
            options.sort(
                key=lambda x: last.get(f"{x[1]}-{x[2]:02}-01 {x[0]}" + suffix, 0)
            )
            task = next(
                (
                    x
                    for x in options
                    if searches.get(f"{x[1]}-{x[2]:02}-01 {x[0]}" + suffix, "new")
                ),
                None,
            )
            if not task:
                break
            while True:
                try:
                    print(
                        task,
                        search(*task, key, cc=cc),
                        flush=True,
                    )
                    break
                except (QuotaError, requests.RequestException) as error:
                    print(
                        dt.datetime.now(),
                        type(error).__name__,
                        "retry in an hour",
                        flush=True,
                    )
                    for _ in range(360):
                        if (ROOT / "pause").exists():
                            sys.exit(0)
                        time.sleep(10)
    else:
        raise SystemExit(
            "run [100|-1] | pause | import sources.csv | hashes sha.txt | discover [pages] | export"
        )
