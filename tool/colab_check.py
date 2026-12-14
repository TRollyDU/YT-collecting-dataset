"""Colab GPU only. With no inputs, run a smoke test on a public example."""

from pathlib import Path
import json, sys, subprocess, time
print("Checking Colab GPU...",flush=True)

if not Path("/content").is_dir() or sys.platform != "linux":
    raise SystemExit("Run inside a Google Colab GPU runtime only.")
import torch

if not torch.cuda.is_available():
    raise SystemExit("Choose a Colab GPU runtime (T4). CPU fallback disabled.")
print(torch.cuda.get_device_name(), "Installing dependencies...",flush=True)
subprocess.run(
    [
        sys.executable,
        "-m",
        "pip",
        "install",
        "-q",
        "transformers>=4.57,<5",
        "accelerate",
    ],
    check=True,
)
from transformers import AutoProcessor, Qwen3VLForConditionalGeneration
from PIL import Image
import requests, io

name = "Qwen/Qwen3-VL-2B-Instruct"
print("Loading",name,flush=True)
model = Qwen3VLForConditionalGeneration.from_pretrained(
    name, dtype=torch.float16, device_map={"": 0}
).eval()
processor = AutoProcessor.from_pretrained(name)
images = sorted(Path("/content/lsi").glob("*.jpg"))
demo = not images
if demo:
    r = requests.get(
        "https://raw.githubusercontent.com/pjreddie/darknet/master/data/horses.jpg",
        timeout=45,
    )
    r.raise_for_status()
    images = [Path("/content/sample.jpg")]
    images[0].write_bytes(r.content)
results = []
for file in images:
    im = Image.open(file).convert("RGB")
    im.thumbnail((768, 768))
    msg = [
        {
            "role": "user",
            "content": [
                {"type": "image", "image": im},
                {
                    "type": "text",
                    "text": "Classify the main animal. Reply with just deer, horse, other or uncertain. Exclude donkey, zebra, mule, antelope, reindeer, moose, toys and artwork.",
                },
            ],
        }
    ]
    data = processor.apply_chat_template(
        msg,
        tokenize=True,
        add_generation_prompt=True,
        return_dict=True,
        return_tensors="pt",
    ).to("cuda")
    t = time.perf_counter()
    with torch.inference_mode():
        output = model.generate(**data, max_new_tokens=12, do_sample=False)
    answer = (
        processor.decode(output[0, data.input_ids.shape[1] :], skip_special_tokens=True)
        .strip()
        .lower()
    )
    result = {
        "file": file.name,
        "label": answer if answer in ("deer", "horse", "other") else "uncertain",
        "seconds": round(time.perf_counter() - t, 3),
    }
    results.append(result)
    print(result, flush=True)
Path("/content/results.json").write_text(json.dumps(results, indent=2))
if demo:
    assert results[0]["label"] == "horse", "Sample did not pass"
