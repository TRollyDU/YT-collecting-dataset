import json
import sys
import time
from pathlib import Path

import requests

from storedb import ROOT

db = json.loads(Path(__file__).with_name("commons.json").read_text("utf8"))
folder = ROOT.parent / "Commons"
folder.mkdir(parents=True, exist_ok=True)
for key in sys.argv[1:]:
    item = db[key]
    assert item["url"].startswith("https://upload.wikimedia.org/")
    dest = folder / (key + Path(item["title"]).suffix)
    if dest.exists():
        continue
    temp = dest.with_suffix(".part")
    try:
        with requests.get(
            item["url"],
            timeout=50,
            stream=True,
            headers={"User-Agent": "LSI-VideoResearch/1.0 (local research project)"},
        ) as r:
            if r.status_code == 429:
                print(
                    "Rate limit, retry-after:", r.headers.get("Retry-After"), flush=True
                )
                break
            r.raise_for_status()
            with temp.open("wb") as f:
                for chunk in r.iter_content(1024 * 1024):
                    f.write(chunk)
        if temp.stat().st_size != item["size"]:
            raise ValueError("Incomplete")
        temp.replace(dest)
        print(dest, flush=True)
    except Exception as exc:
        print(exc, flush=True)
    time.sleep(30)
