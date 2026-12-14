"""Extract corresponding PNGs. No Ollama or Qwen. CPU or DirectML."""

import os

os.environ["CUDA_VISIBLE_DEVICES"] = ""
import hashlib
import io
import json
from pathlib import Path

import cv2
import imagehash
import numpy as np
from PIL import Image
from skimage.metrics import structural_similarity

from storedb import ROOT, rows, run
from vision import AI, encode, frames, guard

base = ROOT.parent
for kind in ("crop", "resize"):
    for label in ("deer", "horse"):
        (base / kind / label).mkdir(exist_ok=True, parents=True)

run(
    """create table if not exists pairs(hash text primary key,src text,stem text,label text,ph text,info text)"""
)
run("create index if not exists pairs_src on pairs(src)")
run("create table if not exists pair_jobs(src text primary key,pos real,done int)")


INTERVAL = 4
schema = "(hash text primary key,src text,stem text,label text,ph text,info text,crop blob,small blob)"
run("begin immediate")
try:
    run("create table if not exists candidates" + schema)
    if any(
        r["unique"] and r["origin"] == "u"
        for r in rows("pragma index_list(candidates)")
    ):
        run("alter table candidates rename to single_candidates")
        run("create table candidates" + schema)
        run("insert into candidates select * from single_candidates")
        run("drop table single_candidates")
    run("create index if not exists candidates_src on candidates(src)")
    run("commit")
except Exception:
    run("rollback")
    raise


def distinct(a, b):
    t, ph, small = a
    u, qh, other = b
    if abs(t - u) < 3 or (int(ph, 16) ^ int(qh, 16)).bit_count() <= 13:
        return False
    x, y = (np.asarray(z.convert("L")) for z in (small, other))
    return (
        structural_similarity(x, y, data_range=255) < 0.78
        and structural_similarity(x[8:24, 8:24], y[8:24, 8:24], data_range=255) < 0.80
    )


def previous(src):
    result = []
    for r in rows(
        "select info,ph,stem,label,null small from pairs where src=? union all select info,ph,stem,label,small from candidates where src=?",
        src,
        src,
    ):
        file = (
            io.BytesIO(r["small"])
            if r["small"]
            else base / "resize" / r["label"] / (r["stem"] + "_resize.png")
        )
        with Image.open(file) as im:
            result.append((json.loads(r["info"])["timestamp"], r["ph"], im.copy()))
    return result


def geometry(im, d):
    x, y, w, h = [a * b for a, b in zip(d["bbox"], im.size * 2)]
    if (
        min(w, h) < 24
        or d["conf"] < 0.70
        or d["score"] < 0.9
        or max(w, h) > 3 * min(w, h)
    ):
        return
    if min(x, y, im.width - x - w, im.height - y - h) < 2:
        return
    n = min(round(2.5 * max(w, h)), min(im.size))
    if n < 1.2 * max(w, h):
        return
    left, top = round(x + (w - n) / 2), round(y + (h - n) / 2)
    left = min(max(0, left), im.width - n)
    top = min(max(0, top), im.height - n)
    return left, top, left + n, top + n


def candidate(im, d, label, src, t, source):
    box = geometry(im, d)
    if box is None:
        return
    crop = im.crop(box).convert("RGB")
    gray = np.asarray(crop.convert("L").resize((192, 192)))[58:134, 58:134]
    sharp = cv2.Laplacian(gray, cv2.CV_64F).var()
    if sharp < 18 or not 20 < gray.mean() < 242:
        return
    small = crop.resize((32, 32), Image.Resampling.LANCZOS, reducing_gap=2.0)
    if np.asarray(small).std() < 3:
        return
    key = hashlib.sha256(small.tobytes()).hexdigest()
    ph = str(imagehash.phash(small))
    if rows(
        "select 1 from pairs where hash=? union all select 1 from old where hash=? union all select 1 from candidates where hash=?",
        key,
        key,
        key,
    ):
        return
    if any(
        (int(p[0], 16) ^ int(ph, 16)).bit_count() <= 8
        for p in rows("select ph from pairs union all select ph from candidates")
    ):
        return
    stem = f"{src}_{round(t * 1e6):014}_{key[:12]}"
    info = {
        "source": source,
        "timestamp": t,
        "box": box,
        "detection": d,
        "scale": crop.width / max(d["bbox"][2] * im.width, d["bbox"][3] * im.height),
        "frame_size": im.size,
    }
    quality = d["conf"] * d["score"] + 0.1 * min(1, sharp / 500)
    return quality, (key, src, stem, label, ph, json.dumps(info)), crop, small


