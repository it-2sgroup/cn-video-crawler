"""No-Login Group 1 (Baidu Haokan vodVideoHW, Weibo H5 API, Ixigua) & Group 2 (OEM Factory 1688 / E-Commerce) Vertical 9:16 Crawler."""
import argparse
import concurrent.futures
import copy
import json
import os
import random
import re
import shutil
import sys
import time
import urllib.parse
import uuid
from collections import defaultdict

if __package__ is None or __package__ == "":
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests
from curl_cffi import requests as creq
from ddgs import DDGS
from videodl.modules.sources.haokan import HaokanVideoClient
from videodl.modules.sources.weibo import WeiboVideoClient
from videodl.modules.common import CommonVideoClientBuilder

from cn_video_crawler import config
from cn_video_crawler.dedup import DedupManager
from cn_video_crawler.analyzer import analyze_heuristic, sanitize_slug
from cn_video_crawler.discovery import VideoCandidate
from cn_video_crawler.downloader import DownloadedMedia, stream_download_file
from cn_video_crawler.vertical_crawler import (
    ACTIVE_TOPIC,
    PF_DISPLAY,
    configure_topic_profile,
    discover_bilibili_vertical,
    download_bilibili_mp4,
    is_strict_vslg_relevant,
    probe_video_vertical,
    rebuild_vertical_csv,
    strip_html,
)

G1G2_STAGING = os.path.join(config.LOCAL_WORK_DIR, "staging_g1g2_nologin")
HAOKAN_RE = re.compile(r"https?://(?:www\.)?haokan\.baidu\.com/v(?:/|\?(?:[^\s\"'<>]*&)?vid=)(\d{12,24})")
WEIBO_RE = re.compile(r"(1034:\d{12,24})")
IXIGUA_RE = re.compile(r"https?://(?:www\.|m\.)?ixigua\.com/(?:video/)?(\d{15,22})(?:[/?#]|$)")

HAOKAN_PORTRAIT_QUERIES = [
    "竖屏 清洗洗衣机", "短视频 洗衣机槽清洁剂", "小视频 洗衣机污垢", "沉浸式洗洗衣机",
    "洗衣机洗出紫菜", "洗衣机泡腾片实测", "滚筒洗衣机胶圈除霉", "波轮洗衣机清洗",
    "出租屋洗洗衣机", "过碳酸钠洗洗衣机", "爆炸盐洗洗衣机", "三年没洗的洗衣机",
    "老管家洗衣机清洁剂", "水卫仕洗衣机清洁剂", "沫檬洗衣机清洁剂", "活力28洗衣机内筒净",
]

OEM_FACTORY_ECOM_QUERIES = [
    "洗衣机槽清洁剂厂家", "洗衣机清洁剂源头厂家", "洗衣机泡腾片厂家", "洗衣机清洁片代加工",
    "洗衣机泡腾片源头工厂", "洗衣机清洁剂工厂实拍", "1688洗衣机槽清洁剂", "淘宝洗衣机清洁剂测评",
    "拼多多洗衣机清洁剂", "京东洗衣机槽清洁剂", "平价洗衣机槽清洁剂", "洗衣机槽清洁剂横评",
    "网易严选洗衣机槽清洁剂", "京东京造洗衣机槽清洁剂", "蔬果园洗衣机槽清洁剂", "简境洗衣机槽清洁剂",
    "植护洗衣机槽清洁剂", "超能洗衣机槽清洁剂", "雕牌洗衣机槽清洁剂", "白猫洗衣机槽清洁剂",
]


