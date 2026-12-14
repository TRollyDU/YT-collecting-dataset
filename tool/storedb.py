import csv
import datetime as dt
import hashlib
import io
import os
import re
import sqlite3
import tarfile
import time
from pathlib import Path

import requests

ROOT = Path(
    os.getenv("LSI_DATA", Path(__file__).resolve().parents[1] / "dataset" / "Youtube")
).resolve()
ROOT.mkdir(parents=True, exist_ok=True)
import threading


class Connections(threading.local):
    def __init__(self):
        self.db = sqlite3.connect(
            ROOT / "state.sqlite", timeout=60, isolation_level=None
        )
        self.db.row_factory = sqlite3.Row


connections = Connections()
DB = connections.db
DB.row_factory = sqlite3.Row
DB.executescript("""
pragma journal_mode=WAL;
create table if not exists sources(id text primary key,day text,license text,path text,status text,msg text default '',pos real default -1);
create table if not exists found(id text primary key,day text,title text,query text,ts int);
create table if not exists yt_license(id text primary key,kind text,ts int);
create table if not exists yt_allowed(id text primary key,evidence text,status text default 'waiting',msg text default '');
create table if not exists pages(query text primary key, token text,ts int);
create table if not exists batches(id integer primary key,label text,state text);
create table if not exists pics(hash text primary key,ph text,src text,t real,batch int,info text,png blob,preview blob,vote text);
create index if not exists src on pics(src);
create index if not exists batch on pics(batch,vote);
create table if not exists old(hash text primary key);
create table if not exists stats(key text primary key,n real);
create table if not exists totals(batch int primary key,n int);
insert or ignore into totals select batch,count(*) from pics where vote is not 'bad' group by batch;
create trigger if not exists kept after insert on pics begin
insert into totals values(new.batch,1) on conflict(batch) do update set n=n+1;
end;
create trigger if not exists removed after update of vote on pics when new.vote='bad' and old.vote is not 'bad' begin
update totals set n=n-1 where batch=new.batch;
end;
""")


def run(*args):
    return connections.db.execute(*args)


for i in (1, 5, 9, 13):
    run(f"create index if not exists ph{i} on pics(substr(ph,{i},4))")
GOAL = {"deer": 1000000, "horse": 500000}


def rows(sql, *args):
    return run(sql, args).fetchall()


def val(sql, *args):
    return run(sql, args).fetchone()[0]


def inc(key, n=1):
    run(
        "insert into stats values(?,?) on conflict(key) do update set n=n+excluded.n",
        (key, n),
    )


def register(id, day, license, path):
    if (
        not re.fullmatch(r"[\w-]{11}", id, re.ASCII)
        or not license.strip()
        or not dt.date(2023, 1, 1)
        <= dt.date.fromisoformat(day)
        <= min(dt.date.today(), dt.date(2026, 12, 31))
    ):
        raise ValueError(f"Invalid ID, license or date: {id}")
    if path.startswith("https://"):
        from urllib.parse import urlsplit

        host = (urlsplit(path).hostname or "").lower().strip(".")
        if not host or any(
            host == h or host.endswith("." + h)
            for h in ("youtube.com", "youtu.be", "googlevideo.com")
        ):
            raise ValueError("Need creator's direct file, not platform link")
    else:
        path = str(Path(path).resolve(strict=True))
        if not Path(path).is_file():
            raise ValueError(path)
    return run(
        "insert or ignore into sources(id,day,license,path,status) values(?,?,?,?,'ready')",
        (id, dt.date.fromisoformat(day).isoformat(), license, path),
    ).rowcount


TERMS = [
    "whitetail deer trail camera|horse ranch",
    "sika deer wildlife|horse pasture",
    "sambar deer|foal playing",
    "奈良の鹿|牧場 馬",
    "梅花鹿|马场",
    "사슴|말 농장",
    "Rehe Wildkamera|Pferde Weide",
    "олень|лошади",
    "cerf sauvage|chevaux",
    "ciervo|caballos",
    "hươu sao|trang trại ngựa",
]


class QuotaError(RuntimeError):
    pass


