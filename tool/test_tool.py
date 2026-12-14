import os
import tarfile
import unittest
import uuid
from unittest.mock import patch

os.environ["LSI_DATA"] = os.path.abspath(".test-" + uuid.uuid4().hex)
import numpy as np
from PIL import Image

import vision as v
from storedb import DB, ROOT, export, finish, register, run, seal, val


class Tests(unittest.TestCase):
    def test_failed_batch(self):
        run("insert into batches values(-1,'deer','open')")
        DB.executemany(
            "insert into pics(hash,batch) values(?,-1)", [(str(i),) for i in range(520)]
        )
        seal(-1)
        self.assertEqual(val("select count(*) from pics where vote='pending'"), 500)
        run(
            "update pics set vote='bad' where hash in (select hash from pics where vote='pending' limit 2)"
        )
        run("update pics set vote='ok' where vote='pending'")
        finish(-1)
        self.assertEqual(val("select state from batches where id=-1"), "fail")
        self.assertEqual(v.counts("deer"), 0)
        run("delete from pics where batch=-1")
        run("delete from batches where id=-1")
        run("delete from totals where batch=-1")

    def test_gate(self):
        self.assertEqual(v.classify("i;m;o;cervidae;cervus;canadensis;elk"), "deer")
        self.assertEqual(v.classify("i;m;o;equidae;equus;caballus;horse"), "horse")
        self.assertFalse(v.classify("i;m;o;equidae;equus;asinus;donkey"))
        self.assertFalse(v.agrees({}, "horse"))
        self.assertFalse(v.crop(Image.new("RGB", (100, 100)), [0, 0, 0.3, 0.3], 2.5))
        with self.assertRaises(ValueError):
            register("abcdefghijk", "2022-05-04", "CC", "bad")

    def test_video(self):
        path = ROOT / "demo.avi"
        w = v.cv2.VideoWriter(
            str(path), v.cv2.VideoWriter_fourcc(*"MJPG"), 10, (320, 240)
        )
        rng = np.random.default_rng(5)
        for i in range(30):
            w.write(rng.integers(0, 255, (240, 320, 3), dtype=np.uint8))
        w.release()
        frames = list(v.frames(path, -1))
        self.assertGreaterEqual(len(frames), 2)
        self.assertTrue(all(t > 1 for t, _ in v.frames(path, 1)))
        src = "test1234567"
        self.assertTrue(register(src, "2024-01-01", "fixture", str(path)))
        from collector import work

        with (
            patch.object(v, "AI", side_effect=AssertionError("Local AI started")),
            patch.object(v, "verify", side_effect=AssertionError("Qwen called")),
        ):
            work(1)
        files = list((ROOT / "unverified" / src).glob("*.png"))
        self.assertTrue(files)
        self.assertTrue(files[0].with_suffix(".jpg").exists())
        with Image.open(files[0]) as sample:
            self.assertEqual(sample.size, (32, 32))
        self.assertEqual(val("select count(*) from pics"), 0)
        self.assertEqual(val("select status from sources where id=?", src), "extracted")
        d = {"bbox": [0.4, 0.4, 0.2, 0.2]}
        vote = {k: k not in ["occluded", "ambiguous"] for k in v.fields}
        vote["label"] = "horse"
        with patch.object(v, "verify", return_value=vote):
            self.assertTrue(v.save(src, 0, "horse", d, frames[0][1]))
            self.assertFalse(v.save(src, 1, "horse", d, frames[0][1]))
        self.assertFalse(list(export().glob("*.tar")))
        seal(1)
        run("update pics set vote='ok'")
        finish(1)
        dest = export()
        with tarfile.open(next(dest.glob("*.tar"))) as t:
            im = Image.open(t.extractfile(t.getmembers()[0]))
            self.assertEqual(im.size, (32, 32))
            self.assertEqual(im.mode, "RGB")
        self.assertTrue(next(dest.glob("*.parquet")).stat().st_size)

    def test_ui(self):
        from streamlit.testing.v1 import AppTest

        a = AppTest.from_file("app.py", default_timeout=30).run()
        self.assertFalse(a.exception)
        for page in a.radio[0].options:
            a.radio[0].set_value(page).run()
            self.assertFalse(a.exception)


if __name__ == "__main__":
    try:
        unittest.main()
    finally:
        import gc
        import shutil

        DB.close()
        gc.collect()
        shutil.rmtree(os.environ["LSI_DATA"], ignore_errors=True)
