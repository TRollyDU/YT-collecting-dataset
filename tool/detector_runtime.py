"""Local MegaDetector ONNX export, parity and latency checks."""

import json
import statistics
import sys
import time
from pathlib import Path

import torch

HERE = Path(__file__).resolve().parent
MODEL = HERE / "weights" / "megadetector.onnx"
REPORT = HERE / "detector_bench.json"
GPU_DUTY = 0.35


def session(provider):
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = 6
    options.enable_mem_pattern = False
    options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    if provider not in ort.get_available_providers():
        raise RuntimeError(provider)
    engine = ort.InferenceSession(
        str(MODEL), sess_options=options, providers=[provider]
    )
    engine.disable_fallback()
    if engine.get_providers()[0] != provider:
        raise RuntimeError("Provider unavailable")
    return engine


class Adapter:
    def __init__(self, model, provider, duty=1.0):
        self.original = model
        self.engine = session(provider)
        self.duty = duty if provider == "DmlExecutionProvider" else 1.0
        self.next_run = 0.0
        self.calls = 0
        self.busy_seconds = 0.0
        self.start = time.monotonic()

    def __call__(self, tensor, augment=False):
        if self.engine is not None:
            try:
                delay = self.next_run - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
                start = time.monotonic()
                result = self.engine.run(None, {"images": tensor.contiguous().numpy()})[
                    0
                ]
                end = time.monotonic()
                self.next_run = start + (end - start) / self.duty
                self.calls += 1
                self.busy_seconds += end - start
                if self.duty < 1 and self.calls % 10 == 0:
                    print(
                        "DirectML inference time share",
                        round(self.busy_seconds / (end - self.start), 3),
                        self.calls,
                        flush=True,
                    )
                return (torch.from_numpy(result),)
            except Exception as e:  # noqa: BLE001
                print("ONNX failed, using PyTorch", type(e).__name__, flush=True)
                self.engine = None
        return self.original(tensor, augment=augment)


def configure(detector):
    if MODEL.exists() and REPORT.exists():
        try:
            report = json.loads(REPORT.read_text())
            provider = report["selected"]
            if provider != "torch" and report["mtime"] == MODEL.stat().st_mtime_ns:
                detector.model = Adapter(detector.model, provider, duty=GPU_DUTY)
                print(
                    "MegaDetector",
                    provider,
                    "target duty",
                    detector.model.duty,
                    flush=True,
                )
                return
        except Exception as e:  # noqa: BLE001
            print("ONNX initialization failed", type(e).__name__, flush=True)
    print("MegaDetector PyTorch", flush=True)


def export(model):
    model.model[-1].dynamic = True
    model.model[-1].export = True
    temp = MODEL.with_suffix(".tmp")
    torch.onnx.export(
        model,
        torch.zeros(1, 3, 384, 640),
        str(temp),
        dynamo=False,
        input_names=["images"],
        output_names=["boxes"],
        opset_version=17,
        dynamic_axes={"images": {2: "height", 3: "width"}, "boxes": {1: "predictions"}},
    )
    temp.replace(MODEL)
    print("Exported", MODEL.stat().st_size, flush=True)


def benchmark(det):
    from vision import frames

    images = []
    for name in ("131219648.webm", "141254251.webm"):
        stream = frames(HERE.parent / "dataset" / "Commons" / name, -1, interval=2)
        for _ in range(3):
            images.append(next(stream)[1])
        stream.close()
    images.extend(
        [
            im.crop(
                (
                    im.width // 2 - im.height // 4,
                    0,
                    im.width // 2 + im.height // 4,
                    im.height,
                )
            )
            for im in images[:3]
        ]
    )
    inputs = [det.preprocess(im) for im in images]
    print("Inputs", [x.arr.shape for x in inputs])
    orig = det.model
    results = {}
    for backend in ("torch", "DmlExecutionProvider", "CPUExecutionProvider"):
        try:
            det.model = orig if backend == "torch" else Adapter(orig, backend)
            det.predict("warmup", inputs[0])
            timings = []
            records = []
            for x in inputs:
                start = time.perf_counter()
                preds = det.predict("bench", x)["detections"]
                timings.append(time.perf_counter() - start)
                records.append([d for d in preds if d["conf"] >= 0.6])
                print(backend, round(timings[-1], 3), len(records[-1]), flush=True)
            if backend != "torch" and det.model.engine is None:
                raise RuntimeError("fell back")
            if backend == "torch":
                baseline = records
            parity = all(
                len(a) == len(b)
                and all(
                    p["category"] == q["category"]
                    and abs(p["conf"] - q["conf"]) < 0.01
                    and max(abs(i - j) for i, j in zip(p["bbox"], q["bbox"])) < 0.01
                    for p, q in zip(a, b)
                )
                for a, b in zip(baseline, records)
            )
            results[backend] = {
                "times": timings,
                "mean": statistics.mean(timings),
                "parity": parity,
            }
            print(backend, results[backend], flush=True)
        except Exception as e:
            if backend == "torch":
                raise
            print("Failed", backend, str(e)[:500], flush=True)
        finally:
            det.model = orig
    best = min(
        (k for k, v in results.items() if v["parity"]), key=lambda k: results[k]["mean"]
    )
    if results[best]["mean"] > results["torch"]["mean"] * 0.90:
        best = "torch"
    REPORT.write_text(
        json.dumps(
            {"selected": best, "mtime": MODEL.stat().st_mtime_ns, "results": results},
            indent=2,
        )
    )
    print("Selected", best)


if __name__ == "__main__":
    from vision import AI

    torch.set_num_threads(6)
    model = AI(with_qwen=False).det
    if "export" in sys.argv:
        export(model.model)
    else:
        benchmark(model)
