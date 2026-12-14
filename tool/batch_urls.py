"""Snapshot the existing URLs. New searches never silently expand this batch."""

import datetime as dt
import json
import msvcrt
import re
import time
from urllib.parse import urlsplit

import requests

from authorized import video_id
from storedb import ROOT, rows, run

run("""create table if not exists url_batch(
id text primary key,day text not null,kind text not null,
checked real,links text default '[]',added real not null)""")
run("""create view if not exists url_progress as
select b.id,b.kind,b.day,b.links,b.checked,
case when s.status is not null then s.status
when a.status is not null then a.status
when b.checked is null then 'checking'
when b.links!='[]' then 'review_link'
else 'needs_source' end as stage,
coalesce(nullif(s.msg,''),a.msg,'') as msg
from url_batch b left join yt_allowed a using(id) left join sources s using(id)""")


def snapshot():
    stop = min(dt.date.today(), dt.date(2026, 12, 31)).isoformat()
    return run(
        """insert or ignore into url_batch(id,day,kind,added)
        select f.id,f.day,coalesce(l.kind,'unknown'),? from found f
        left join yt_license l using(id)
        where f.day between '2023-01-01' and ? and length(f.id)=11
        and f.id not glob '*[^a-zA-Z0-9_-]*'
        order by l.kind='creativeCommon' desc,f.rowid""",
        (time.time(), stop),
    ).rowcount


def approve(scope, evidence, confirmed):
    if scope not in ("cc", "all") or not confirmed or not evidence.strip():
        raise ValueError("Cần xác nhận quyền tải và tái sử dụng cho nhóm đã chọn.")
    return run(
        """insert or ignore into yt_allowed(id,evidence)
        select b.id,? || ' | https://youtu.be/' || b.id || ' | ' || b.kind
        from url_batch b where (?='all' or b.kind='creativeCommon')
        and not exists(select 1 from sources s where s.id=b.id)
        order by b.kind='creativeCommon' desc,b.rowid""",
        (evidence.strip(), scope),
    ).rowcount


def candidates(description):
    links = []
    for text in re.findall(r'https://[^\s<>"\]]+', description):
        try:
            url = urlsplit(text.rstrip(".,;)"))
        except ValueError:
            continue
        if not url.hostname or url.username or url.password:
            continue
        if url.path.lower().endswith(
            (".webm", ".mp4", ".mov", ".mkv", ".ogv")
        ) or url.hostname in (
            "commons.wikimedia.org",
            "archive.org",
            "drive.google.com",
            "www.dropbox.com",
            "dropbox.com",
            "zenodo.org",
            "pixabay.com",
            "www.pexels.com",
        ):
            links.append(url.geturl())
    return list(dict.fromkeys(links))[:10]


def scan(key):
    batch = rows("select id from url_progress where stage='checking' limit 50")
    if not batch:
        return False
    ids = [video_id(r[0]) for r in batch]
    res = requests.get(
        "https://www.googleapis.com/youtube/v3/videos",
        params={
            "id": ",".join(ids),
            "part": "snippet",
            "fields": "items(id,snippet/description)",
        },
        headers={"X-Goog-Api-Key": key},
        timeout=30,
    )
    res.raise_for_status()
    lookup = {
        r["id"]: candidates(r["snippet"].get("description", ""))
        for r in res.json()["items"]
    }
    for vid in ids:
        run(
            "update url_batch set checked=?,links=? where id=?",
            (time.time(), json.dumps(lookup.get(vid, [])), vid),
        )
    print(
        "Checked",
        len(ids),
        "with possible source",
        sum(bool(x) for x in lookup.values()),
        flush=True,
    )
    return True


if __name__ == "__main__":
    from youtube_key import api_key

    with (ROOT / "batch.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        key = api_key()
        while not (ROOT / "pause").exists():
            try:
                if not scan(key):
                    from batch_originals import queue_originals

                    queue_originals()
                    print("Scan complete")
                    break
                time.sleep(0.5)
            except requests.RequestException as err:
                code = getattr(err.response, "status_code", None)
                print("Source lookup", code, "retry later", flush=True)
                time.sleep(3600 if code in (403, 429) else 120)
