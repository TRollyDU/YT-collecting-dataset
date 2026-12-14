"""Colab only. Public STL10 train, no private files or production exports."""

from pathlib import Path
import time, random, io, json, sys, subprocess, collections

assert Path("/content").exists() and sys.platform == "linux"
import torch

assert torch.cuda.is_available()
print("GPU", torch.cuda.get_device_name(), flush=True)
subprocess.check_call(
    [
        sys.executable,
        "-m",
        "pip",
        "install",
        "-q",
        "transformers>=4.57,<5",
        "accelerate",
        "onnx2torch",
        "kagglehub",
    ]
)
from PIL import Image
import pyarrow.parquet as pq
from huggingface_hub import hf_hub_download, list_repo_files
from transformers import AutoProcessor, Qwen3VLForConditionalGeneration

repo = "mteb/stl10"
files = [
    f
    for f in list_repo_files(repo, repo_type="dataset")
    if f.startswith("data/train-") and f.endswith("parquet")
]
pool = []
for f in files:
    data = pq.read_table(hf_hub_download(repo, f, repo_type="dataset"))
    for i, row in enumerate(data.to_pylist()):
        if row["label"] in (4, 6):
            pool.append(
                (
                    i,
                    "D" if row["label"] == 4 else "H",
                    Image.open(io.BytesIO(row["image"]["bytes"])).convert("RGB"),
                )
            )
print("POOL", len(pool), flush=True)
assert len(pool) == 1000
random.Random(20261214).shuffle(pool)
pred = {}
try:
    import kagglehub, numpy as np

    p = Path(kagglehub.model_download("google/speciesnet/pyTorch/v4.0.3a/1"))
    info = json.loads((p / "info.json").read_text())
    classes = (p / info["classifier_labels"]).read_text().splitlines()
    net = torch.load(
        p / info["classifier"], map_location="cuda", weights_only=False
    ).eval()
    with torch.inference_mode():
        for j in range(0, len(pool), 16):
            batch = pool[j : j + 16]
            x = torch.tensor(
                np.stack([np.asarray(r[2]) for r in batch]), device="cuda"
            ).permute(0, 3, 1, 2)
            x = (
                torch.nn.functional.interpolate(
                    x.float(), size=480, mode="bilinear", align_corners=False
                )
                .round()
                .byte()
                .permute(0, 2, 3, 1)
                .contiguous()
            )
            scores, idx = net(x.float() / 255.0).float().softmax(-1).max(-1)
            for (i, _, _), k, s in zip(batch, idx.tolist(), scores.tolist()):
                _, _, _, fam, g, sp, n = classes[k].lower().split(";", 6)
                if s >= 0.90:
                    if fam == "cervidae" and g and g not in ("alces", "rangifer"):
                        pred[i] = "D"
                    if g == "equus" and (
                        sp == "caballus" or n in ("horse", "domestic horse")
                    ):
                        pred[i] = "H"
    del net
    torch.cuda.empty_cache()
    print("SpeciesNet >=0.90", collections.Counter(pred.values()), flush=True)
except Exception as e:
    print("SpeciesNet unavailable", type(e).__name__, str(e)[:200], flush=True)
    pred.clear()
selected = []
for label in "DH":
    group = [r for r in pool if r[1] == label]
    group.sort(key=lambda r: r[0] not in pred)
    selected.extend(group[:100])
name = "Qwen/Qwen3-VL-2B-Instruct"
model = Qwen3VLForConditionalGeneration.from_pretrained(
    name, dtype=torch.float16, device_map={"": 0}
).eval()
processor = AutoProcessor.from_pretrained(name)
processor.tokenizer.padding_side = "left"
prompt = """Identify the animal in the photo. Reply only with two characters.
First D for deer including wapiti, H for horse or foal, X for other or unsure. Exclude donkey, zebra, mule, antelope, reindeer and moose.
Second Y if clearly a sharp real animal with head and full torso visible, no major obstruction or distracting competing subjects, suitable for a 32x32 classification image. Otherwise N. Example XN."""


def infer(batch):
    msgs = [
        [
            {
                "role": "user",
                "content": [
                    {"type": "image", "image": im.resize((224, 224))},
                    {"type": "text", "text": prompt},
                ],
            }
        ]
        for _, _, im in batch
    ]
    x = processor.apply_chat_template(
        msgs,
        tokenize=True,
        add_generation_prompt=True,
        return_dict=True,
        return_tensors="pt",
        padding=True,
    ).to("cuda")
    with torch.inference_mode():
        y = model.generate(**x, max_new_tokens=5, do_sample=False)
    return [
        "".join(s.upper().split())
        for s in processor.batch_decode(
            y[:, x.input_ids.shape[1] :], skip_special_tokens=True
        )
    ]


print("Warmup", infer(selected[:2]), flush=True)
t = time.perf_counter()
results = []
for j in range(0, 200, 16):
    batch = selected[j : j + 16]
    for (i, truth, _), s in zip(batch, infer(batch)):
        results.append((i, truth, pred.get(i, "-"), s))
    print("BATCH", json.dumps(results[j:]), flush=True)
print("SECONDS", round(time.perf_counter() - t, 3))
assert len(results) == 200
for truth in "DH":
    print(
        "COUNTS",
        truth,
        collections.Counter((p, s) for _, k, p, s in results if k == truth),
    )
