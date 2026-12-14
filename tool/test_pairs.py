import os, uuid, shutil
from pathlib import Path
from unittest.mock import patch, Mock

sandbox = Path(".test-" + uuid.uuid4().hex).resolve()
os.environ["LSI_DATA"] = str(sandbox / "Youtube")
import pairs as p
from storedb import DB, val
import numpy as np
from PIL import Image

try:
    rng = np.random.default_rng(20)
    im = Image.fromarray(rng.integers(0, 255, (400, 400, 3), dtype=np.uint8))
    d = {"bbox": [0.4, 0.4, 0.2, 0.2], "conf": 0.95, "score": 0.99}
    assert p.geometry(im, d) == (100, 100, 300, 300)
    assert p.geometry(im, {**d, "bbox": [0.2, 0.2, 0.6, 0.6]}) == (0, 0, 400, 400)
    assert p.geometry(im, {**d, "bbox": [0.05, 0.4, 0.2, 0.2]}) == (0, 100, 200, 300)
    assert p.geometry(im, {**d, "bbox": [0.279427, 0.375, 0.527344, 0.623611]}) is None
    assert p.geometry(im, {**d, "bbox": [0, 0.4, 0.2, 0.2]}) is None
    file = sandbox / "sample.mp4"
    file.touch()
    p.run("insert into sources(id,path,status) values('demo',?,'ready')", (str(file),))
    ai = Mock()
    ai.detect.side_effect = [
        [("deer", d), ("deer", d)],
        [("deer", d)],
        [("deer", {**d, "conf": 0.96})],
    ]
    with patch.object(p, "frames", return_value=enumerate([im] * 3)):
        p.work(ai)
        p.work(ai)
    assert val("select count(*) from candidates") == 1
    assert val("select count(*) from pairs") == 0
    assert p.candidate(im, d, "deer", "other", 3, {}) is None
    key = val("select hash from candidates")
    p.review_candidate(key, True)
    assert val("select count(*) from pairs") == 1
    assert p.candidate(im, d, "deer", "demo", 5, {}) is None
    assert len(list(sandbox.rglob("*.png"))) == 2
    # A rerun with one already accepted image can keep more distinct poses.
    p.run("update pair_jobs set done=0")
    clips = [
        Image.fromarray(rng.integers(0, 255, (400, 400, 3), dtype=np.uint8))
        for i in range(4)
    ]
    samples = [
        (3, clips[0]),
        (7, clips[1]),
        (11, clips[1].point(lambda x: x + 1)),
        (14, clips[2]),
        (20, clips[3]),
    ]
    ai.detect.side_effect = None
    ai.detect.return_value = [("deer", d)]
    with patch.object(p, "frames", return_value=samples):
        p.work(ai)
    assert val("select count(*) from candidates") == 3
    assert [x[0] for x in p.previous("demo")] == [2, 7, 14, 20]
    for r in p.rows("select hash from candidates"):
        p.review_candidate(r[0], True)
    assert val("select count(*) from pairs") == 4
    assert len(list(sandbox.rglob("*.png"))) == 8
    print(
        "PASS adaptive crop, 4 separated images, near-duplicate rejection, review and resume"
    )
finally:
    DB.close()
    shutil.rmtree(sandbox, ignore_errors=True)
