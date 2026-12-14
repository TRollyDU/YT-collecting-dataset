"""Read-only checks for the active download batch, every 15 minutes."""

import ctypes
import msvcrt
import shutil
import sqlite3
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / "dataset" / "Youtube"
PERIOD = 900


def busy(name):
    with (ROOT / name).open("rb") as f:
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        except PermissionError:
            return True
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        return False


def check(previous):
    db = sqlite3.connect(
        (ROOT / "state.sqlite").as_uri() + "?mode=ro", uri=True, timeout=10
    )
    try:
        counts = dict(
            db.execute("select stage,count(*) from url_progress group by stage")
        )
        stats = tuple(
            db.execute(
                "select key,n from stats where key in ('detector_s','classifier_s') order by key"
            )
        )
        queued = db.execute(
            "select count(*) from yt_allowed where status='queued'"
        ).fetchone()[0]
    finally:
        db.close()
    active = (
        counts.get("waiting", 0)
        + counts.get("ready", 0)
        + counts.get("running", 0)
        + queued
    )
    if not active:
        return "FINISHED", None
    if (ROOT / "pause").exists():
        return "PAUSED", None
    if shutil.disk_usage(ROOT).free < 20 * 2**30:
        return "Ổ đĩa còn dưới 20 GiB.", None
    if not busy("worker.lock"):
        return "Tiến trình xử lý ảnh đã dừng.", None
    if not busy("authorized.lock"):
        return "Tiến trình tải video đã dừng.", None
    sizes = []
    for file in (ROOT / "authorized").glob("*.part"):
        try:
            with file.open("rb") as f:
                sizes.append((file.name, f.seek(0, 2)))
        except (FileNotFoundError, PermissionError):
            continue
    current = (counts.get("done", 0), stats, sorted(sizes), counts.get("error", 0))
    if previous and current[0] == previous[0] and current[1] == previous[1]:
        if current[3] - previous[3] >= 3:
            return "Tải lỗi liên tiếp, không có video hoàn tất trong 15 phút.", current
        if current[2] == previous[2]:
            return (
                "Không thấy tiến triển trong 15 phút. Kiểm tra fast.log và prefetch.log.",
                current,
            )
    return "OK", current


def alert(message):
    title = "LSI • Kiểm tra thu ảnh"
    response = ctypes.c_ulong()
    return ctypes.windll.wtsapi32.WTSSendMessageW(
        None,
        -1,
        title,
        len(title.encode("utf-16-le")),
        message,
        len(message.encode("utf-16-le")),
        0x30,
        120,
        ctypes.byref(response),
        False,
    )


def main():
    previous = last = None
    start = time.time()
    for index in range(9):
        try:
            status, previous = check(previous)
        except (OSError, sqlite3.Error) as error:
            status = "Không đọc được trạng thái tool: " + type(error).__name__
        next_check = start + (index + 1) * PERIOD
        print(time.strftime("%Y-%m-%d %H:%M:%S"), status, flush=True)
        if status == "FINISHED":
            break
        if status not in ("OK", "PAUSED") and status != last and not alert(status):
            print("Windows alert unavailable", flush=True)
        last = status
        if index == 8:
            print("Monitoring complete after 2 hours", flush=True)
            break
        print("Next", time.strftime("%H:%M:%S", time.localtime(next_check)), flush=True)
        time.sleep(max(0, next_check - time.time()))


if __name__ == "__main__":
    with (HERE / "watch_pipeline.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        main()