def check_and_dl_haokan_vertical(vid: str, query: str) -> dict | None:
    """Pre-check Haokan vodVideoHW ('HEIGHT$$WIDTH') in 0.15s before downloading any bytes."""
    tmp_p = os.path.join(G1G2_STAGING, f"hk_{vid}_{uuid.uuid4().hex[:5]}.mp4")
    u = f"https://haokan.baidu.com/v?vid={vid}"
    try:
        hk = HaokanVideoClient(work_dir=G1G2_STAGING, disable_print=True, max_retries=1)
        parsed = hk.parsefromurl(u, request_overrides={"timeout": 8})
        if not parsed or not parsed[0].get("raw_data"):
            return None
        cur = (((parsed[0]["raw_data"].get("data") or {}).get("apiData") or {}).get("curVideoMeta")) or {}
        title = (cur.get("title") or "").strip()
        if not is_strict_vslg_relevant(title, "", "haokan"):
            return None
        dur = float(cur.get("duration") or 0)
        if dur < 4.5 or dur > 260:
            return None
        best_url = ""
        for c in sorted(cur.get("clarityUrl") or [], key=lambda x: float(x.get("videoSize") or 0), reverse=True):
            hw = str(c.get("vodVideoHW") or "")
            if "$$" in hw:
                vh, vw = [int(x) for x in hw.split("$$", 1)]
                if vh > vw and (vh / float(max(vw, 1))) >= 1.12 and float(c.get("videoSize") or 0) <= 65:
                    if str(c.get("url") or "").startswith("http"):
                        best_url = c["url"]
                        break
        if not best_url or not stream_download_file(best_url, tmp_p, headers={"Referer": "https://haokan.baidu.com/"}):
            if os.path.exists(tmp_p):
                os.remove(tmp_p)
            return None
        meta = probe_video_vertical(tmp_p)
        if not meta or not meta["is_vertical"]:
            if os.path.exists(tmp_p):
                os.remove(tmp_p)
            return None
        return {"platform": "haokan", "item_id": vid, "url": u, "title": title, "query": query, "local_path": tmp_p, **meta}
    except Exception:
        if os.path.exists(tmp_p):
            try:
                os.remove(tmp_p)
            except OSError:
                pass
        return None


def check_and_dl_weibo_vertical(oid: str, fallback_title: str, query: str, wb_base_headers: dict) -> dict | None:
    """Direct Weibo H5 component API call without videodl FileTypeSniffer blocking."""
    tmp_p = os.path.join(G1G2_STAGING, f"wb_{oid.replace(':', '_')}_{uuid.uuid4().hex[:5]}.mp4")
    u = f"https://weibo.com/tv/show/{oid}"
    try:
        hdrs = copy.deepcopy(wb_base_headers)
        hdrs["Referer"] = u
        resp = requests.post(
            "https://h5.video.weibo.com/api/component",
            params={"page": f"/show/{oid}"},
            data={"data": json.dumps({"Component_Play_Playinfo": {"oid": oid}})},
            headers=hdrs,
            timeout=7,
        )
        if resp.status_code != 200:
            return None
        playinfo = ((resp.json().get("data") or {}).get("Component_Play_Playinfo")) or {}
        title = strip_html(playinfo.get("title") or fallback_title or "")
        if not playinfo or not is_strict_vslg_relevant(title, fallback_title, "douyin") or float(playinfo.get("duration") or 0) > 260:
            return None
        dl_url = ""
        for _, val in (playinfo.get("urls") or {}).items():
            if val:
                dl_url = f"https:{val}" if str(val).startswith("//") else str(val)
                break
        if not dl_url:
            st_u = playinfo.get("stream_url") or ""
            dl_url = (f"https:{st_u}" if str(st_u).startswith("//") else str(st_u)) if st_u else ""
        if not dl_url or not stream_download_file(dl_url, tmp_p, headers={"Referer": "https://weibo.com/"}):
            if os.path.exists(tmp_p):
                os.remove(tmp_p)
            return None
        meta = probe_video_vertical(tmp_p)
        if not meta or not meta["is_vertical"] or meta["duration"] < 4.5:
            if os.path.exists(tmp_p):
                os.remove(tmp_p)
            return None
        return {"platform": "weibo", "item_id": oid, "url": u, "title": title, "query": query, "local_path": tmp_p, **meta}
    except Exception:
        if os.path.exists(tmp_p):
            try:
                os.remove(tmp_p)
            except OSError:
                pass
        return None


