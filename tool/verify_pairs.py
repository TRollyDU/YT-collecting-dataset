"""Verify pair names, pixels, metadata and create a visual index for inspection."""

import hashlib
import json
from pathlib import Path

from PIL import Image, ImageDraw

base = Path(__file__).resolve().parents[1] / "dataset"
items = [
    json.loads(line) for line in (base / "pairs.jsonl").read_text("utf8").splitlines()
]
assert len({r["stem"] for r in items}) == len(items)
sources = {}
for label in ("deer", "horse"):
    stems = {r["stem"] for r in items if r["label"] == label}
    for kind in ["crop", "resize"]:
        files = {
            p.stem.removesuffix("_" + kind) for p in (base / kind / label).glob("*.png")
        }
        assert stems == files, (label, kind, stems ^ files)
    print(label, len(stems))
sheet = (
    Image.new("RGB", (960, 136 * ((min(100, len(items)) + 5) // 6)), "white")
    if items
    else None
)
for i, r in enumerate(items):
    label = r["label"]
    stem = r["stem"]
    sources[stem.rsplit("_", 2)[0]] = r["source"]
    with (
        Image.open(base / "crop" / label / (stem + "_crop.png")) as crop,
        Image.open(base / "resize" / label / (stem + "_resize.png")) as small,
    ):
        assert (
            crop.width == crop.height
            and crop.mode == small.mode == "RGB"
            and small.size == (32, 32)
        )
        assert (
            small.tobytes()
            == crop.resize(
                (32, 32), Image.Resampling.LANCZOS, reducing_gap=2.0
            ).tobytes()
        )
        assert hashlib.sha256(small.tobytes()).hexdigest() == r["hash"]
        if i < 100:
            xy = (i % 6 * 160, i // 6 * 136)
            sheet.paste(crop.resize((116, 116)), xy)
            sheet.paste(small, (xy[0] + 118, xy[1]))
            ImageDraw.Draw(sheet).text(
                (xy[0], xy[1] + 117),
                f"{i + 1} {label} {r['timestamp']:.2f}s",
                fill="black",
            )
if sheet:
    sheet.save(base / "preview.jpg", quality=90)
else:
    empty = Image.new("RGB", (480, 70), "white")
    ImageDraw.Draw(empty).text((15, 24), "No approved pairs yet.", fill="black")
    empty.save(base / "preview.jpg")
with (base / "credits.txt").open("w", encoding="utf8") as f:
    print(
        "Frames cropped and resized to 32x32. Derivatives retain the corresponding source license. See pairs.jsonl for timestamps.",
        file=f,
    )
    for k, v in sources.items():
        print(
            k,
            *(
                v.get(a, "")
                for a in ("title", "credit", "day", "page", "license", "license_url")
            ),
            sep="\n",
            end="\n\n",
            file=f,
        )
