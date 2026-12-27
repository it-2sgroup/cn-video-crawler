"""Chạy crawler nhiều đợt liên tiếp cho tới khi đủ N video (mặc định 1000) hoặc hết nguồn.

Ví dụ:
    python -X utf8 -u cn_video_crawler/run_until_target.py --preset vslg_can_ban --target 1000

Cách làm:
  1. Chạy preset gốc ở các trang tìm kiếm 2, 3, 4... (trang 1 đã chạy trước đó nếu có) tới khi đợt nào thêm quá ít.
  2. Hết nguồn thì mở rộng từ khóa bằng gợi ý tìm kiếm thật (Baidu / Bilibili / 360), chỉ giữ cụm
     đúng chủ đề (lọc bằng must_contain_core / must_contain_action của preset), bỏ cụm đã dùng, rồi chạy
     các cụm mới ở trang 1, 2, 3.
  3. Dừng khi đủ target, hoặc khi mở rộng từ khóa nhiều vòng liên tiếp không ra gì, hoặc quá --max-hours.
Chống trùng dùng chung crawl_history.json của crawler nên không tải lại link cũ.
Dữ liệu phụ (preset tạm, log từng đợt, báo cáo) nằm ở <CN_CRAWLER_DATA>\\auto\\<preset>\\.
"""
import argparse
import ctypes
import glob
import json
import os
import subprocess
import sys
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from config import LOCAL_WORK_DIR  # noqa: E402

CRAWLER = os.path.join(HERE, "vertical_crawler.py")

STEMS = [
    "洗衣机排污口", "洗衣机滤网", "洗衣机污垢", "洗衣机泡沫", "洗衣机杂质", "洗衣机黑垢", "洗衣机霉菌", "洗衣机水垢",
    "洗衣机脏", "滚筒洗衣机脏", "波轮洗衣机脏", "洗衣机内筒脏", "洗衣机底座", "洗衣机污槽", "洗衣机过滤袋", "洗衣机排污管",
    "洗衣机清洗视频", "洗衣机清洗全过程", "洗衣机深度清洁", "洗衣机除垢", "洗衣机自洁", "洗衣机槽清洗", "洗衣机黑水",
    "洗衣机脏水", "洗衣机油污", "洗衣机絮状物", "洗衣机黑色碎屑", "洗衣机漂浮物", "洗衣机沉淀物", "洗衣机污泥",
    "洗衣机胶圈", "洗衣机洗出", "洗衣机里面有", "洗衣机倒出", "洗衣机捞出",
]
SUFFIXES = ["", "视频", "实拍", "全过程", "对比", "太脏了", "怎么办", "刚洗完", "真实", "震惊"]
NO_WORDS = ["怎么拆", "拆卸", "拆开", "教程", "图解", "修", "平衡", "晃动", "不排水", "不甩", "牌子", "质量", "价格", "多少钱",
            "推荐", "排行", "购买", "品牌", "型号", "代码", "说明书", "电路", "主板", "电机", "皮带", "安装", "租", "二手",
            "小天鹅", "海尔", "美的", "西门子", "LG", "松下", "格力", "博世", "卡萨帝", "三星", "小米", "老管家", "滴露",
            "威猛", "沫檬", "水卫士", "电视剧", "电影", "动漫", "歌曲", "小说", "招聘", "加盟", "培训", "上门", "电话", "收费",
            "图片", "视频播放", "下载", "漏水", "在哪", "作用", "原理", "哪个好"]


def keep_awake():
    """Xin Windows đừng ngủ khi tiến trình này còn chạy (chỉ có hiệu lực trong tiến trình)."""
    try:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)  # CONTINUOUS | SYSTEM_REQUIRED
    except Exception:
        pass


def count_mp4(d):
    return len(glob.glob(os.path.join(d, "*.mp4")))


def log(msg, fh):
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    fh.write(line + "\n")
    fh.flush()


def crawler_running():
    """Có tiến trình vertical_crawler.py nào đang chạy (do lần chạy khác) không."""
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'vertical_crawler[.]py' } | Select-Object -ExpandProperty ProcessId"],
            capture_output=True, text=True, timeout=30).stdout.strip()
        return bool(out)
    except Exception:
        return False


def suggest(word):
    from curl_cffi import requests as creq
    res = []
    jobs = [
        ("https://suggestion.baidu.com/su?wd=%s&action=opensearch&ie=utf-8", lambda r: r.json()[1]),
        ("https://s.search.bilibili.com/main/suggest?term=%s", lambda r: [x["value"] for x in r.json()["result"]["tag"]]),
        ("https://sug.so.360.cn/suggest?encodein=utf-8&encodeout=utf-8&format=json&word=%s", lambda r: [x["word"] for x in r.json()["result"]]),
    ]
    for url, parse in jobs:
        try:
            r = creq.get(url % urllib.parse.quote(word), impersonate="chrome", timeout=10)
            res += parse(r)
        except Exception:
            pass
        time.sleep(0.15)
    return res