def review_candidate(key, accept, *, refresh=True):
    run("begin immediate")
    try:
        r = run("select * from candidates where hash=?", (key,)).fetchone()
        if r is None:
            raise ValueError("Ảnh đã được duyệt")
        if accept:
            for kind, col in (("crop", "crop"), ("resize", "small")):
                path = base / kind / r["label"] / (r["stem"] + "_" + kind + ".png")
                tmp = path.with_suffix(".part")
                tmp.write_bytes(r[col])
                tmp.replace(path)
            run("insert into pairs values(?,?,?,?,?,?)", tuple(r)[:6])
        run("delete from candidates where hash=?", (key,))
        run("commit")
    except Exception:
        run("rollback")
        raise
    if refresh:
        manifest()


def manifest():
    path = base / "pairs.jsonl"
    with path.with_suffix(".tmp").open("w", encoding="utf8") as out:
        for r in rows("select * from pairs"):
            print(
                json.dumps(
                    dict(
                        stem=r["stem"],
                        label=r["label"],
                        hash=r["hash"],
                        **json.loads(r["info"]),
                    ),
                    ensure_ascii=False,
                ),
                file=out,
            )
    path.with_suffix(".tmp").replace(path)


def work(ai=None):
    sources = []
    meta = Path(__file__).with_name("commons.json")
    if meta.exists():
        for key, item in json.loads(meta.read_text("utf8")).items():
            path = base / "Commons" / (key + Path(item["title"]).suffix)
            if path.is_file():
                sources.append(("wc" + key, path, item))
    for r in rows("select * from sources"):
        path = Path(r["path"])
        if path.is_file():
            sources.append(
                (
                    r["id"],
                    path,
                    {"license": r["license"], "day": r["day"], "title": path.name},
                )
            )
    return process_sources(sources, ai)


def process_sources(sources, ai=None, auto=False):
    if not sources:
        print("No source files")
        return
    import torch

    torch.set_num_threads(6)
    if ai is None:
        from detector_runtime import configure

        ai = AI(with_qwen=False)
        configure(ai.det)
    for src, path, source in sorted(sources, key=lambda s: s[1].stat().st_size):
        job_id = src + "_flex3"
        job = rows("select pos,done from pair_jobs where src=?", job_id)
        if job and job[0][1]:
            continue
        prior = previous(src)
        best = []
        sampled = 0
        eligible = 0
        print("Processing", src, flush=True)
        for t, im in frames(path, -1, interval=INTERVAL, fixed=True):
            guard()
            sampled += 1
            detections = list(ai.detect(im))
            if len({label for label, _ in detections}) != 1:
                continue
            viable = [(label, d) for label, d in detections if geometry(im, d)]
            if not viable:
                continue
            label, d = max(
                viable,
                key=lambda pair: (
                    pair[1]["bbox"][2] * pair[1]["bbox"][3] * pair[1]["conf"]
                ),
            )
            if source.get("label", label) != label:
                continue
            item = candidate(im, d, label, src, t, source)
            if not item:
                continue
            eligible += 1
            sig = (t, item[1][4], item[3])
            if any(not distinct(sig, x) for x in prior):
                continue
            conflicts = [i for i, (_, x) in enumerate(best) if not distinct(sig, x)]
            if any(best[i][0][0] >= item[0] for i in conflicts) or len(conflicts) > 1:
                continue
            if conflicts:
                best.pop(conflicts[0])
            best.append((item, sig))
        print(
            "sampled", sampled, "eligible", eligible, "selected", len(best), flush=True
        )
        for (_, meta, crop, small), _ in best:
            run(
                "insert into candidates values(?,?,?,?,?,?,?,?)",
                (*meta, encode(crop), encode(small)),
            )
            if auto:
                review_candidate(meta[0], True, refresh=False)
                print("Saved", meta[2], flush=True)
            else:
                print("Review", meta[2], flush=True)
        run("insert or replace into pair_jobs values(?,?,1)", (job_id, -1))
        manifest()
    print([tuple(x) for x in rows("select label,count(*) from pairs group by label")])
    return ai


if __name__ == "__main__":
    import msvcrt

    with (ROOT / "worker.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            work()
        finally:
            manifest()
