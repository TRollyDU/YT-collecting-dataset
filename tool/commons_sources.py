"""Collect provenance for reusable video originals, without calling YouTube."""

import html
import json
import re
import time
from pathlib import Path

import requests

out = Path(__file__).resolve().parent / "commons.json"
found = json.loads(out.read_text("utf8")) if out.exists() else {}


def relevant(title):
    return not re.search(
        r"deer dance|morris dance|cosplay|fairytale|saddler|pony show|my little pony|horsepower|horse racing|horse drawn",
        title,
        re.IGNORECASE,
    )


found = {k: v for k, v in found.items() if relevant(v["title"])}
for label, keywords in [
    ("deer", ["deer", "sika", "wapiti", "muntjac", "Cervus"]),
    ("horse", ["horses", "horse", "pony", "foal", "Equus ferus"]),
]:
    for word in keywords:
        time.sleep(10)
        r = requests.get(
            "https://commons.wikimedia.org/w/api.php",
            params={
                "action": "query",
                "format": "json",
                "generator": "search",
                "gsrsearch": "filetype:video intitle:" + word,
                "gsrsort": "create_timestamp_desc",
                "gsrnamespace": 6,
                "gsrlimit": 50,
                "prop": "imageinfo",
                "iiprop": "url|extmetadata|size|timestamp",
            },
            headers={"User-Agent": "LSI-VideoResearch/1.0 (local research project)"},
            timeout=45,
        )
        if r.status_code == 429:
            raise SystemExit("Commons metadata rate limit")
        if not r.ok:
            print(r.status_code)
            continue
        data = r.json()
        for page in data.get("query", {}).get("pages", {}).values():
            if not page.get("imageinfo"):
                continue
            if not relevant(page["title"]):
                continue
            i = page["imageinfo"][0]
            m = i.get("extmetadata", {})

            def field(k, m=m):
                return html.unescape(
                    re.sub("<[^>]*>", "", m.get(k, {}).get("value", ""))
                ).strip()

            day = field("DateTimeOriginal")
            year = re.search(r"\b(20[0-9]{2})\b", day)
            lic = field("LicenseShortName")
            if (
                not year
                or not 2023 <= int(year[1]) <= 2026
                or not lic.startswith(("CC BY ", "CC BY-SA ", "CC0"))
            ):
                continue
            if not re.search(
                r"deer|cervus|wapiti|muntjac|horse|pony|foal|equus ferus|sika deer",
                page["title"],
                re.IGNORECASE,
            ):
                continue
            if i["size"] > 250 * 2**20 or not page["title"].lower().endswith(
                (".webm", ".ogv", ".mp4")
            ):
                continue
            if re.search(
                r"game|animation|statue|zebra|reindeer|mouse deer|carousel|seahorse|chestnut tree|horse fly|festival|race|parade|railway|cartoon|carriage|toy |riding|lorry|ballet",
                page["title"],
                re.IGNORECASE,
            ):
                continue
            found[str(page["pageid"])] = {
                "title": page["title"],
                "label": label,
                "url": i["url"],
                "page": i["descriptionurl"],
                "day": day,
                "license": lic,
                "license_url": field("LicenseUrl"),
                "credit": field("Artist"),
                "size": i["size"],
            }
        print(word, len(found), data.get("error", ""), flush=True)
        out.with_suffix(".new").write_text(json.dumps(found, indent=2), "utf8")
        out.with_suffix(".new").replace(out)
