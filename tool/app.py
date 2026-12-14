import csv
import io
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import requests
import streamlit as st
from PIL import Image

from authorized import enqueue
from collector import ingest
from storedb import (
    GOAL,
    ROOT,
    TERMS,
    connections,
    expire,
    finish,
    register,
    rows,
    run,
    seal,
    search,
    val,
)

st.set_page_config(page_title="LSI • YouTube", layout="wide")
st.title("LSI  /  Hươu và ngựa")
st.caption(f"{ROOT}   •   Trống {shutil.disk_usage(ROOT).free / 2**30:.1f} GiB")
expire()


def launch(*args, key=None, script="collector.py"):
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    if key:
        env["YOUTUBE_API_KEY"] = key
    with (ROOT / "worker.log").open("a", encoding="utf-8") as log:
        subprocess.Popen(
            [sys.executable, "-u", script, *args],
            cwd=Path(__file__).parent,
            stdout=log,
            stderr=log,
            env=env,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    st.info("Đã gửi lệnh. Xem nhật ký ở mục Xử lý.")


def search_key():
    from youtube_key import api_key

    try:
        saved = api_key()
    except (OSError, ValueError, RuntimeError, KeyError):
        saved = ""
    if saved:
        st.caption("Đã có khóa YouTube trên máy. Để trống để dùng khóa này.")
    return st.text_input("YouTube Data API key", type="password").strip() or saved


def table(sql):
    st.dataframe([dict(r) for r in rows(sql)], width="stretch")


page = st.sidebar.radio(
    "Điều hướng", ["Tổng quan", "Nguồn", "Xử lý", "Duyệt mẫu", "Xuất", "URL YouTube"]
)
st.sidebar.button("Cập nhật")
if page == "URL YouTube":
    from batch_urls import approve, snapshot

    st.subheader("Video hươu và ngựa 2023–2026")
    st.write("URL trong lô", val("select count(*) from url_batch"))
    table("select stage,count(*) videos from url_progress group by stage")
    if st.button("Bổ sung kết quả tìm kiếm mới vào lô"):
        st.success(f"Đã thêm {snapshot()} URL")
        launch(script="batch_urls.py")
    if rows("select 1 from sqlite_master where type='table' and name='batch_credits'"):
        st.caption(
            "Video gốc được dẫn trong mô tả. Ngày của bản gốc có thể sớm hơn ngày đăng YouTube."
        )
        table("""select c.id,c.src,case when j.done=1 then 'done'
            when m.retry>0 then 'retry' else 'queued' end as stage
            from batch_credits c left join pair_jobs j on j.src=c.src||'_flex3'
            left join yt_mirrors m on m.id=c.src""")
    with st.expander("Tải hàng loạt theo quyền đã có"), st.form("batch"):
        group = st.radio("Phạm vi", ["Creative Commons", "Tất cả URL trong lô"])
        scope = "cc" if group == "Creative Commons" else "all"
        evidence = st.text_input("Căn cứ quyền tải áp dụng cho nhóm này")
        consent = st.checkbox(
            "Tôi có chấp thuận tải của YouTube và quyền tái sử dụng cho toàn bộ nhóm đã chọn."
        )
        if st.form_submit_button("Chuyển nhóm đã xác nhận sang tải nền"):
            try:
                added = approve(scope, evidence, consent)
                st.success(f"Đã chuyển {added} URL sang tải nền")
            except ValueError as e:
                st.error(str(e))
    with st.expander("Link ngoài trong mô tả, có thể là tài liệu tham khảo"):
        table("select id,links from url_progress where stage='review_link' limit 200")
    key = search_key()
    if st.button(
        "Kiểm tra giấy phép và tìm thêm Creative Commons", disabled=not key.strip()
    ):
        launch("cc", "all", key=key.strip())
    st.caption(
        "Khóa chỉ dùng để tra cứu. Có thể nhập trực tiếp URL bên dưới mà không cần khóa."
    )
    st.write(
        "Đã kiểm tra",
        val("select count(*) from yt_license"),
        "• Creative Commons",
        val("select count(*) from yt_license where kind='creativeCommon'"),
    )
    table("""select day,title,'https://youtu.be/'||id url from found join yt_license using(id)
        where kind='creativeCommon' order by day desc limit 200""")
    with st.form("urls"):
        links = st.text_area("URL hoặc ID video được phép tải, mỗi dòng một video")
        proof = st.text_input(
            "Căn cứ cho phép tải và tái sử dụng áp dụng cho các URL trên"
        )
        approved = st.checkbox(
            "Tôi có quyền tái sử dụng và có chấp thuận bằng văn bản của YouTube cho việc tải các video này qua ứng dụng."
        )
        if st.form_submit_button("Thêm vào hàng đợi tải"):
            try:
                st.success(f"Đã thêm {enqueue(links, proof, approved)} video")
            except ValueError as e:
                st.error(str(e))
    st.caption(
        "CC cho biết quyền tái sử dụng. Nếu có file gốc hoặc link trực tiếp của chủ video, dùng mục Nguồn."
    )
    table("select id,status,msg from yt_allowed order by rowid desc limit 100")
    st.code(str(ROOT.parent / "crop") + "\n" + str(ROOT.parent / "resize"))
elif page == "Tổng quan":
    if rows("select 1 from sqlite_master where type='table' and name='pairs'"):
        st.subheader("Cặp ảnh đã duyệt")
        table("select label,count(*) pairs from pairs group by label")
    if rows("select 1 from sqlite_master where type='table' and name='candidates'"):
        st.write(
            "Ảnh chờ kiểm tra đầu và thân trong Duyệt mẫu",
            val("select count(*) from candidates"),
        )
    st.info(
        "Mặc định chỉ cắt ảnh. Ảnh chưa có nhãn nằm trong unverified, không tính vào số ảnh đã duyệt bên dưới."
    )
    st.metric(
        "Video đã cắt", val("select count(*) from sources where status='extracted'")
    )
    stats = dict(run("select * from stats"))
    for col, (k, v) in zip(st.columns(2), GOAL.items()):
        n = val(
            "select count(*) from pics join batches on batch=id where label=? and state='pass' and vote is not 'bad'",
            k,
        )
        col.metric(k, f"{n:,} / {v:,}")
        col.progress(min(1.0, n / v))
        done = val("select count(*) from sources where status='done'")
        kept = val(
            "select coalesce(sum(n),0) from totals join batches on batch=id where label=? and state!='fail'",
            k,
        )
        col.caption(
            f"{kept:,} ảnh gồm cả lô đang chờ • {kept / done:.2f} ảnh/video"
            if done
            else "Chờ video đầu tiên hoàn tất"
        )
        if kept and done and stats.get("elapsed_s"):
            days = max(0, v - kept) * stats["elapsed_s"] / kept / 86400
            col.caption(
                f"Ước tính còn {days:,.1f} ngày chạy liên tục nếu giữ nguyên sản lượng, chưa tính thời gian duyệt."
            )
    table("select status,count(*) videos from sources group by status")
    table(
        "select id,label,state,count(*) total,sum(vote='pending') pending,sum(vote='bad') errors from batches join pics on batch=id group by id"
    )
    st.write(
        "Ảnh ứng viên / giờ",
        round(
            val("select count(*) from pics") * 3600 / max(stats.get("elapsed_s", 0), 1),
            2,
        ),
    )
    st.json(stats)
elif page == "Nguồn":
    key = search_key()
    q = st.selectbox(
        "Từ khóa",
        [q for pair in TERMS for q in pair.split("|")],
        accept_new_options=True,
    )
    y = st.selectbox("Năm", [2026, 2025, 2024, 2023])
    m = st.number_input("Tháng", 1, 12)
    if st.button("Tìm trang tiếp", disabled=not key):
        try:
            st.success(f"{search(q, y, m, key)} video mới")
        except (
            ValueError,
            RuntimeError,
            requests.RequestException,
            sqlite3.Error,
        ) as e:
            st.error(str(e))
    if st.button("Tự tìm 10 trang", disabled=not key):
        launch("discover", "10", key=key)
    if st.button("Tìm nền cả hai lớp 2023–2026", disabled=not key.strip()):
        launch("discover", "all", key=key.strip())
    st.caption(
        "Tìm nền sẽ tiếp tục khi có hạn mức. Để cắt ảnh, thêm video gốc hoặc link trực tiếp được phép ở dưới."
    )
    table(
        "select id,day,title,query,'https://youtu.be/'||id url from found order by ts desc limit 100"
    )
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["id", "day", "license", "path"])
    w.writerows(
        run("select id,day,'','' from found where id not in (select id from sources)")
    )
    st.download_button("Danh sách chờ cấp nguồn", out.getvalue(), "sources.csv")
    st.caption(
        "Chỉ nhập video được phép. Xác nhận ngày đăng UTC, điền giấy phép và đường dẫn file tuyệt đối hoặc HTTPS trực tiếp của chủ video."
    )
    with st.form("manual"):
        fields = [
            st.text_input(k)
            for k in [
                "Video ID",
                "Ngày YYYY-MM-DD",
                "Giấy phép / bằng chứng",
                "File hoặc link trực tiếp",
            ]
        ]
        file = st.file_uploader("Hoặc CSV gồm id,day,license,path", type="csv")
        ok = st.checkbox("Tôi có quyền xử lý và sử dụng các video này")
        if st.form_submit_button("Thêm vào hàng đợi") and ok:
            try:
                st.success(
                    ingest(io.StringIO(file.getvalue().decode("utf-8-sig")))
                    if file
                    else register(*fields)
                )
            except (
                ValueError,
                OSError,
                KeyError,
                csv.Error,
                sqlite3.Error,
                TypeError,
            ) as e:
                st.error(str(e))