def run_g1_g2_nologin(max_new: int = 150, page_start: int = 1):
    t0 = time.time()
    out_dir = ACTIVE_TOPIC["output_dir"]
    csv_path = ACTIVE_TOPIC["csv_path"]
    t_prefix = ACTIVE_TOPIC["prefix"]
    t_def_slug = ACTIVE_TOPIC["default_slug"]
    q_pool = ACTIVE_TOPIC["queries"] if ACTIVE_TOPIC["name"] != "vslg" else HAOKAN_PORTRAIT_QUERIES
    bili_pool = ACTIVE_TOPIC["queries"] if ACTIVE_TOPIC["name"] != "vslg" else OEM_FACTORY_ECOM_QUERIES

    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(G1G2_STAGING, exist_ok=True)
    dedup = DedupManager(config.DRIVE_PROJECT_ROOT if ACTIVE_TOPIC["name"] == "vslg" else out_dir, config.HISTORY_PATH)
    existing_fns = set(os.listdir(out_dir))
    start_count = len([f for f in existing_fns if f.lower().endswith(".mp4")])

    # 1. Cookie-warmed Baidu PC Video Search -> Haokan VIDs
    bsess = creq.Session(impersonate="chrome")
    try:
        bsess.get("https://www.baidu.com/", timeout=8)
    except Exception:
        pass
    hk_ids = {}
    for q in q_pool[:20]:
        time.sleep(random.uniform(0.85, 1.25))
        try:
            rb = bsess.get(
                f"https://www.baidu.com/sf/vsearch?pd=video&tn=vsearch&ie=utf-8&wd={urllib.parse.quote(q)}&pn={(page_start - 1) * 10}",
                headers={"Referer": "https://www.baidu.com/"},
                timeout=8,
            )
            if rb.status_code != 200 or "百度安全验证" in rb.text:
                break
            txt = urllib.parse.unquote(rb.text.replace("\\/", "/").replace("&amp;", "&"))
            for vid in set(re.findall(r'haokan\.baidu\.com/v\?[^"\'\s<>]*?vid=(\d{12,24})', txt)):
                if f"haokan:{vid}" not in dedup.known_platform_ids and not any(vid[-12:] in fn for fn in existing_fns):
                    hk_ids.setdefault(vid, q)
        except Exception:
            break

    # 2. Bilibili Vertical Shorts
    bili_verts = discover_bilibili_vertical(
        bili_pool[:25],
        dedup=dedup,
        existing_files=existing_fns,
        page_start=page_start,
        pages_per_q=2,
        max_bvs_to_check=250,
    )

    # 3. Gentle Yahoo Weibo Discovery
    wb_ids = {}
    for q in q_pool[:12]:
        time.sleep(random.uniform(0.95, 1.35))
        try:
            with DDGS(timeout=8) as d:
                for r in d.text(f"site:weibo.com/tv/show {q}", backend="yahoo", max_results=10, page=page_start):
                    m = WEIBO_RE.search(r.get("href") or "")
                    if m and f"weibo:{m.group(1)}" not in dedup.known_platform_ids:
                        wb_ids.setdefault(m.group(1), (strip_html(r.get("title") or ""), q))
        except Exception:
            break

    wb_hdrs = WeiboVideoClient(work_dir=G1G2_STAGING, disable_print=True).default_headers
    tasks = (
        [("hk", k, v) for k, v in hk_ids.items()]
        + [("wb", k, v[0], v[1]) for k, v in wb_ids.items()]
        + [("bi", c["item_id"], c) for c in bili_verts]
    )
    print(f"[G1+G2 No-Login] Queued Haokan={len(hk_ids)}, Weibo={len(wb_ids)}, Bilibili={len(bili_verts)}", flush=True)

    def _dl(item):
        if item[0] == "hk":
            return check_and_dl_haokan_vertical(item[1], item[2])
        if item[0] == "wb":
            return check_and_dl_weibo_vertical(item[1], item[2], item[3], wb_hdrs)
        c = item[2]
        tmp_p = os.path.join(G1G2_STAGING, f"bili_{c['item_id']}_{uuid.uuid4().hex[:5]}.mp4")
        ok, t = download_bilibili_mp4(c["item_id"], c.get("cid"), tmp_p, c.get("title", ""))
        if not ok:
            return None
        meta = probe_video_vertical(tmp_p)
        if not meta or not meta["is_vertical"]:
            if os.path.exists(tmp_p):
                os.remove(tmp_p)
            return None
        return {"platform": "bilibili", "item_id": c["item_id"], "url": c["url"], "title": t, "query": c.get("query", ""), "local_path": tmp_p, **meta}

    saved_new = 0
    saved_mix = defaultdict(int)
    for i in range(0, len(tasks), 10):
        if saved_new >= max_new:
            break
        batch = tasks[i : i + 10]
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=10)
        try:
            futs = [pool.submit(_dl, x) for x in batch]
            done_f, _ = concurrent.futures.wait(futs, timeout=45)
            for fut in done_f:
                res = fut.result() if not fut.exception() else None
                if not res or not os.path.exists(res["local_path"]) or saved_new >= max_new:
                    if res and os.path.exists(res.get("local_path", "")):
                        os.remove(res["local_path"])
                    continue
                is_dup, md5_v = dedup.is_duplicate_file(res["local_path"], "")
                if is_dup:
                    os.remove(res["local_path"])
                    continue
                pf = res["platform"]
                pf_disp = PF_DISPLAY.get(pf, pf.capitalize())
                short_id = re.sub(r"[^A-Za-z0-9]", "", res["item_id"])[-12:]
                vc = VideoCandidate(pf, res["item_id"], res["url"], res["title"], "", ACTIVE_TOPIC["name"], str(res["query"]))
                dm = DownloadedMedia(vc, res["local_path"], res["title"], res["duration"], res["width"], res["height"], "")
                heur = analyze_heuristic(dm, "", default_slug=t_def_slug)
                fname = f"{t_prefix}_Doc9x16_{sanitize_slug(heur.vn_slug, t_def_slug)}_{pf_disp}_{short_id}.mp4"
                dst = os.path.join(out_dir, fname)
                if os.path.exists(dst):
                    os.remove(res["local_path"])
                    continue
                shutil.move(res["local_path"], dst)
                saved_new += 1
                saved_mix[pf] += 1
                dedup.register({
                    "topic": ACTIVE_TOPIC["name"],
                    "filename": fname,
                    "saved_path": dst,
                    "platform": pf,
                    "platform_id": f"{pf}:{res['item_id']}",
                    "url": res["url"],
                    "title": res["title"],
                    "duration_sec": res["duration"],
                    "resolution": f"{res['width']}x{res['height']}",
                    "is_vertical": True,
                    "summary_vi": f"[{res['width']}x{res['height']}, {res['duration']}s] {res['title'][:150]}",
                    "douyin_vid": "",
                    "md5": md5_v,
                })
                print(f"  [Saved +{saved_new} | Total={start_count + saved_new}] {fname} ({res['width']}x{res['height']}) | Mix={dict(saved_mix)}", flush=True)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    rows = rebuild_vertical_csv(out_dir, csv_path, dedup.history_records)
    shutil.rmtree(G1G2_STAGING, ignore_errors=True)
    print(f"[No-Login Portal Crawler Done in {time.time()-t0:.1f}s] Added +{saved_new} ({dict(saved_mix)}) -> Total={rows}", flush=True)


def main():
    ap = argparse.ArgumentParser(description="No-Login Chinese Video Portal Crawler (Haokan vodVideoHW, Weibo H5, Bilibili Shorts)")
    ap.add_argument("--preset", default="", help="Topic preset name or JSON path")
    ap.add_argument("--query", action="append", help="Chinese search keyword(s) (repeatable)")
    ap.add_argument("--must-contain", default="", help="Comma-separated core Chinese terms")
    ap.add_argument("--output-dir", default="", help="Output folder")
    ap.add_argument("--prefix", default="", help="Filename prefix")
    ap.add_argument("--max-new", type=int, default=150)
    ap.add_argument("--page-start", type=int, default=1)
    args = ap.parse_args()
    configure_topic_profile(
        preset=args.preset,
        queries=args.query,
        must_contain=args.must_contain,
        output_dir=args.output_dir,
        prefix=args.prefix,
    )
    run_g1_g2_nologin(max_new=args.max_new, page_start=args.page_start)


if __name__ == "__main__":
    main()
    sys.stdout.flush()
    os._exit(0)
