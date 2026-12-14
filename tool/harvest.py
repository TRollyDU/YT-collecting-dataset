"""Download one public original at a time and resume verified pairs."""

import json
import msvcrt
import subprocess
import sys
import time
from pathlib import Path

import requests

from pairs import ROOT, base, guard, manifest, work
from vision import Pause

here = Path(__file__).resolve().parent


def wait(seconds):
    print("Waiting", seconds, "seconds", flush=True)
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        guard()
        time.sleep(min(5, max(0, end - time.monotonic())))


def fetch(meta, key):
    src = meta[key]
    dest = base / "Commons" / (key + Path(src["title"]).suffix)
    if dest.exists():
        return False
    if (
        not key.isdigit()
        or not src["url"].startswith("https://upload.wikimedia.org/")
        or dest.suffix.lower() not in {".mp4", ".webm", ".ogv"}
    ):
        raise ValueError(key)
    tmp = dest.with_suffix(".part")
    guard()
    print("Fetching", key, src["size"], flush=True)
    with requests.get(
        src["url"],
        stream=True,
        timeout=90,
        headers={"User-Agent": "LSI-VideoResearch/1.0 (local research project)"},
    ) as resp:
        resp.raise_for_status()
        with tmp.open("wb") as out:
            for buf in resp.iter_content(1024**2):
                guard()
                if out.tell() + len(buf) > src["size"]:
                    raise OSError("Size exceeded")
                out.write(buf)
    if tmp.stat().st_size != src["size"]:
        raise OSError("Size mismatch")
    tmp.replace(dest)
    return True


def harvest():
    ai = None

    def process():
        nonlocal ai
        ai = work(ai)
        manifest()
        subprocess.run([sys.executable, str(here / "verify_pairs.py")], check=True)

    guard()
    process()
    for iteration in range(4):
        meta = json.loads((here / "commons.json").read_text("utf8"))
        missing = [
            k
            for k, v in meta.items()
            if k
            not in {
                "187263287",
                "193304917",
                "151248786",
                "155246762",
                "157373608",
                "169037575",
            }
            and not (base / "Commons" / (k + Path(v["title"]).suffix)).exists()
        ]
        if not missing and iteration:
            break
        missing.sort(key=lambda k: (meta[k]["label"] != "deer", meta[k]["size"]))
        for key in missing:
            try:
                if fetch(meta, key):
                    process()
            except requests.HTTPError as e:
                print(key, e.response.status_code, flush=True)
                if e.response.status_code == 429:
                    wait(
                        max(
                            90 * 2**iteration,
                            int(e.response.headers.get("Retry-After", "60")),
                        )
                    )
                    break
            except requests.RequestException as e:
                print(key, type(e).__name__, flush=True)
            wait(30)
        if iteration == 0 and not meta:
            subprocess.run(
                [sys.executable, str(here / "commons_sources.py")], check=False
            )
    print("Finished bounded harvest", flush=True)


if __name__ == "__main__":
    with (ROOT / "worker.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            harvest()
        except Pause:
            print("Paused", flush=True)
        finally:
            manifest()
