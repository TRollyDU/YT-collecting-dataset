"""Resolve explicit Commons video credits to deduplicated original sources."""

import html
import json
import re
from urllib.parse import unquote, urlsplit

from storedb import rows, run
from youtube_worker import fetch


def collect():
    titles = {}
    for vid, day, blob in rows("select id,day,links from url_batch where links!='[]'"):
        for link in json.loads(blob):
            u = urlsplit(link)
            if u.hostname != "commons.wikimedia.org":
                continue
            title = unquote(u.path).removeprefix("/wiki/").replace("_", " ")
            if (
                re.fullmatch(r"File:[^|]+\.(webm|mp4|ogv)", title, re.IGNORECASE)
                and re.search(
                    r"\b(horses?|deer|equus caballus|foals?)\b", title, re.IGNORECASE
                )
                and not re.search(r"feeding on|hunting", title, re.IGNORECASE)
            ):
                titles.setdefault(title, []).append(
                    {"url": "https://youtu.be/" + vid, "day": day}
                )
    return titles


def resolve(titles):
    if not titles:
        return
    with fetch(
        {
            "action": "query",
            "format": "json",
            "titles": "|".join(titles),
            "prop": "videoinfo",
            "viprop": "url|size|extmetadata",
        },
        "https://commons.wikimedia.org/w/api.php",
    ) as r:
        pages = r.json()["query"]["pages"]
    for pid, page in pages.items():
        if not page.get("videoinfo") or page["title"] not in titles:
            continue
        data = page["videoinfo"][0]

        def field(key, meta=data["extmetadata"]):
            return html.unescape(
                re.sub("<[^>]*>", "", meta.get(key, {}).get("value", ""))
            ).strip()

        lic = field("LicenseShortName")
        if not lic.startswith(("CC BY ", "CC BY-SA ", "CC0")) or not data[
            "url"
        ].startswith("https://upload.wikimedia.org/"):
            continue
        src = "wc" + pid
        refs = titles[page["title"]]
        info = {
            "title": page["title"],
            "day": field("DateTimeOriginal"),
            "license": lic,
            "credit": field("Artist"),
            "license_url": field("LicenseUrl"),
            "page": data["descriptionurl"],
            "url": data["url"],
            "size": data["size"],
            "credited_by": refs,
            "label_review": "automatic",
        }
        done = rows("select 1 from pair_jobs where src=? and done=1", src + "_flex3")
        if not done:
            run(
                "insert or ignore into yt_mirrors values(?,?,0)",
                (src, json.dumps(info)),
            )
        for ref in refs:
            run(
                "insert or ignore into batch_credits values(?,?)",
                (ref["url"].split("/")[-1], src),
            )
        print(src, info["day"], lic, "already processed" if done else "queued")


def queue_originals():
    run(
        "create table if not exists batch_credits(id text,src text,primary key(id,src))"
    )
    resolve(collect())


if __name__ == "__main__":
    queue_originals()