elif page == "Xử lý":
    st.subheader("Cắt theo con vật và gán nhãn")
    st.caption(
        "Quét mỗi 4 giây và giữ mọi ảnh khác biệt đạt chuẩn. Ưu tiên cắt 2,5×, cho phép giảm đến 1,2× nếu thiếu biên. Hàng đợi nền tự lưu ảnh. Với chế độ duyệt tay, kiểm tra đầu, thân và ảnh 32×32 trong Duyệt mẫu. Không dùng Qwen."
    )
    st.code(str(ROOT.parent / "crop") + "\n" + str(ROOT.parent / "resize"))
    if st.button("Chạy / tiếp tục tạo cặp ảnh"):
        (ROOT / "pause").unlink(missing_ok=True)
        launch(script="pairs.py")
    st.divider()
    st.subheader("Chỉ cắt ảnh · không chạy AI trên máy")
    st.caption(
        "Tối đa 50 ảnh/video. PNG 32×32 cắt giữa và JPG toàn cảnh để kiểm tra trên Colab. Chưa xác minh nhãn."
    )
    st.code(str(ROOT / "unverified"))
    notebook = Path(__file__).with_name("LSI_Colab.ipynb")
    if notebook.exists():
        st.download_button(
            "Tải notebook kiểm tra tùy chọn trên Colab",
            notebook.read_bytes(),
            notebook.name,
        )
        st.link_button("Mở Google Colab", "https://colab.research.google.com/")
    st.write(
        "Video đã cắt", val("select count(*) from sources where status='extracted'")
    )
    if not val("select count(*) from sources"):
        st.info(
            "Chưa có file video. Bạn có thể nhập trực tiếp file dưới đây. Danh sách YouTube chỉ chứa thông tin video."
        )
    local = st.text_input("Đường dẫn tuyệt đối tới file video bạn được phép sử dụng")
    if st.button("Thêm file để cắt", disabled=not local):
        import hashlib

        path = Path(local.strip().strip('"'))
        if path.is_file() and path.suffix.lower() in (
            ".mp4",
            ".mkv",
            ".webm",
            ".avi",
            ".mov",
            ".m4v",
        ):
            key = (
                "local_" + hashlib.sha256(str(path.resolve()).encode()).hexdigest()[:16]
            )
            run(
                "insert or ignore into sources(id,path,status) values(?,?,'ready')",
                (key, str(path.resolve())),
            )
            st.success(key)
        else:
            st.error("Kiểm tra lại đường dẫn file video.")
    limit = st.number_input("Số video tối đa mỗi lượt", 1, 200000, 100)
    if st.button("Chạy / tiếp tục"):
        launch("run", str(limit))
    if st.button("Tạm dừng"):
        (ROOT / "pause").touch()
    if st.button("Đưa video lỗi về hàng đợi"):
        run("update sources set status='ready' where status='error'")
    table(
        "select id,day,status,pos,msg from sources order by status='running' desc,rowid desc limit 100"
    )
    if (ROOT / "worker.log").exists():
        with (ROOT / "worker.log").open("rb") as log:
            log.seek(max(0, log.seek(0, 2) - 3000))
            st.code(log.read().decode(errors="replace"))
