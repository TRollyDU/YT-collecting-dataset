import os
import shutil
import uuid
from pathlib import Path
from unittest.mock import Mock, patch

sandbox = Path(".test-" + uuid.uuid4().hex).resolve()
os.environ["LSI_DATA"] = str(sandbox / "Youtube")
import cv2
import numpy as np
import yt_dlp
from streamlit.testing.v1 import AppTest

import authorized as a
import batch_urls as batch
import collector
import pairs
import storedb as db

vid = "abcdefghijk"
url = "https://youtu.be/" + vid
try:
    a.check_duration({"duration": 1200})
    for info in (
        {"duration": 1201},
        {"duration": 60, "was_live": True},
        {},
        {"duration": 42899},
    ):
        try:
            a.check_duration(info)
            raise AssertionError()
        except a.SkipVideo:
            pass
    for w, h in ((1280, 720), (720, 1280)):
        formats = [
            {"width": w, "height": h, "vcodec": "avc1"},
            {"width": 1920, "height": 1080, "vcodec": "avc1"},
        ]
        assert next(a.select_format({"formats": formats})) == formats[0]
    app = AppTest.from_file("app.py").run(timeout=30)
    app.sidebar.radio[0].set_value("URL YouTube").run(timeout=30)
    assert not app.exception
    for x, approved in [(url, False), ("https://evil.com/watch?v=" + vid, True)]:
        try:
            a.enqueue(x, "test", approved)
            raise AssertionError()
        except ValueError:
            pass
    db.run(
        "insert into found values(?,?,?,?,?)",
        (vid, "2024-01-01", "test", "deer", 9999999999),
    )
    with patch("requests.get") as api:
        api.return_value.json.return_value = {
            "items": [{"id": vid, "status": {"license": "creativeCommon"}}]
        }
        assert collector.audit_license("test")
        assert not collector.audit_license("test")
        api.return_value.json.return_value = {"items": []}
        db.search("horse", 2024, 1, "test", cc=True)
        assert api.call_args.kwargs["params"]["videoLicense"] == "creativeCommon"
    assert not db.val("select count(*) from yt_allowed")
    assert batch.snapshot() == 1
    assert batch.snapshot() == 0
    with patch("requests.get") as api:
        api.return_value.json.return_value = {
            "items": [
                {
                    "id": vid,
                    "snippet": {
                        "description": "https://commons.wikimedia.org/wiki/File:Horse.webm"
                    },
                }
            ]
        }
        assert batch.scan("test")
        assert db.val("select stage from url_progress") == "review_link"
    assert not db.val("select count(*) from yt_allowed")
    assert batch.approve("cc", "test", True) == 1
    assert batch.approve("all", "test", True) == 0
    assert a.enqueue(url + "\n" + vid, "test", True) == 0
    path = sandbox / "input.mp4"
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 5, (400, 400))
    frame = np.random.default_rng(7).integers(0, 255, (400, 400, 3), dtype=np.uint8)
    for i in range(10):
        w.write(frame)
    w.release()

    def fixture(self, url, download):
        assert url == "https://www.youtube.com/watch?v=" + vid
        self.params["enable_file_urls"] = True
        return self.process_ie_result(
            {
                "id": vid,
                "title": "demo",
                "upload_date": "20240101",
                "url": path.as_uri(),
                "ext": "mp4",
                "height": 400,
                "width": 400,
                "duration": 2,
                "vcodec": "h264",
                "acodec": "none",
            },
            download=True,
        )

    with patch.object(yt_dlp.YoutubeDL, "extract_info", fixture):
        a.tick()
    assert db.val("select status from yt_allowed") == "queued"
    db.run(
        "insert into found values(?,?,?,?,?)",
        (
            "game1234567",
            "2025-11-02",
            "Deer ghost in Fortnite #shorts",
            "deer",
            9999999999,
        ),
    )
    assert a.enqueue("game1234567", "test", True) == 1
    a.skip_games()
    assert db.val("select status from yt_allowed where id='game1234567'") == "skipped"
    assert not a.GAME.search("Deer on trail camera #wildlife")
    assert a.enqueue("next1234567\nlast1234567", "test", True) == 2
    with patch.object(a, "download", return_value=(path, "2025-11-01")) as downloader:
        a.tick()
        a.tick()
        downloader.assert_called_once_with("next1234567")
    assert db.val("select count(*) from yt_allowed where status='queued'") == 2
    db.run("delete from yt_allowed where id in ('next1234567','last1234567')")
    db.run("delete from sources where id='next1234567'")
    file = Path(db.val("select path from sources"))
    ai = Mock()
    ai.detect.return_value = [
        ("horse", {"bbox": [0.4, 0.4, 0.2, 0.2], "conf": 0.95, "score": 0.99})
    ]
    pairs.process_sources([(vid, file, {})], ai, auto=True)
    assert db.val("select count(*) from pairs") == 1
    db.run("update sources set status='done'")
    a.tick()
    assert not file.exists() and path.exists()
    assert db.val("select stage from url_progress") == "done"
    assert len(list(sandbox.rglob("*.png"))) == 2
    print("PASS URL, CC, media, pair, cleanup")
finally:
    db.DB.close()
    shutil.rmtree(sandbox, ignore_errors=True)