def search(q, year, month, key, *, cc=False):
    start = dt.datetime(year, month, 1, tzinfo=dt.UTC)
    now = dt.datetime.now(dt.UTC)
    if start >= now:
        return 0
    end = min((start + dt.timedelta(days=32)).replace(day=1), now)
    k = f"{start.date()} {q}" + (" [CC]" if cc else "")
    expire()
    p = rows("select token from pages where query=?", k)
    if p and not p[0][0]:
        return 0
    params = {
        "part": "snippet",
        "type": "video",
        "q": q + " -compilation -slideshow -animation",
        "maxResults": 50,
        "publishedAfter": start.isoformat(),
        "publishedBefore": end.isoformat(),
        "pageToken": p[0][0] if p else None,
    }
    if cc:
        params["videoLicense"] = "creativeCommon"
    r = requests.get(
        "https://www.googleapis.com/youtube/v3/search",
        params=params,
        headers={"X-Goog-Api-Key": key},
        timeout=30,
    )
    if not r.ok:
        if r.status_code == 429 or (
            r.status_code == 403
            and any(
                word in r.text
                for word in ("quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded")
            )
        ):
            raise QuotaError("Hết hạn mức tìm kiếm. Đã lưu vị trí trang.")
        raise RuntimeError(
            f"YouTube HTTP {r.status_code}, page saved. Check quota/key."
        )
    data = r.json()
    n = 0
    for x in data["items"]:
        s = x["snippet"]
        n += run(
            "insert or ignore into found values(?,?,?,?,?)",
            (x["id"]["videoId"], s["publishedAt"][:10], s["title"], q, time.time()),
        ).rowcount
        if cc:
            run(
                "insert or replace into yt_license values(?,?,?)",
                (x["id"]["videoId"], "creativeCommon", time.time()),
            )
    run(
        "insert or replace into pages values(?,?,?)",
        (k, data.get("nextPageToken", ""), time.time()),
    )
    return n


def expire():
    for table in ("found", "pages", "yt_license"):
        run(f"delete from {table} where ts<?", (time.time() - 29 * 86400,))


def seal(b):
    run("begin immediate")
    try:
        if val("select state from batches where id=?", b) != "open":
            raise ValueError("Closed")
        run("update batches set state='review' where id=?", (b,))
        run(
            "update pics set vote='pending' where hash in (select hash from pics where batch=? order by random() limit 500)",
            (b,),
        )
        run("commit")
    except Exception:
        run("rollback")
        raise


def finish(b):
    n, bad, pending = run(
        "select count(*),sum(vote='bad'),sum(vote='pending') from pics where batch=? and vote is not null",
        (b,),
    ).fetchone()
    if n and not pending:
        state = "pass" if bad <= int(n == 500) else "fail"
        run("update batches set state=? where id=? and state='review'", (state, b))


def export():
    import uuid

    import pyarrow as pa
    import pyarrow.parquet as pq

    dest = (
        ROOT
        / "exports"
        / (dt.datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8])
    )
    dest.mkdir(parents=True)
    sql = """select p.rowid,hash,src,t,info,png,day,license,label from pics p join batches b on p.batch=b.id
           join sources s on p.src=s.id where state='pass' and vote is not 'bad'
           and not exists(select 1 from old o where o.hash=p.hash) order by p.rowid"""

    def put(tf, name, data):
        entry = tarfile.TarInfo(name)
        entry.size = len(data)
        tf.addfile(entry, io.BytesIO(data))

    cur = run(sql)
    from collections import Counter

    with (dest / "manifest.txt").open("w", encoding="utf8") as manifest:
        i = 0
        while chunk := cur.fetchmany(10000):
            i += 1
            path = dest / f"part_{i:04}.tar"
            meta = []
            counts = Counter()
            credits = {}
            with tarfile.open(path, "w") as tf:
                for r in chunk:
                    folder = "YouTube_" + r["day"][:4]
                    name = f"{folder}/{r['label']}/{r['src']}_{r['hash'][:20]}.png"
                    put(tf, name, r["png"])
                    counts[folder, r["label"]] += 1
                    url = "https://www.youtube.com/watch?v=" + r["src"]
                    credits.setdefault(folder, set()).add(url + " " + r["license"])
                    meta.append(
                        {
                            **{
                                k: r[k]
                                for k in (
                                    "hash",
                                    "src",
                                    "t",
                                    "info",
                                    "day",
                                    "license",
                                    "label",
                                )
                            },
                            "file": name,
                            "url": url,
                        }
                    )
                for folder, links in credits.items():
                    desc = f"SpeciesNet + Qwen3-VL, 2.5x Lanczos RGB 32x32\ndeer {counts[folder, 'deer']} horse {counts[folder, 'horse']}\n"
                    put(
                        tf,
                        folder + "/README.txt",
                        (desc + "\n".join(sorted(links))).encode(),
                    )
            pq.write_table(pa.Table.from_pylist(meta), path.with_suffix(".parquet"))
            print(
                path.name,
                hashlib.md5(path.read_bytes()).hexdigest(),
                dict(counts),
                file=manifest,
                flush=True,
            )
    with (dest / "quality_report.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["batch", "label", "state", "total", "reviewed", "bad"])
        w.writerows(
            rows(
                "select b.id,label,state,count(*),sum(vote in ('ok','bad')),sum(vote='bad') from pics join batches b on batch=b.id group by b.id"
            )
        )
    return dest