elif page == "Duyệt mẫu":
    st.subheader("Kiểm tra từng ảnh từ video")
    if rows("select 1 from sqlite_master where type='table' and name='candidates'"):
        pending = rows("select * from candidates order by rowid limit 1")
        if pending:
            from pairs import review_candidate

            p = pending[0]
            st.write(p["label"], p["stem"])
            left, right = st.columns(2)
            left.image(p["crop"], caption="Khung cắt gốc", width="stretch")
            right.image(
                Image.open(io.BytesIO(p["small"])).resize(
                    (256, 256), Image.Resampling.NEAREST
                ),
                caption="32×32 phóng lớn",
            )
            st.warning(
                "Loại nếu chỉ có thân, khuất đầu, cụt thân, sai loài, trùng cảnh hoặc khó nhận ra ở 32×32."
            )
            for accept, text in (
                (False, "Loại ảnh"),
                (True, "Đầu và thân rõ, đúng loài và không trùng — lưu cặp"),
            ):
                if st.button(text, key=str(accept) + p["hash"]):
                    review_candidate(p["hash"], accept)
                    subprocess.run(
                        [
                            sys.executable,
                            str(Path(__file__).with_name("verify_pairs.py")),
                        ],
                        check=True,
                    )
                    st.rerun()
        else:
            st.info("Không có ảnh chờ duyệt.")
    for b, label, state in rows(
        "select * from batches where state in ('open','review')"
    ):
        st.subheader(f"Lô {b} · {label}")
        if state == "open":
            if st.button(f"Chốt sớm lô {b} để duyệt"):
                seal(b)
                st.rerun()
            continue
        sample = rows(
            "select hash,png,preview from pics where batch=? and vote='pending' limit 16",
            b,
        )
        if not sample:
            finish(b)
            st.rerun()
        st.write(
            "Còn", val("select count(*) from pics where batch=? and vote='pending'", b)
        )
        st.caption(
            "Trái sang phải — cắt 1,5×, cắt 2,5×, PNG thực tế phóng lớn. Đánh dấu ảnh sai hoặc khó nhận dạng."
        )
        with st.form(f"audit{sample[0][0]}"):
            votes = []
            for i, (h, png, preview) in enumerate(sample):
                if i % 2 == 0:
                    col, pair = st.columns(2)
                else:
                    col = pair
                a = Image.open(io.BytesIO(preview))
                strip = Image.new("RGB", (3 * 160, 160))
                for j, img in enumerate(
                    [a.crop((51, 51, 205, 205)), a, Image.open(io.BytesIO(png))]
                ):
                    strip.paste(
                        img.resize(
                            (160, 160),
                            Image.Resampling.NEAREST
                            if j == 2
                            else Image.Resampling.LANCZOS,
                        ),
                        (160 * j, 0),
                    )
                col.image(strip, width="stretch")
                votes.append(
                    ("bad" if col.checkbox("Loại " + h[:8], key=h) else "ok", h)
                )
            if st.form_submit_button("Xác nhận đã kiểm từng ảnh trên trang"):
                connections.db.executemany(
                    "update pics set vote=? where hash=? and vote='pending'", votes
                )
                finish(b)
                st.rerun()
else:
    st.write("Chỉ xuất lô đạt kiểm định. Mỗi lần xuất tạo bản đầy đủ mới.")
    if st.button("Xuất TAR và Parquet"):
        launch("export")
    st.write([str(p) for p in (ROOT / "exports").glob("*/manifest.txt")])