def expand_queries(preset, used, round_idx, want=60):
    """Lấy gợi ý tìm kiếm cho một lát (stem x suffix) mới, lọc đúng chủ đề, bỏ cụm đã dùng."""
    cores = preset.get("must_contain_core") or []
    acts = preset.get("must_contain_action") or []
    bad = list(preset.get("exclude_terms") or []) + NO_WORDS
    new = []
    # mỗi vòng dùng một nhóm stem khác nhau, và quay lại với hậu tố khác
    per = 7
    start = (round_idx * per) % len(STEMS)
    stems = [STEMS[(start + i) % len(STEMS)] for i in range(per)]
    sufs = SUFFIXES[round_idx % len(SUFFIXES):] + SUFFIXES[:round_idx % len(SUFFIXES)]
    for st in stems:
        for sf in sufs[:4]:
            for v in suggest(st + sf):
                v = v.strip()
                if not (5 <= len(v) <= 22) or v in used or v in new:
                    continue
                if cores and not any(c in v for c in cores):
                    continue
                if acts and not any(a in v for a in acts):
                    continue
                if any(b and b in v for b in bad):
                    continue
                new.append(v)
        if len(new) >= want:
            break
    return new[:want]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--preset", required=True, help="tên preset trong presets/ (không đuôi .json)")
    ap.add_argument("--target", type=int, default=1000)
    ap.add_argument("--wave-size", type=int, default=250, help="số video mới tối đa mỗi đợt")
    ap.add_argument("--min-gain", type=int, default=10, help="đợt thêm ít hơn số này coi là cạn nguồn ở nhóm từ khóa đó")
    ap.add_argument("--max-pages", type=int, default=6, help="trang tìm kiếm tối đa cho một nhóm từ khóa")
    ap.add_argument("--max-expand-rounds", type=int, default=40)
    ap.add_argument("--dead-expand-rounds", type=int, default=3, help="dừng khi ngần ấy vòng mở rộng liên tiếp không thêm video nào")
    ap.add_argument("--max-hours", type=float, default=12.0)
    args = ap.parse_args()

    keep_awake()
    ppath = os.path.join(REPO, "presets", args.preset + ".json")
    preset = json.load(open(ppath, encoding="utf-8"))
    out_dir = preset["output_dir"]
    work = os.path.join(LOCAL_WORK_DIR, "auto", args.preset)
    os.makedirs(work, exist_ok=True)
    fh = open(os.path.join(work, "progress.log"), "a", encoding="utf-8")
    t0 = time.time()
    used = set(preset.get("queries", []))
    wave_no = 0

    def total():
        return count_mp4(out_dir)

    def run_wave(preset_arg, page, label):
        nonlocal wave_no
        keep_awake()
        wave_no += 1
        before = total()
        remaining = args.target - before
        if remaining <= 0:
            return 0
        n = min(args.wave_size, remaining)
        logf = os.path.join(work, f"wave{wave_no:03d}_{label}_p{page}.log")
        log(f"Đợt {wave_no} [{label} trang {page}] bắt đầu: có {before}/{args.target}, tải tối đa {n}", fh)
        with open(logf, "w", encoding="utf-8") as lf:
            subprocess.run([sys.executable, "-X", "utf8", "-u", CRAWLER, "--preset", preset_arg,
                            "--max-new", str(n), "--page-start", str(page)],
                           stdout=lf, stderr=subprocess.STDOUT, cwd=REPO)
        after = total()
        log(f"Đợt {wave_no} xong: +{after - before} video, tổng {after}/{args.target}", fh)
        return after - before

    # chờ đợt chạy tay (nếu có) xong để không đụng nhau
    while crawler_running():
        log("Đang có một đợt crawler khác chạy, chờ...", fh)
        time.sleep(60)

    def out_of_time():
        return (time.time() - t0) / 3600 > args.max_hours

    # Giai đoạn 1: preset gốc, các trang 2..max-pages
    for page in range(2, args.max_pages + 1):
        if total() >= args.target or out_of_time():
            break
        gain = run_wave(args.preset, page, "goc")
        if gain < args.min_gain:
            log(f"Preset gốc trang {page} chỉ thêm {gain} video, chuyển sang mở rộng từ khóa", fh)
            break

    # Giai đoạn 2: mở rộng từ khóa
    dead = 0
    for r in range(args.max_expand_rounds):
        if total() >= args.target or out_of_time() or dead >= args.dead_expand_rounds:
            break
        new_q = expand_queries(preset, used, r)
        log(f"Vòng mở rộng {r + 1}: lấy được {len(new_q)} từ khóa mới", fh)
        if not new_q:
            dead += 1
            continue
        used |= set(new_q)
        tmp = dict(preset)
        tmp["queries"] = new_q
        tmp["name"] = f"{preset.get('name', args.preset)}_auto{r + 1}"
        tpath = os.path.join(work, f"auto_round{r + 1:02d}.json")
        json.dump(tmp, open(tpath, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        round_gain = 0
        for page in range(1, 4):
            if total() >= args.target or out_of_time():
                break
            gain = run_wave(tpath, page, f"mr{r + 1}")
            round_gain += gain
            if gain < args.min_gain:
                break
        dead = dead + 1 if round_gain == 0 else 0

    final = total()
    reason = ("ĐỦ MỤC TIÊU" if final >= args.target else
              "HẾT GIỜ" if out_of_time() else "HẾT NGUỒN (mở rộng từ khóa không ra thêm video)")
    log(f"KẾT THÚC: {final}/{args.target} video — {reason}. Thư mục: {out_dir}", fh)
    json.dump({"preset": args.preset, "target": args.target, "total": final, "reason": reason,
               "hours": round((time.time() - t0) / 3600, 2), "waves": wave_no, "used_queries": len(used)},
              open(os.path.join(work, "report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)


if __name__ == "__main__":
    main()
