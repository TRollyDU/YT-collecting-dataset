"""Find openly licensed YouTube mirrors and consume the authorized source queue."""

import datetime as dt
import html
import json
import msvcrt
import re
import time
from pathlib import Path

import requests

from authorized import MAX_SECONDS, SkipVideo, fits_720p
from storedb import ROOT, rows, run, val

UA = {"User-Agent": "LSI-VideoResearch/1.0 (local research project)"}
TERMS = [
    "deer",
    "horse",
    "horses",
    "foal",
    "sika",
    "pony",
    "wapiti",
    "muntjac",
    "cervus",
    "equine",
    "stallion",
    "mare",
    "cervidae",
    "鹿",
    "馬",
    "Pferd",
    "Hirsch",
    "cheval",
    "cerf",
    "caballo",
    "ciervo",
    "олень",
    "лошадь",
]
YT = re.compile(
    r"(?:from[ _]youtube\s*\|\s*(?:1\s*=\s*)?|youtu\.be/|youtube\.com/(?:watch\?v=|shorts/))([a-z0-9_-]{11})(?![\w-])",
    re.IGNORECASE,
)


def mirror(page):
    raw = page["revisions"][0]["slots"]["main"]["*"]
    src = re.search(r"\|\s*source\s*=\s*([^\n]+)", raw, re.IGNORECASE)
    match = src and YT.search(src[1])
    i = page["imageinfo"][0]

    def field(k):
        return html.unescape(
            re.sub("<[^>]*>", "", i["extmetadata"].get(k, {}).get("value", ""))
        ).strip()

    day = field("DateTimeOriginal")[:10]
    license = field("LicenseShortName")
    if (
        not match
        or not license.startswith(("CC BY ", "CC BY-SA ", "CC0"))
        or not i["url"].startswith("https://upload.wikimedia.org/")
        or not re.fullmatch(r"202[3-6]-\d\d-\d\d", day)
        or day > dt.date.today().isoformat()
        or re.search(
            "copyvio|deletion request|license review failed|no permission",
            raw,
            re.IGNORECASE,
        )
    ):
        return
    return match[1], {
        "day": day,
        "license": license,
        "license_url": field("LicenseUrl"),
        "title": page["title"],
        "credit": field("Artist"),
        "page": i["descriptionurl"],
        "url": i["url"],
        "size": i["size"],
        "youtube": "https://youtu.be/" + match[1],
        "date_source": "Commons DateTimeOriginal",
        "label_review": "automatic",
    }


def fetch(params, url, stream=False):
    r = requests.get(
        url, params=params, headers=UA, timeout=60, stream=stream, allow_redirects=False
    )
    if r.status_code != 200:
        r.close()
        raise requests.HTTPError(str(r.status_code), response=r)
    return r


def discover(word, cursor):
    params = dict(
        action="query",
        format="json",
        generator="search",
        gsrsearch="filetype:video intitle:" + word + " insource:youtube",
        gsrnamespace=6,
        gsrlimit=50,
        prop="imageinfo|revisions",
        iiprop="url|extmetadata|size",
        rvprop="content",
        rvslots="main",
        **cursor,
    )
    with fetch(params, "https://commons.wikimedia.org/w/api.php") as r:
        data = r.json()
    if "error" in data:
        raise ValueError(data["error"]["code"])
    n = 0
    for page in data.get("query", {}).get("pages", {}).values():
        try:
            result = mirror(page)
        except (KeyError, IndexError, TypeError):
            continue
        if result:
            vid, info = result
            n += run(
                "insert or ignore into yt_mirrors values(?,?,0)",
                (vid, json.dumps(info)),
            ).rowcount
    print("Commons", word, "new mirrors", n)
    return data.get("continue")


