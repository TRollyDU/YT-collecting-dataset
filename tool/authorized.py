"""Queue only individually authorized YouTube IDs for the existing pair worker."""

import datetime as dt
import msvcrt
import re
import time
from urllib.parse import parse_qs, urlsplit

from storedb import ROOT, connections, register, rows, run

CACHE = ROOT / "authorized"
MAX_SECONDS = 20 * 60
GAME = re.compile(
    r"\b(?:fortnite|minecraft|roblox|rdr2?|red dead redemption|gta[56v]?|skyrim|"
    r"thehunter|call of the wild game|deeeer simulator|deer simulator|"
    r"horse simulator|star stable|wildcraft|animal crossing|fnaf|pokemon|"
    r"gameplay|walkthrough|gaming|video games?|ps[45]|xbox|gamer)\b"
    r"|#(?:fortnite|minecraft|roblox|gaming|gameplay|rdr2|gta5|thehunter)"
    r"|マイクラ|マインクラフト|フォートナイト|我的世界|로블록스|마인크래프트",
    re.IGNORECASE,
)


def skip_games():
    rejected = [
        (vid,)
        for vid, title in rows("""select a.id,f.title from yt_allowed a
        join found f using(id) where a.status='waiting'""")
        if GAME.search(title or "")
    ]
    if rejected:
        run("begin immediate")
        try:
            connections.db.executemany(
                "update yt_allowed set status='skipped',msg='game title' where id=? and status='waiting'",
                rejected,
            )
            run("commit")
        except Exception:
            run("rollback")
            raise
    print("Filtered game titles", len(rejected), flush=True)


class SkipVideo(ValueError):
    pass


def fits_720p(fmt):
    short, long = sorted((fmt.get("width") or 0, fmt.get("height") or 0))
    return 0 < short <= 720 and long <= 1280


def select_format(ctx):
    eligible = [
        fmt
        for fmt in ctx["formats"]
        if fits_720p(fmt)
        and fmt.get("vcodec") not in (None, "none")
        and not fmt.get("has_drm")
    ]
    if not eligible:
        raise SkipVideo("no suitable format")
    yield max(
        reversed(eligible),
        key=lambda f: (min(f["width"], f["height"]), f.get("acodec") == "none"),
    )


def check_duration(info):
    if (
        info.get("is_live")
        or info.get("was_live")
        or info.get("live_status")
        in ("is_live", "was_live", "post_live", "is_upcoming")
    ):
        raise SkipVideo("livestream")
    duration = info.get("duration")
    if not duration or not 0 < duration <= MAX_SECONDS:
        raise SkipVideo(f"duration {duration}s")


def video_id(text):
    vid = text.strip()
    u = urlsplit(vid)
    if u.scheme == "https":
        if u.hostname == "youtu.be":
            vid = u.path.lstrip("/")
        elif u.hostname in ("youtube.com", "www.youtube.com", "m.youtube.com"):
            if u.path == "/watch":
                vid = parse_qs(u.query).get("v", [""])[0]
            elif u.path.startswith("/shorts/"):
                vid = u.path.removeprefix("/shorts/")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{11}", vid):
        raise ValueError("Cần URL YouTube hoặc ID video hợp lệ")
    return vid


def enqueue(text, evidence, approved):
    if not approved or not evidence.strip():
        raise ValueError("Cần xác nhận và ghi rõ quyền tải và tái sử dụng.")
    ids = {video_id(x) for x in text.splitlines() if x.strip()}
    if not ids:
        raise ValueError("Thiếu URL")
    return sum(
        run(
            """insert into yt_allowed(id,evidence) select ?,?
        where not exists(select 1 from sources where id=?)
        on conflict(id) do update set evidence=excluded.evidence,status='waiting',msg=''
        where status='error'""",
            (vid, evidence.strip(), vid),
        ).rowcount
        for vid in ids
    )