def commons_stream(info):
    params = {
        "action": "query",
        "format": "json",
        "titles": info["title"],
        "prop": "videoinfo",
        "viprop": "url|size|derivatives",
    }
    with fetch(params, "https://commons.wikimedia.org/w/api.php") as response:
        data = response.json()
    page = next(iter(data.get("query", {}).get("pages", {}).values()), {})
    if not page.get("videoinfo"):
        raise ValueError("Missing video metadata")
    video = page["videoinfo"][0]
    if not 0 < (video.get("duration") or 0) <= MAX_SECONDS:
        raise SkipVideo("duration")
    options = [
        f
        for f in [video, *video.get("derivatives", [])]
        if fits_720p(f)
        and (f.get("src") or f.get("url", "")).startswith(
            "https://upload.wikimedia.org/"
        )
    ]
    if not options:
        raise SkipVideo("no suitable format")
    chosen = max(options, key=lambda f: f["width"] * f["height"])
    info.pop("size", None)
    if chosen.get("size"):
        info["size"] = chosen["size"]
    info["duration"] = video["duration"]
    info["stream"] = chosen.get("src") or chosen["url"]
    return info["stream"]


def process(vid, info, path, ai):
    import pairs
    from vision import guard

    cache = ROOT / "mirror.part"
    try:
        if path.startswith("https://"):
            with fetch({}, path, True) as r, cache.open("wb") as f:
                for block in r.iter_content(1024 * 1024):
                    guard()
                    if f.tell() + len(block) > 40 * 2**30:
                        raise ValueError("oversize")
                    f.write(block)
                if info.get("size", f.tell()) != f.tell():
                    raise OSError("incomplete")
            path = cache
        return pairs.process_sources([(vid, Path(path), info)], ai, auto=True)
    finally:
        cache.unlink(missing_ok=True)


def main():
    from vision import Pause, guard

    run(
        "create table if not exists yt_mirrors(id text primary key,info text,retry real)"
    )
    ai = None
    todo = [(word, {}) for word in TERMS]
    search_at = download_at = 0
    print(
        "Started. YouTube results",
        val("select count(*) from found"),
        "registered",
        val("select count(*) from sources"),
    )
    while True:
        guard()
        now = time.time()
        if (
            todo
            and now >= search_at
            and not rows("select 1 from sources where status='ready' limit 1")
        ):
            word, cursor = todo.pop(0)
            try:
                cursor = discover(word, cursor)
                if cursor:
                    todo.append((word, cursor))
                search_at = now + 15
            except (requests.RequestException, ValueError) as e:
                print(
                    "Metadata retry",
                    word,
                    type(e).__name__,
                    getattr(getattr(e, "response", None), "status_code", None),
                )
                todo.append((word, cursor))
                search_at = now + 900
        manual = rows(
            "select * from sources where status='ready' order by rowid limit 1"
        )
        mirrors = rows(
            "select * from yt_mirrors where retry>=0 and retry<=? order by rowid limit 1",
            now,
        )
        if manual:
            r = manual[0]
            vid, path = r["id"], r["path"]
            info = {
                "day": r["day"],
                "license": r["license"],
                "title": vid,
                "label_review": "automatic",
            }
        elif mirrors and now >= download_at:
            vid, blob, _ = mirrors[0]
            info = json.loads(blob)
            path = info["url"]
            download_at = now + 60
        else:
            time.sleep(5)
            continue
        print("Source", vid)
        started = time.monotonic()
        try:
            if not manual:
                path = commons_stream(info)
            ai = process(vid, info, path, ai)
        except Pause:
            raise
        except SkipVideo as e:
            print("Skipped", vid, str(e))
            run("update yt_mirrors set retry=-2 where id=?", (vid,))
        except (OSError, ValueError, RuntimeError, requests.RequestException) as e:
            resp = getattr(e, "response", None)
            code = getattr(resp, "status_code", 0)
            print("Failed", vid, type(e).__name__, code)
            if manual:
                run(
                    "update sources set status='error',msg=? where id=?",
                    (type(e).__name__ + str(code), vid),
                )
            else:
                if code == 429:
                    delay = resp.headers.get("Retry-After", "")
                    download_at = time.time() + max(
                        3600, int(delay) if delay.isdigit() else 0
                    )
                    print(
                        "Commons download rate limit, retry after",
                        dt.datetime.fromtimestamp(download_at),
                    )
                run(
                    "update yt_mirrors set retry=? where id=?",
                    (time.time() + 7200, vid),
                )
        else:
            print(
                "Completed",
                vid,
                round(time.monotonic() - started, 2),
                "seconds",
                flush=True,
            )
            if manual:
                run("update sources set status='done' where id=?", (vid,))
            run("update yt_mirrors set retry=-1 where id=?", (vid,))


if __name__ == "__main__":
    with (ROOT / "worker.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        main()