def download(vid):
    import imageio_ffmpeg
    import yt_dlp

    from vision import guard

    CACHE.mkdir(exist_ok=True)
    vid = video_id(vid)
    if not rows("select 1 from yt_allowed where id=? and status='waiting'", vid):
        raise ValueError("Unauthorized")

    def check(info, *, incomplete=False):
        if GAME.search(info.get("title") or ""):
            raise SkipVideo("game title")
        if incomplete:
            return
        check_duration(info)
        if not fits_720p(info):
            raise SkipVideo("resolution")
        if info.get("id") != vid or not info.get("upload_date"):
            raise ValueError("Invalid video")
        day = dt.date.fromisoformat(info["upload_date"])
        if (
            not dt.date(2023, 1, 1)
            <= day
            <= min(dt.date.today(), dt.date(2026, 12, 31))
        ):
            raise ValueError("Date outside range")
        print(
            "Selected",
            vid,
            info["width"],
            "x",
            info["height"],
            info["duration"],
            "s",
            flush=True,
        )

    def progress(data):
        guard()
        if data.get("downloaded_bytes", 0) > 4 * 2**30:
            raise ValueError("Oversize")

    opts = {
        "outtmpl": str(CACHE / (vid + ".%(ext)s")),
        "format": select_format,
        "noplaylist": True,
        "quiet": True,
        "noprogress": True,
        "js_runtimes": {"node": {}},
        "max_filesize": 4 * 2**30,
        "socket_timeout": 30,
        "retries": 2,
        "fragment_retries": 2,
        "skip_unavailable_fragments": False,
        "match_filter": check,
        "progress_hooks": [progress],
        "ffmpeg_location": imageio_ffmpeg.get_ffmpeg_exe(),
        "cachedir": False,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info("https://www.youtube.com/watch?v=" + vid, download=True)
        if not info:
            raise ValueError("No video")
        check_duration(info)
        path = next(
            (
                p
                for p in CACHE.glob(vid + ".*")
                if p.suffix in (".mp4", ".mkv", ".webm") and p.stat().st_size
            ),
            None,
        )
        if not path:
            raise ValueError("Missing video")
        return path, dt.date.fromisoformat(info["upload_date"]).isoformat()


def cleanup(vid):
    for p in CACHE.glob(video_id(vid) + ".*"):
        if p.is_file():
            p.unlink()


def tick():
    for (
        vid,
        status,
    ) in rows("""select a.id,s.status from yt_allowed a join sources s on a.id=s.id
        where a.status='queued' and s.status in ('done','error','extracted')"""):
        cleanup(vid)
        run("update yt_allowed set status=? where id=?", (status, vid))
        print(vid, status)
    if rows("select 1 from yt_allowed where status='queued' limit 1 offset 1"):
        return
    pending = rows(
        """select a.id,a.evidence,f.title from yt_allowed a left join found f on f.id=a.id
        where a.status='waiting'
        order by (f.title like '%#shorts%' and (f.title like '%deer%' or f.title like '%horse%')) desc,
        a.rowid limit 1"""
    )
    if not pending:
        return
    vid, evidence, title = pending[0]
    from yt_dlp.utils import DownloadError

    try:
        if GAME.search(title or ""):
            raise SkipVideo("game title")
        print("Downloading", vid)
        path, day = download(vid)
        run("begin immediate")
        try:
            if not register(vid, day, evidence, str(path)):
                raise ValueError("Already registered")
            run("update yt_allowed set status='queued' where id=?", (vid,))
            run("commit")
        except Exception:
            run("rollback")
            raise
        print("Queued", vid)
    except SkipVideo as e:
        cleanup(vid)
        run("update yt_allowed set status='skipped',msg=? where id=?", (str(e), vid))
        print("Skipped", vid, str(e))
    except (DownloadError, ValueError, OSError) as e:
        cleanup(vid)
        run(
            "update yt_allowed set status='error',msg=? where id=?",
            (type(e).__name__, vid),
        )
        print("Failed", vid, type(e).__name__)
        if "429" in str(e):
            time.sleep(3600)


if __name__ == "__main__":
    from vision import Pause, guard

    with (ROOT / "authorized.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        print("Ready for authorized URLs")
        skip_games()
        while True:
            try:
                guard()
                tick()
            except Pause:
                time.sleep(30)
            time.sleep(5)
