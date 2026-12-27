"""Industrial-Scale Multi-Platform Chinese Short-Video AI Crawler (Any Topic/Niche, Vertical 9:16 TikTok-Ready, Zero Watermark, Zero YouTube).

Supported Chinese Platforms (100% Portrait height > width enforced by default, 0% YouTube):
  1. Douyin (抖音)
  2. Xiaohongshu / RedNote (小红书)
  3. Bilibili Vertical Shorts (哔哩哔哩竖屏短视频 - pre-filtered via dimension API with curl_cffi Chrome TLS!)
  4. Kuaishou (快手)
  5. Baidu Haokan (百度好看视频)
  6. Ixigua (西瓜视频)
  7. Weibo Video (微博视频)
  8. Zhihu Zvideo (知乎视频)
  9. AcFun (A站)
  10. Tencent Weishi / Pipixia (微视 / 皮皮虾)
"""
import argparse
import concurrent.futures
import csv
import glob
import html
import json
import logging
import os
import random
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import uuid
from collections import defaultdict

logging.getLogger("primp").setLevel(logging.ERROR)
logging.getLogger("httpx").setLevel(logging.WARNING)

if __package__ is None or __package__ == "":
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests
import yt_dlp
from curl_cffi import requests as creq
from videodl.modules.common import CommonVideoClientBuilder
from videodl.modules.sources.weibo import WeiboVideoClient
from videodl.modules.sources.zhihu import ZhihuVideoClient
from videodl.modules.sources.acfun import AcFunVideoClient
from videodl.modules.sources.haokan import HaokanVideoClient

from cn_video_crawler import config
from cn_video_crawler.dedup import DedupManager
from cn_video_crawler.analyzer import analyze_heuristic, sanitize_slug
from cn_video_crawler.discovery import VideoCandidate, parse_bili_duration
from cn_video_crawler.downloader import DownloadedMedia, stream_download_file, VID_TAG_RE
from cn_video_crawler.skip_cache import SkipCache, terms_fingerprint
from cn_video_crawler.yahoo_search import YAHOO, YahooBlocked

VERT_OUTPUT_DIR = os.path.join(config.OUTPUTS_DIR, "vslg_9x16")
VERT_CSV_PATH = os.path.join(VERT_OUTPUT_DIR, "_DANH_SACH_VIDEO_VSLG_KHUNG_DOC_TIKTOK.csv")
FAST_SSD_STAGING = os.path.join(config.LOCAL_WORK_DIR, "staging_vertical")
BOOSTER_LOG_JSON = os.path.join(config.LOCAL_WORK_DIR, "booster_saved_records.json")

# Comprehensive 175+ Chinese Washing-Machine Cleaning & Tub-Cleaner Keyword Matrix
MASSIVE_CN_VSLG_QUERIES = [
    # 1. Core Tub-Cleaner Products & Chemical Formats
    "洗衣机槽清洁剂", "洗衣机清洁剂", "洗衣机清洗剂", "洗衣机除垢剂", "洗衣机消毒液",
    "洗衣机除菌液", "洗衣机槽养护液", "洗衣机泡腾片", "洗衣机清洁片", "洗衣机清洁凝珠",
    "洗衣机爆氧粉", "洗衣机活氧粉", "过碳酸钠洗洗衣机", "爆炸盐洗洗衣机", "氧净洗洗衣机",
    "柠檬酸清洗洗衣机", "草酸清洗洗衣机", "白醋小苏打清洗洗衣机", "洗衣机内桶净", "洗衣机内筒净",
    "洗衣机洁桶剂", "洗衣机去污粉", "洗衣机除霉啫喱", "洗衣机槽清洗粉",
    # 2. Top Chinese Brands (Wave 1)
    "沫檬洗衣机清洁剂", "沫檬洗衣机除菌液", "沐檬洗衣机清洗剂", "老管家洗衣机槽清洁剂", "老管家洗衣机消毒液",
    "水卫仕洗衣机清洁剂", "水卫士洗衣机清洁剂", "活力28洗衣机内筒净", "活力28洗衣机清洁剂", "滴露洗衣机除菌液",
    "威猛先生洗衣机清洁剂", "绿伞洗衣机槽清洁剂", "立白洗衣机槽清洁剂", "净安洗衣机槽清洁剂", "兔之力洗衣机清洁剂",
    "优洁士洗衣机清洁剂", "菲碧清洗衣机清洁剂", "妙管家洗衣机清洁剂", "小林制药洗衣机槽", "花王洗衣机槽清洁剂",
    "威涤霸洗衣机除垢", "小仓熊洗衣机清洁剂", "洁道洗衣机清洁剂", "好爸爸洗衣机清洁", "蓝月亮洗衣机清洁剂",
    # 3. Viral Sludge / Black Water / Before-After Visual Hooks
    "洗衣机洗出黑水", "洗衣机泡出黑水", "洗衣机洗出紫菜", "洗衣机洗出海苔", "洗衣机洗出脏东西",
    "洗衣机泡出脏东西", "洗衣机洗出海带汤", "洗衣机排污口脏水", "洗衣机排水管排出黑水", "三年没洗的洗衣机",
    "半年没洗的洗衣机有多脏", "洗衣机内筒污垢", "洗衣机内桶泥垢", "洗衣机水垢清除", "滚筒洗衣机胶圈黑霉",
    "滚筒洗衣机胶圈除霉", "波轮洗衣机过滤网清洗", "波轮洗衣机底座有多脏", "洗衣机三脚架水垢", "洗衣机拆洗前后对比",
    "洗衣机夹层有多脏", "洗衣机洗完衣服有黑渣", "洗衣机洗衣服粘毛黑点",
    # 4. Immersive / Rental / Dorm / Tutorials / Experiments / Disassembly
    "沉浸式洗洗衣机", "沉浸式清洁洗衣机", "沉浸式清洗洗衣机", "沉浸式拆洗洗衣机", "出租屋洗衣机清洁",
    "租房洗衣机清洗", "宿舍洗衣机清洗", "宿舍公用洗衣机清洁", "波轮洗衣机深度清洁", "滚筒洗衣机深度清洁",
    "清洗波轮洗衣机全过程", "清洗滚筒洗衣机全过程", "波轮洗衣机清洗教程", "滚筒洗衣机清洁教程", "拆洗洗衣机内筒",
    "家政小哥清洗洗衣机", "家电清洗洗衣机", "上门清洗洗衣机", "洗衣机桶自洁正确方法", "洗衣机筒自洁怎么用",
    "洗衣机清洁剂测评", "洗衣机槽清洁剂实测", "洗衣机清洁剂实验", "洗衣机内筒浸泡除垢", "洗衣机大扫除",
    "洗衣机发臭怎么清洗", "洗衣机异味怎么除", "免拆清洗洗衣机妙招", "小区清洗洗衣机", "波轮洗衣机免拆清洗",
    # 5. Wave 2 Expansion — Washer Brands & Machine Subtypes
    "海尔洗衣机清洗", "小天鹅洗衣机清洗", "美的洗衣机清洗", "松下洗衣机清洗", "西门子洗衣机清洗",
    "LG洗衣机清洗", "博世洗衣机清洗", "统帅洗衣机清洗", "海信洗衣机清洗", "三洋洗衣机清洗",
    "TCL洗衣机清洗", "荣事达洗衣机清洗", "威力洗衣机清洗", "志高洗衣机清洗", "婴儿洗衣机清洗",
    "儿童洗衣机清洗", "壁挂洗衣机清洗", "双缸洗衣机清洗", "半自动洗衣机清洗", "老式洗衣机清洗",
    "二手洗衣机清洗", "酒店洗衣机清洗", "洗烘一体机清洗", "波轮洗衣机拆洗", "滚筒洗衣机拆洗",
    "波轮洗衣机底盘清洗", "洗衣机波轮盘怎么拆洗",
    # 6. Wave 2 Expansion — Extra Cleaner Brands & Formats
    "洗衣机槽清洗剂", "洗衣机清洁块", "洗衣机消毒片", "洗衣机除垢粉", "洗衣机除霉剂",
    "洗衣机杀菌液", "洗衣机清洗粉", "洗衣机清洗块", "洗衣机槽泡腾片", "洗衣机内桶清洁剂",
    "植护洗衣机槽清洁剂", "超能洗衣机槽清洁剂", "雕牌洗衣机槽清洁剂", "白猫洗衣机槽清洁剂", "奥妙洗衣机清洁剂",
    "斧头牌洗衣机清洁剂", "网易严选洗衣机清洁", "京东京造洗衣机清洁", "蔬果园洗衣机清洁剂", "简境洗衣机槽清洁剂",
    "妇炎洁洗衣机清洁剂", "仁和洗衣机槽清洁剂", "南极人洗衣机槽清洁剂", "日本洗衣机槽清洁剂", "德国洗衣机槽清洁剂",
    # 7. Wave 2 Expansion — Specific Grime, Odors, Parts & Dunking Hooks
    "洗衣机除霉", "洗衣机臭味", "洗衣机黑垢", "洗衣机黑泥", "洗衣机霉斑",
    "洗衣机水垢", "洗衣机脏水", "洗衣机污渍", "洗衣机细菌", "洗衣机螨虫",
    "洗衣机洗衣服有异味", "洗衣机洗完衣服有絮状物", "洗衣机洗出褐色碎片", "洗衣机过滤盒清洗", "洗衣机集屑网清洗",
    "滚筒洗衣机排污口怎么打开", "滚筒洗衣机右下角小门清理", "洗衣机料盒清洗", "洗衣机投放盒发霉清洗", "浸泡洗衣机内筒",
    "泡澡桶洗洗衣机", "水桶泡洗衣机内筒", "高压水枪洗洗衣机", "蒸汽清洗洗衣机",
]

STRICT_WASHER_CORE = [
    "洗衣机", "洗衣槽", "内筒", "内桶", "内胆", "洁桶", "桶自洁", "筒自洁", "槽清洁", "槽清洗", "槽养护", "波轮", "滚筒"
]

STRICT_CLEANING_ACTION = [
    "洗", "清", "洁", "垢", "污", "脏", "泡", "浸", "霉", "菌", "除", "粉", "剂", "液", "片", "凝珠", "块",
    "过碳酸钠", "爆炸盐", "氧净", "柠檬酸", "草酸", "黑水", "黑渣", "紫菜", "海苔", "拆", "臭", "味",
]

STRICT_BAD_TERMS = [
    "怎么选", "选购", "买哪款", "推荐榜", "推荐清单", "双十一", "618推荐", "国补", "分区洗衣机",
    "迷你洗衣机真实测评", "迷你洗衣机推荐", "安装保姆级", "安装教程", "衣柜", "烤箱", "蒸烤",
    "扫地机", "洗碗机", "热水器", "空调", "冰箱", "不脱水", "不进水", "不转", "故障代码",
    "换轴承", "换离合器", "换电脑板", "锅底", "黑锅", "焦垢", "羽绒服", "油烟机", "马桶",
    "管道疏通", "拖地", "地板清洁", "电视剧", "电影", "综艺", "MV", "新闻", "三立", "東森",
]

CN_SITE_PATTERNS = {
    "douyin": (
        "site:douyin.com/video",
        re.compile(r"https?://(?:www\.|m\.)?(?:douyin|iesdouyin)\.com/(?:share/)?video/(\d{15,21})", re.I),
        "https://www.douyin.com/video/{id}",
    ),
    "xiaohongshu": (
        "site:xiaohongshu.com",
        re.compile(r"https?://(?:[a-z0-9-]+\.)?(?:xiaohongshu|rednote)\.com/(?:explore/|discovery/item/)([0-9a-f]{8}00000000[0-9a-f]{8})", re.I),
        "https://www.xiaohongshu.com/explore/{id}",
    ),
    "kuaishou": (
        "site:kuaishou.com/short-video",
        re.compile(r"https?://(?:www\.)?kuaishou\.com/short-video/([A-Za-z0-9_-]{10,32})"),
        "https://www.kuaishou.com/short-video/{id}",
    ),
    "haokan": (
        "site:haokan.baidu.com",
        re.compile(r"https?://(?:www\.)?haokan\.baidu\.com/v(?:/|\?(?:[^\s\"'<>]*&)?vid=)(\d{12,24})"),
        "https://haokan.baidu.com/v?vid={id}",
    ),
    "ixigua": (
        "site:ixigua.com",
        re.compile(r"https?://(?:www\.|m\.)?ixigua\.com/(?:video/)?(\d{15,22})(?:[/?#]|$)"),
        "https://www.ixigua.com/{id}",
    ),
    "weibo": (
        "site:weibo.com/tv/show",
        re.compile(r"(1034:\d{12,24})"),
        "https://weibo.com/tv/show/{id}",
    ),
    "zhihu": (
        "site:zhihu.com/zvideo",
        re.compile(r"https?://(?:www\.)?zhihu\.com/zvideo/(\d{12,24})"),
        "https://www.zhihu.com/zvideo/{id}",
    ),
    "acfun": (
        "site:acfun.cn/v",
        re.compile(r"https?://(?:www\.)?acfun\.cn/v/(ac\d+)"),
        "https://www.acfun.cn/v/{id}",
    ),
    "weishi": (
        "site:weishi.qq.com",
        re.compile(r"https?://isee\.weishi\.qq\.com/ws/app-pages/share/index\.html\?[^\s\"'<>]*id=([A-Za-z0-9_-]{10,28})"),
        "https://isee.weishi.qq.com/ws/app-pages/share/index.html?id={id}",
    ),
}

PF_DISPLAY = {
    "douyin": "Douyin",
    "xiaohongshu": "Xiaohongshu",
    "bilibili": "Bilibili",
    "kuaishou": "Kuaishou",
    "haokan": "Haokan",
    "ixigua": "Ixigua",
    "weibo": "Weibo",
    "zhihu": "Zhihu",
    "acfun": "AcFun",
    "weishi": "Weishi",
    "tiktok": "TikTok",
}


# Thứ tự chạy theo tỷ lệ lưu được đo ở 44 đợt ngày 25-26/12/2026 (Douyin 50%, Zhihu 5%, còn lại dưới 1%)
PLATFORM_WEIGHTS = {"douyin": 5, "bilibili": 3, "weibo": 2}
YAHOO_PRIORITY = {"douyin": 0, "zhihu": 1, "xiaohongshu": 2, "weibo": 3, "ixigua": 4, "acfun": 5, "haokan": 6}


def strip_html(text: str) -> str:
    if not text:
        return ""
    return html.unescape(re.sub(r"<[^>]+>", "", text)).strip()


# Dynamic Active Topic Profile (allows crawling ANY product/video niche via --preset / --query / --must-contain!)
ACTIVE_TOPIC = {
    "name": "vslg",
    "prefix": "VSLG",
    "default_slug": "VeSinhLongMayGiat",
    "output_dir": VERT_OUTPUT_DIR,
    "csv_path": VERT_CSV_PATH,
    "vertical_only": True,
    "queries": list(MASSIVE_CN_VSLG_QUERIES),
    "core_terms": list(STRICT_WASHER_CORE),
    "action_terms": list(STRICT_CLEANING_ACTION),
    "bad_terms": list(STRICT_BAD_TERMS),
}


def configure_topic_profile(
    preset: str = "",
    queries: list[str] | None = None,
    keywords_file: str = "",
    must_contain: str = "",
    exclude: str = "",
    output_dir: str = "",
    prefix: str = "",
    allow_horizontal: bool = False,
):
    """Configure ACTIVE_TOPIC dynamically for any product, niche, or JSON preset."""
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    custom_qs = list(queries or [])
    if keywords_file and os.path.exists(keywords_file):
        for ln in open(keywords_file, encoding="utf-8"):
            s = ln.strip()
            if s and not s.startswith("#"):
                custom_qs.append(s)

    # Load JSON preset if specified (either path or name inside presets/<name>.json)
    if preset and preset.lower() != "vslg":
        cand_paths = [preset, os.path.join(repo_root, "presets", preset), os.path.join(repo_root, "presets", f"{preset}.json")]
        p_found = next((p for p in cand_paths if os.path.isfile(p)), "")
        if not p_found:
            raise FileNotFoundError(f"Preset not found: {preset}")
        pdata = json.load(open(p_found, encoding="utf-8"))
        t_prefix = sanitize_slug(prefix or pdata.get("prefix") or pdata.get("name") or "Topic")
        t_out = output_dir or pdata.get("output_dir") or os.path.join(config.LOCAL_WORK_DIR, "outputs", t_prefix.lower())
        ACTIVE_TOPIC.update({
            "name": pdata.get("name", t_prefix.lower()),
            "prefix": t_prefix,
            "default_slug": sanitize_slug(pdata.get("default_slug") or t_prefix),
            "output_dir": t_out,
            "csv_path": os.path.join(t_out, f"_DANH_SACH_VIDEO_{t_prefix.upper()}.csv"),
            "vertical_only": not allow_horizontal and bool(pdata.get("vertical_only", True)),
            "queries": custom_qs or list(pdata.get("queries") or []),
            "core_terms": list(pdata.get("must_contain_core") or custom_qs),
            "action_terms": list(pdata.get("must_contain_action") or []),
            "bad_terms": list(pdata.get("exclude_terms") or ["电视剧", "电影", "综艺", "MV"]),
        })
    elif custom_qs or (prefix and prefix.upper() != "VSLG"):
        t_prefix = sanitize_slug(prefix or "CNVideo")
        t_out = output_dir or os.path.join(config.LOCAL_WORK_DIR, "outputs", t_prefix.lower())
        qs_final = custom_qs or list(MASSIVE_CN_VSLG_QUERIES)
        core_final = [x.strip() for x in must_contain.split(",") if x.strip()] if must_contain else list(qs_final)
        ACTIVE_TOPIC.update({
            "name": t_prefix.lower(),
            "prefix": t_prefix,
            "default_slug": t_prefix,
            "output_dir": t_out,
            "csv_path": os.path.join(t_out, f"_DANH_SACH_VIDEO_{t_prefix.upper()}.csv"),
            "vertical_only": not allow_horizontal,
            "queries": qs_final,
            "core_terms": core_final,
            "action_terms": [],
            "bad_terms": ["电视剧", "电影", "综艺", "MV"],
        })
    else:
        if output_dir:
            ACTIVE_TOPIC["output_dir"] = output_dir
            ACTIVE_TOPIC["csv_path"] = os.path.join(output_dir, "_DANH_SACH_VIDEO_VSLG_KHUNG_DOC_TIKTOK.csv")
        ACTIVE_TOPIC["vertical_only"] = not allow_horizontal

    if must_contain:
        ACTIVE_TOPIC["core_terms"] = [x.strip() for x in must_contain.split(",") if x.strip()]
    if exclude:
        ACTIVE_TOPIC["bad_terms"] = list(set(ACTIVE_TOPIC["bad_terms"] + [x.strip() for x in exclude.split(",") if x.strip()]))


def is_topic_relevant(title: str, snippet: str = "", platform: str = "", query: str = "") -> bool:
    txt = f"{title} {snippet}".strip()
    if not txt:
        return platform in ("kuaishou", "weibo", "weishi")
    for b in ACTIVE_TOPIC["bad_terms"]:
        if b and b in txt:
            return False
    if platform in ("kuaishou", "weibo", "weishi") and len(txt) < 12:
        return True
    cores = ACTIVE_TOPIC["core_terms"]
    acts = ACTIVE_TOPIC["action_terms"]
    has_core = (not cores) or any(w in txt for w in cores)
    has_act = (not acts) or any(a in txt for a in acts)
    return has_core and has_act


def is_strict_vslg_relevant(title: str, snippet: str = "", platform: str = "", query: str = "") -> bool:
    return is_topic_relevant(title, snippet, platform, query)


def probe_video_vertical(filepath: str) -> dict | None:
    if not os.path.exists(filepath) or os.path.getsize(filepath) < 60_000:
        return None
    try:
        proc = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", filepath],
            capture_output=True, text=True, timeout=14
        )
        if proc.returncode != 0:
            return None
        info = json.loads(proc.stdout)
        streams = info.get("streams", [])
        vstreams = [s for s in streams if s.get("codec_type") == "video"]
        astreams = [s for s in streams if s.get("codec_type") == "audio"]
        if not vstreams:
            return None
        vs = vstreams[0]
        w = int(vs.get("width") or 0)
        h = int(vs.get("height") or 0)
        rot = 0
        tags = vs.get("tags") or {}
        if "rotate" in tags:
            try:
                rot = abs(int(tags["rotate"])) % 360
            except Exception:
                pass
        for sd in (vs.get("side_data_list") or []):
            if "rotation" in sd:
                try:
                    rot = abs(int(float(sd["rotation"]))) % 360
                except Exception:
                    pass
        if rot in (90, 270):
            w, h = h, w
        fmt = info.get("format", {})
        dur = float(fmt.get("duration") or vs.get("duration") or 0.0)
        comment = ((fmt.get("tags") or {}).get("comment") or "")
        m_vid = VID_TAG_RE.search(comment)
        douyin_vid = m_vid.group(1).lower() if m_vid else ""
        # STRICT VERTICAL CHECK: portrait height > width with >= 1.12 aspect ratio (rejects 16:9, 4:3, and 1:1!)
        is_vert = (w > 0) and (h > w) and ((h / float(w)) >= 1.12)
        return {
            "width": w,
            "height": h,
            "duration": round(dur, 1),
            "has_audio": len(astreams) > 0,
            "douyin_vid": douyin_vid,
            "is_vertical": is_vert,
        }
    except Exception:
        return None


def sync_booster_records(dedup: DedupManager):
    """Merge any records saved by bili_weibo_haokan_vertical_booster.py into crawl_history.json."""
    if not os.path.exists(BOOSTER_LOG_JSON):
        return 0
    merged = 0
    try:
        recs = json.load(open(BOOSTER_LOG_JSON, encoding="utf-8"))
        known_fns = {r.get("filename") for r in dedup.history_records if r.get("filename")}
        for r in recs:
            fn = r.get("filename")
            if fn and fn not in known_fns:
                dedup.register(r)
                known_fns.add(fn)
                merged += 1
    except Exception:
        pass
    return merged


def csv_category(filename: str, topic: dict) -> str:
    if str(topic["name"]).startswith("vslg"):
        if filename.startswith("Canh1_"):
            return "Cảnh 1 - Hook nhúng lồng giặt (Khung dọc 9:16)"
        label = "Video VSLG & Tẩy lồng giặt"
    else:
        label = f"Video {topic['prefix']}"
    return f"{label} (Khung ngang)" if "_Ngang_" in filename else f"{label} (Khung dọc 9:16 TikTok)"


def rebuild_vertical_csv(vert_dir: str, csv_path: str, history_records: list):
    by_fn = {r.get("filename"): r for r in history_records if r.get("filename")}
    mp4s = sorted([f for f in os.listdir(vert_dir) if f.lower().endswith(".mp4")])
    rows = []
    for idx, fn in enumerate(mp4s, 1):
        fp = os.path.join(vert_dir, fn)
        sz_mb = f"{round(os.path.getsize(fp) / 1048576.0, 2)} MB"
        rec = by_fn.get(fn, {})
        pf_raw = rec.get("platform", "")
        if not pf_raw:
            for k, disp in PF_DISPLAY.items():
                if f"_{disp}_" in fn:
                    pf_raw = k
                    break
        pf_disp = PF_DISPLAY.get(pf_raw.lower(), pf_raw.capitalize() or "Douyin")
        res = rec.get("resolution", "Khung dọc 9:16")
        dur = rec.get("duration_sec", "")
        desc = rec.get("summary_vi") or rec.get("title") or fn
        if res and str(res) not in desc:
            desc = f"[{res}{f', {dur}s' if dur else ''}] {desc}"
        url = rec.get("url", "")
        rows.append([str(idx), fn, csv_category(fn, ACTIVE_TOPIC), pf_disp, sz_mb, desc[:240], url])

    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["STT", "Ten_File_Video", "Phan_Loai_Khung_Hinh", "Nen_Tang_TQ", "Dung_Luong", "Mo_Ta_Chi_Tiet", "Link_Goc"])
        w.writerows(rows)
    return len(rows)


# ---------------- DISCOVERY WORKERS ----------------

BILI_BLOCK_LIMIT = 3  # số từ khóa liên tiếp bị chặn thì tạm nghỉ Bilibili


def _bili_search_page(sess, query: str, page: int) -> tuple[list | None, str]:
    """Trả về (danh sách kết quả, ''), hoặc (None, lý do) khi bị chặn/lỗi. Chỉ thử lại một lần."""
    reason = ""
    for attempt in range(2):
        if attempt:
            time.sleep(3)
        try:
            r = sess.get(
                "https://api.bilibili.com/x/web-interface/search/type",
                params={"search_type": "video", "keyword": query, "page": page},
                headers={"Referer": "https://search.bilibili.com/"},
                timeout=10,
            )
            body = r.json() if r.status_code == 200 else {}
            if r.status_code == 200 and body.get("code") == 0:
                return (body.get("data") or {}).get("result") or [], ""
            reason = f"HTTP {r.status_code} code={body.get('code')}"
        except Exception as ex:
            reason = type(ex).__name__
    return None, reason


def discover_bilibili_vertical(
    queries: list[str],
    dedup: DedupManager,
    existing_files: set[str],
    page_start: int = 1,
    pages_per_q: int = 2,
    max_bvs_to_check: int = 500,
    skip: SkipCache | None = None,
    deferred: list | None = None,
) -> list[dict]:
    """Tìm Bilibili rồi kiểm tra khung dọc qua view API trước khi tải.

    Bị chặn (HTTP 412) BILI_BLOCK_LIMIT từ khóa liên tiếp thì dừng ngay, đưa các từ khóa còn lại vào
    `deferred` để nơi gọi chạy lại sau khi đã làm việc với nguồn khác.
    """
    sess = creq.Session(impersonate="chrome")
    try:
        sess.get("https://www.bilibili.com/", timeout=10)
    except Exception as ex:
        print(f"    [Bilibili] Không mở được trang chủ: {type(ex).__name__}", flush=True)

    raw_bvs = {}
    blocked: list[str] = []
    too_long = 0
    for idx_q, q in enumerate(queries, 1):
        for pg in range(page_start, page_start + pages_per_q):
            time.sleep(random.uniform(0.22, 0.45))
            items, reason = _bili_search_page(sess, q, pg)
            if items is None:
                blocked.append(q)
                break
            blocked.clear()
            if not items:
                break
            for it in items:
                bvid = it.get("bvid")
                if not bvid or f"bilibili:{bvid}" in dedup.known_platform_ids:
                    continue
                if skip is not None and skip.should_skip("bilibili", bvid):
                    continue
                if any(bvid in fn for fn in existing_files):
                    continue
                dur = parse_bili_duration(it.get("duration") or "")
                if dur is not None and (dur < 5 or dur > 260):
                    too_long += 1
                    continue
                title = strip_html(it.get("title") or "")
                desc = strip_html(it.get("description") or "")
                if not is_strict_vslg_relevant(title, desc, "bilibili"):
                    continue
                raw_bvs.setdefault(bvid, {
                    "platform": "bilibili",
                    "item_id": bvid,
                    "url": f"https://www.bilibili.com/video/{bvid}/",
                    "title": title,
                    "snippet": desc,
                    "query": q,
                })
        if len(blocked) >= BILI_BLOCK_LIMIT:
            rest = blocked + queries[idx_q:]
            print(f"    [Bilibili] Bị chặn {len(blocked)} từ khóa liên tiếp ({reason}) ở {idx_q}/{len(queries)} — tạm nghỉ, để lại {len(rest)} từ khóa", flush=True)
            if deferred is not None:
                deferred.extend(rest)
            break
        if idx_q % 20 == 0 or idx_q == len(queries):
            print(f"    [Bilibili Search {idx_q}/{len(queries)}] Unseen BVs={len(raw_bvs)}", flush=True)
        if len(raw_bvs) >= max_bvs_to_check + 120:
            break

    bv_list = list(raw_bvs.values())[:max_bvs_to_check]
    print(f"  [Bilibili API] Kiểm tra khung hình {len(bv_list)} video (đã loại {too_long} video sai thời lượng từ kết quả tìm)...", flush=True)

    vert_bvs = []
    view_fails = 0
    for idx_b, cand in enumerate(bv_list, 1):
        time.sleep(random.uniform(0.12, 0.24))
        try:
            vr = sess.get(f"https://api.bilibili.com/x/web-interface/view?bvid={cand['item_id']}", timeout=8)
            d = (vr.json().get("data") or {}) if vr.status_code == 200 else {}
            reason = f"HTTP {vr.status_code}"
        except Exception as ex:
            d, reason = {}, type(ex).__name__
        dim = d.get("dimension") or {}
        w, h, rot = int(dim.get("width") or 0), int(dim.get("height") or 0), int(dim.get("rotate") or 0)
        if not d or w <= 0 or h <= 0:
            view_fails += 1
            if view_fails >= 8:
                print(f"    [Bilibili] View API lỗi 8 lần liên tiếp ({reason}) — bỏ {len(bv_list) - idx_b} video chưa kiểm tra", flush=True)
                break
            continue
        view_fails = 0
        dur = int(d.get("duration") or 0)
        if dur < 5 or dur > 260:
            if skip is not None:
                skip.add("bilibili", cand["item_id"], "duration")
            continue
        if rot in (1, 90, 270):
            w, h = h, w
        if h > w and (h / float(w)) >= 1.12:
            cand["cid"] = d.get("cid")
            cand["width_hint"] = w
            cand["height_hint"] = h
            cand["duration_hint"] = dur
            vert_bvs.append(cand)
        elif skip is not None:
            skip.add("bilibili", cand["item_id"], "horizontal")
        if idx_b % 100 == 0:
            print(f"    [Bilibili Dim Check {idx_b}/{len(bv_list)}] Confirmed vertical 9:16 BVs={len(vert_bvs)}", flush=True)

    print(f"  [Bilibili Vertical Pre-Check] Confirmed {len(vert_bvs)} NATIVE VERTICAL 9:16 Bilibili videos!", flush=True)
    return vert_bvs


def discover_haokan_api(queries: list[str]) -> list[dict]:
    """Query Baidu Haokan direct JSON search API for vertical short videos."""
    out = {}
    sess = creq.Session(impersonate="chrome")
    for q in queries[:35]:
        try:
            r = sess.get(
                "https://haokan.baidu.com/web/search/api",
                params={"pn": 1, "rn": 20, "type": "video", "query": q},
                timeout=8,
            )
            if r.status_code != 200:
                continue
            body = r.json()
            if body.get("errno"):
                print(f"  [Haokan API] Cổng tìm kiếm từ chối (errno={body['errno']}) — bỏ qua nguồn này", flush=True)
                break
            items = ((body.get("data") or {}).get("list")) or []
            for it in items:
                vid = str(it.get("vid") or "")
                title = strip_html(it.get("title") or "")
                if vid and is_strict_vslg_relevant(title, "", "haokan"):
                    out.setdefault(vid, {
                        "platform": "haokan",
                        "item_id": vid,
                        "url": f"https://haokan.baidu.com/v?vid={vid}",
                        "title": title,
                        "snippet": "",
                        "query": q,
                    })
        except Exception:
            continue
    return list(out.values())


def discover_yahoo_multi_cn(
    queries: list[str],
    platforms: list[str],
    page_start: int = 1,
    pages_dy: int = 3,
    pages_other: int = 2,
) -> dict[str, list[dict]]:
    jobs = []
    for idx, q in enumerate(queries):
        for pf in platforms:
            if pf not in CN_SITE_PATTERNS:
                continue
            if pf not in ("douyin", "xiaohongshu", "weibo") and idx >= 55:
                continue
            pgs = pages_dy if pf == "douyin" else pages_other
            p_start = page_start if idx < 95 else 1  # Wave 2 queries (idx >= 95) start from page 1!
            jobs.append((pf, q, p_start, pgs))

    # Nguồn cho nhiều video nhất chạy trước, để nếu Yahoo từ chối giữa chừng thì phần đáng giá đã xong
    jobs.sort(key=lambda j: YAHOO_PRIORITY.get(j[0], 9))
    by_pf = defaultdict(dict)

    def _worker(job):
        pf, q, p_start, pgs = job
        site_p, regex, tmpl = CN_SITE_PATTERNS[pf]
        found = []
        for pg in range(p_start, p_start + pgs):
            if YAHOO.stopped:
                break
            time.sleep(random.uniform(0.12, 0.35))
            try:
                res = YAHOO.search(f"{site_p} {q}", page=pg)
                if not res:
                    break
                for r in res:
                    href = r.get("href") or ""
                    m = regex.search(href)
                    if not m:
                        continue
                    iid = m.group(1)
                    title = strip_html(r.get("title") or "")
                    body = strip_html(r.get("body") or "")
                    if pf != "xiaohongshu" and not is_strict_vslg_relevant(title, body, pf):
                        continue
                    found.append({
                        "platform": pf,
                        "item_id": iid,
                        "url": tmpl.format(id=iid),
                        "title": title,
                        "snippet": body,
                        "query": q,
                    })
            except YahooBlocked:
                break
        return found

    print(f"  [Yahoo Multi-CN] Running {len(jobs)} search jobs across {platforms}...", flush=True)
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=3)
    try:
        futs = [pool.submit(_worker, j) for j in jobs]
        done_n = 0
        for fut in concurrent.futures.as_completed(futs):
            done_n += 1
            try:
                for c in fut.result():
                    by_pf[c["platform"]].setdefault(c["item_id"], c)
            except Exception as ex:
                print(f"    [Yahoo] Lượt tìm hỏng: {type(ex).__name__}: {str(ex)[:120]}", flush=True)
            if done_n % 120 == 0 or done_n == len(jobs):
                counts = {k: len(v) for k, v in by_pf.items()}
                print(f"    [Yahoo {done_n}/{len(jobs)}] Discovered: {counts} | Phản hồi: {dict(YAHOO.stats)}", flush=True)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    return {k: list(v.values()) for k, v in by_pf.items()}


def discover_mbaidu_and_360_cn(queries: list[str], platforms: list[str]) -> dict[str, list[dict]]:
    """Query Mainland Baidu Mobile (m.baidu.com) & 360 Search (so.com) for historical mainland video IDs."""
    by_pf = defaultdict(dict)
    tasks = []
    for q in queries[-55:]:
        tasks.append(("mbaidu", "douyin", q))
        tasks.append(("so360", "douyin", q))
    for q in queries[-25:]:
        for pf in ("weibo", "ixigua", "haokan", "acfun"):
            if pf in platforms:
                tasks.append(("so360", pf, q))

    def _search_cn(job):
        engine, pf, q = job
        site_p, regex, tmpl = CN_SITE_PATTERNS[pf]
        time.sleep(random.uniform(0.30, 0.70))
        enc = urllib.parse.quote_plus(f"{site_p} {q}")
        found = []
        try:
            url = f"https://m.baidu.com/s?word={enc}" if engine == "mbaidu" else f"https://www.so.com/s?q={enc}"
            r = creq.get(url, impersonate="chrome", timeout=10)
            if r.status_code != 200 or "百度安全验证" in r.text or "访问过于频繁" in r.text:
                return found
            txt = urllib.parse.unquote(html.unescape(r.text.replace("\\/", "/")))
            for iid in set(regex.findall(txt)):
                found.append({
                    "platform": pf,
                    "item_id": iid,
                    "url": tmpl.format(id=iid),
                    "title": "",
                    "snippet": "",
                    "query": q,
                })
        except Exception:
            pass
        return found

    pool = concurrent.futures.ThreadPoolExecutor(max_workers=3)
    try:
        futs = [pool.submit(_search_cn, t) for t in tasks]
        done_f, _ = concurrent.futures.wait(futs, timeout=95)
        for fut in done_f:
            try:
                for c in fut.result():
                    by_pf[c["platform"]].setdefault(c["item_id"], c)
            except Exception:
                pass
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    counts = {k: len(v) for k, v in by_pf.items()}
    print(f"  [Mainland Baidu + 360 Search] Discovered: {counts}", flush=True)
    return {k: list(v.values()) for k, v in by_pf.items()}


# ---------------- DOWNLOAD WORKERS ----------------

def download_bilibili_mp4(bvid: str, cid_hint: int | None, out_mp4: str, fallback_title: str) -> tuple[bool, str]:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "Referer": "https://www.bilibili.com/",
    }
    try:
        sess = creq.Session(impersonate="chrome")
        cid = cid_hint
        title = fallback_title
        if not cid:
            vr = sess.get(f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}", headers=headers, timeout=10).json()
            if vr.get("code") != 0:
                return False, ""
            cid = vr["data"]["cid"]
            title = vr["data"].get("title") or title
        pr = sess.get(
            f"https://api.bilibili.com/x/player/playurl?bvid={bvid}&cid={cid}&qn=64&fnval=1&platform=html5&high_quality=1",
            headers=headers,
            timeout=12,
        ).json()
        durl = ((pr.get("data") or {}).get("durl")) or []
        if not durl:
            return False, title
        mp4_u = durl[0]["url"]
        if stream_download_file(mp4_u, out_mp4, headers=headers):
            return True, title
        return False, title
    except Exception:
        return False, ""


def download_xhs_direct_token(raw_url: str, out_mp4: str, fallback_title: str) -> tuple[bool, str]:
    """Direct unwatermarked __INITIAL_STATE__ stream extraction when xsec_token is present."""
    if "xsec_token=" not in raw_url:
        return False, fallback_title
    try:
        r = creq.get(raw_url, impersonate="chrome", timeout=12)
        if r.status_code != 200:
            return False, fallback_title
        txt = r.text.replace("\\u002F", "/").replace("\\/", "/")
        title = fallback_title
        tm = re.search(r"<title>([^<]+)</title>", txt)
        if tm:
            tc = html.unescape(tm.group(1)).replace(" - 小红书", "").replace(" - rednote", "").strip()
            if tc and tc not in ("小红书", "rednote"):
                title = tc
        dm = re.search(r'"desc"\s*:\s*"([^"]{2,300})"', txt)
        if dm:
            desc_clean = dm.group(1).encode("utf-8", "ignore").decode("utf-8", "ignore").replace("\\n", " ")
            if desc_clean and desc_clean not in title:
                title = f"{title} {desc_clean}".strip()
        streams = []
        for mu in re.findall(r'https?://sns-[A-Za-z0-9.-]+(?:xhscdn|rednotecdn)\.com/stream/[^\s"\'<>]+\.mp4(?:\?[^\s"\'<>]+)?', txt):
            if "/1/10/19/" not in mu and "_19.mp4" not in mu and mu not in streams:
                streams.append(mu)
        for ok in re.findall(r'"originVideoKey"\s*:\s*"([^"]+)"', txt):
            ou = f"https://sns-video-bd.xhscdn.com/{ok}"
            if ou not in streams:
                streams.append(ou)
        for su in streams:
            if stream_download_file(su, out_mp4):
                return True, title
        return False, title
    except Exception:
        return False, fallback_title


def pick_haokan_stream(meta: dict, vertical_only: bool = True) -> tuple[str, str]:
    """Chọn luồng Haokan từ curVideoMeta trước khi tải. vodVideoHW có dạng 'CAO$$RỘNG'. Trả về (url, lý do hỏng)."""
    saw_horizontal = False
    for c in sorted(meta.get("clarityUrl") or [], key=lambda x: float(x.get("videoSize") or 0), reverse=True):
        url = str(c.get("url") or "")
        if not url.startswith("http") or float(c.get("videoSize") or 0) > 65:
            continue
        m = re.fullmatch(r"(\d+)\$\$(\d+)", str(c.get("vodVideoHW") or ""))
        if m and vertical_only:
            vh, vw = int(m.group(1)), int(m.group(2))
            if vh / float(max(vw, 1)) < 1.12:
                saw_horizontal = True
                continue
        return url, ""
    return "", "horizontal" if saw_horizontal else "parse_failed"


def fetch_haokan(vid: str, out_mp4: str, work_dir: str, vertical_only: bool = True) -> tuple[bool, str, str]:
    """Đọc thông tin Haokan, loại video ngang/sai thời lượng/lạc đề TRƯỚC khi tải. Trả về (ok, tiêu đề, lý do hỏng)."""
    hk = HaokanVideoClient(work_dir=work_dir, disable_print=True, max_retries=1)
    parsed = hk.parsefromurl(f"https://haokan.baidu.com/v?vid={vid}", request_overrides={"timeout": 8})
    raw = (parsed[0].get("raw_data") if parsed else None) or {}
    meta = (((raw.get("data") or {}).get("apiData") or {}).get("curVideoMeta")) or {}
    title = (meta.get("title") or "").strip()
    if not meta:
        return False, title, "parse_failed"
    url, reason = pick_haokan_stream(meta, vertical_only)
    if reason == "horizontal":
        return False, title, reason
    if not is_topic_relevant(title, "", "haokan"):
        return False, title, "irrelevant"
    dur = float(meta.get("duration") or 0)
    if dur and (dur < 4.5 or dur > 300):
        return False, title, "duration"
    if not url:
        return False, title, reason
    ok = stream_download_file(url, out_mp4, headers={"Referer": "https://haokan.baidu.com/"})
    return ok, title, "" if ok else "download_failed"


def download_cn_candidate(cand: dict, staging_dir: str) -> dict | None:
    """Tải một link. Hỏng thì trả None và ghi lý do vào cand['fail'] (dùng cho SkipCache và báo cáo)."""
    pf = cand["platform"]
    if pf in ("youtube", "youtube_shorts"):
        return None  # HARD BLOCK ON YOUTUBE
    iid = cand["item_id"]
    uid = uuid.uuid4().hex[:7]
    tmp_mp4 = os.path.join(staging_dir, f"{pf}_{re.sub(r'[^A-Za-z0-9_-]', '_', iid)}_{uid}.mp4")

    try:
        rtitle = cand.get("title") or ""
        q_origin = cand.get("query", "")
        raw_url = cand.get("raw_url") or cand["url"]

        if pf == "bilibili":
            ok, rtitle = download_bilibili_mp4(iid, cand.get("cid"), tmp_mp4, rtitle)
            if not ok:
                cand["fail"] = "download_failed"
                if os.path.exists(tmp_mp4):
                    os.remove(tmp_mp4)
                return None
        elif pf == "haokan":
            ok, rtitle, why = fetch_haokan(iid, tmp_mp4, staging_dir, ACTIVE_TOPIC["vertical_only"])
            if not ok:
                cand["fail"] = why
                if os.path.exists(tmp_mp4):
                    os.remove(tmp_mp4)
                return None
        elif pf == "zhihu":
            ydl_opts = {
                "outtmpl": tmp_mp4,
                "format": "best[ext=mp4][height<=1920]/best",
                "quiet": True,
                "no_warnings": True,
                "socket_timeout": 12,
            }
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                inf = ydl.extract_info(cand["url"], download=False)
                rtitle = (inf.get("title") or rtitle).strip()
                if not is_strict_vslg_relevant(rtitle, cand.get("snippet", ""), pf, q_origin):
                    cand["fail"] = "irrelevant"
                    return None
                zw, zh = int(inf.get("width") or 0), int(inf.get("height") or 0)
                if ACTIVE_TOPIC["vertical_only"] and zw > 0 and zh > 0 and zh / float(zw) < 1.12:
                    cand["fail"] = "horizontal"
                    return None
                ydl.download([cand["url"]])
        else:
            dl_ok = False
            cand["fail"] = "parse_failed"
            if pf == "xiaohongshu" and "xsec_token=" in raw_url:
                ok_tok, rtitle = download_xhs_direct_token(raw_url, tmp_mp4, rtitle)
                if ok_tok and is_strict_vslg_relevant(rtitle, cand.get("snippet", ""), pf, q_origin):
                    dl_ok = True
                elif os.path.exists(tmp_mp4):
                    os.remove(tmp_mp4)

            if not dl_ok:
                client_map = {
                    "weibo": [CommonVideoClientBuilder.REGISTERED_MODULES.get("KedouVideoClient")],
                    "acfun": [CommonVideoClientBuilder.REGISTERED_MODULES.get("KedouVideoClient"), AcFunVideoClient],
                }
                clients = client_map.get(pf, [CommonVideoClientBuilder.REGISTERED_MODULES.get("KedouVideoClient")])
                for cls in clients:
                    if not cls:
                        continue
                    cl = cls(work_dir=staging_dir, disable_print=True, max_retries=1)
                    parsed = cl.parsefromurl(cand["url"], request_overrides={"timeout": 10})
                    if not parsed:
                        continue
                    v0 = parsed[0]
                    dl_url = v0.get("download_url") or ""
                    if v0.get("err_msg") or not dl_url:
                        continue
                    if pf == "xiaohongshu":
                        if any(h in dl_url for h in ("ci.xiaohongshu.com", "sns-webpic", "sns-img")):
                            cand["fail"] = "image_note"
                            return None
                        if "/stream/1/10/19/" in dl_url or "_19.mp4" in dl_url:
                            cand["fail"] = "watermark"
                            return None
                    rtitle = (v0.get("title") or rtitle).strip()
                    if not is_strict_vslg_relevant(rtitle, f"{cand.get('title','')} {cand.get('snippet','')}", pf, q_origin):
                        cand["fail"] = "irrelevant"
                        return None
                    cand["fail"] = "download_failed"

                    hdrs = dict(v0.get("default_download_headers") or {})
                    if pf == "weibo":
                        hdrs.setdefault("Referer", "https://weibo.com/")
                    elif pf == "kuaishou":
                        hdrs.setdefault("Referer", "https://www.kuaishou.com/")
                    urls_try = [dl_url]
                    if "sns-video-v6.xhscdn.com" in dl_url:
                        urls_try.append(dl_url.replace("sns-video-v6.xhscdn.com", "sns-video-bd.xhscdn.com"))
                        urls_try.append(dl_url.replace("sns-video-v6.xhscdn.com", "sns-video-qc.xhscdn.com"))

                    for ut in urls_try:
                        if stream_download_file(ut, tmp_mp4, headers=hdrs, cookies=v0.get("default_download_cookies") or None):
                            dl_ok = True
                            break
                    if dl_ok:
                        meta_pre = probe_video_vertical(tmp_mp4)
                        aud_u = v0.get("audio_download_url")
                        if meta_pre and meta_pre["is_vertical"] and not meta_pre["has_audio"] and aud_u:
                            aud_p = tmp_mp4 + ".mp3"
                            if stream_download_file(aud_u, aud_p, headers=dict(v0.get("default_audio_download_headers") or {})):
                                mux_p = tmp_mp4 + "_mux.mp4"
                                subprocess.run(["ffmpeg", "-y", "-i", tmp_mp4, "-i", aud_p, "-c:v", "copy", "-c:a", "aac", "-shortest", mux_p], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=25)
                                if os.path.exists(mux_p) and os.path.getsize(mux_p) > 60_000:
                                    shutil.move(mux_p, tmp_mp4)
                            if os.path.exists(aud_p):
                                os.remove(aud_p)
                        break
            if not dl_ok:
                if os.path.exists(tmp_mp4):
                    os.remove(tmp_mp4)
                return None

        meta = probe_video_vertical(tmp_mp4)
        if not meta or (ACTIVE_TOPIC["vertical_only"] and not meta["is_vertical"]) or meta["duration"] < 4.5 or meta["duration"] > 300.0:
            if not meta:
                cand["fail"] = "bad_file"
            elif ACTIVE_TOPIC["vertical_only"] and not meta["is_vertical"]:
                cand["fail"] = "horizontal"
            else:
                cand["fail"] = "duration"
            if os.path.exists(tmp_mp4):
                os.remove(tmp_mp4)
            return None

        cand.pop("fail", None)
        return {
            "platform": pf,
            "item_id": iid,
            "url": cand["url"],
            "title": rtitle or cand.get("title") or "",
            "query": q_origin,
            "local_path": tmp_mp4,
            "width": meta["width"],
            "height": meta["height"],
            "duration": meta["duration"],
            "douyin_vid": meta["douyin_vid"],
        }
    except Exception as ex:
        cand["fail"] = f"error:{type(ex).__name__}"
        if os.path.exists(tmp_mp4):
            try:
                os.remove(tmp_mp4)
            except OSError:
                pass
        return None


def build_download_queue(pool_by_pf: dict, platforms: list[str]) -> list[dict]:
    """Xếp xen kẽ theo trọng số. Nền tảng không có trọng số vẫn được 1 lượt mỗi vòng, không bị bỏ rơi."""
    lists = {pf: list(pool_by_pf[pf].values()) for pf in platforms if pool_by_pf.get(pf)}
    queue = []
    while any(lists.values()):
        for pf in sorted(lists, key=lambda p: -PLATFORM_WEIGHTS.get(p, 1)):
            w = PLATFORM_WEIGHTS.get(pf, 1)
            queue.extend(lists[pf][:w])
            lists[pf] = lists[pf][w:]
    return queue


def load_cached_scratch_candidates(scratch_root: str) -> list[dict]:
    out = []
    if not scratch_root or not os.path.exists(scratch_root):
        return out
    for p in glob.glob(os.path.join(scratch_root, "*", "candidates.json")):
        try:
            d = json.load(open(p, encoding="utf-8"))
            if isinstance(d, dict):
                for pf in ("douyin", "xiaohongshu"):
                    for c in d.get(pf, []):
                        if is_strict_vslg_relevant(c.get("title", ""), c.get("snippet", ""), pf):
                            c["platform"] = pf
                            out.append(c)
        except Exception:
            pass
    return out


def run_massive_vertical_campaign(
    max_new_videos: int = 350,
    extra_urls_file: str = "",
    scratch_root: str = "",
    page_start: int = 1,
    seeds_only: bool = False,
):
    t0 = time.time()
    out_dir = ACTIVE_TOPIC["output_dir"]
    csv_path = ACTIVE_TOPIC["csv_path"]
    queries_list = ACTIVE_TOPIC["queries"]
    t_prefix = ACTIVE_TOPIC["prefix"]
    t_def_slug = ACTIVE_TOPIC["default_slug"]
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(FAST_SSD_STAGING, exist_ok=True)

    dedup = DedupManager(config.DRIVE_PROJECT_ROOT if ACTIVE_TOPIC["name"] == "vslg" else out_dir, config.HISTORY_PATH)
    skip = SkipCache(
        config.SKIP_CACHE_PATH,
        vertical_only=ACTIVE_TOPIC["vertical_only"],
        terms=terms_fingerprint(ACTIVE_TOPIC["core_terms"], ACTIVE_TOPIC["action_terms"], ACTIVE_TOPIC["bad_terms"]),
    )
    merged_b = sync_booster_records(dedup)
    existing_files = set(os.listdir(out_dir)) if os.path.exists(out_dir) else set()
    existing_count = len([f for f in existing_files if f.lower().endswith(".mp4")])
    print(
        f"[Init | Topic={ACTIVE_TOPIC['name']} | Prefix={t_prefix}] Output='{out_dir}' has {existing_count} MP4s (synced {merged_b} extra records). "
        f"Dedup URLs={len(dedup.known_urls)}, VIDs={len(dedup.known_vids)}, PlatformIDs={len(dedup.known_platform_ids)}, link hỏng đã nhớ={len(skip)}",
        flush=True,
    )

    platforms = ["douyin", "xiaohongshu", "bilibili", "kuaishou", "haokan", "ixigua", "weibo", "zhihu", "acfun", "weishi"]
    pool_by_pf = defaultdict(dict)
    priority_seeds = []
    skipped_known_bad = 0

    def add_candidates(cands):
        nonlocal skipped_known_bad
        for c in cands:
            pf, iid = c["platform"], c["item_id"]
            if dedup.is_duplicate_candidate(c["url"], pf, iid) or any(iid[-12:] in fn for fn in existing_files):
                continue
            if skip.should_skip(pf, iid):
                skipped_known_bad += 1
                continue
            pool_by_pf[pf].setdefault(iid, c)

    # 0. Load optional extra direct URLs file (e.g. from authenticated browser subagent!)
    if extra_urls_file and os.path.exists(extra_urls_file):
        for line in open(extra_urls_file, encoding="utf-8"):
            u = line.strip()
            if not u or u.startswith("#") or "youtube" in u.lower() or "youtu.be" in u.lower():
                continue
            for pf, (_, rgx, tmpl) in CN_SITE_PATTERNS.items():
                m = rgx.search(u)
                if m:
                    iid = m.group(1)
                    cu = tmpl.format(id=iid)
                    if not dedup.is_duplicate_candidate(cu, pf, iid) and not any(iid[-12:] in fn for fn in existing_files):
                        cand_obj = {"platform": pf, "item_id": iid, "url": cu, "raw_url": u, "title": "", "snippet": "", "query": "direct_seed"}
                        pool_by_pf[pf][iid] = cand_obj
                        priority_seeds.append(cand_obj)
                    break
        print(f"  [Seed URLs] Queued {len(priority_seeds)} fresh authenticated direct seed URLs!", flush=True)

    if not seeds_only:
        # 1. Load cached undownloaded candidates from scratch
        add_candidates(load_cached_scratch_candidates(scratch_root))

        # 2. Bilibili Direct API (via curl_cffi Chrome TLS!) + Vertical Dimension Pre-Check
        bili_q_list = (queries_list[90:] + queries_list[:60]) if len(queries_list) > 90 else list(queries_list)
        bili_deferred: list[str] = []
        bili_kw = dict(dedup=dedup, existing_files=existing_files, page_start=page_start, pages_per_q=2, max_bvs_to_check=420, skip=skip)
        add_candidates(discover_bilibili_vertical(bili_q_list, deferred=bili_deferred, **bili_kw))

        # 3. Baidu Haokan Direct API
        add_candidates(discover_haokan_api(queries_list))

        # 4. Yahoo Multi-Platform Discovery across all Chinese portals
        yahoo_pfs = ["douyin", "xiaohongshu", "weibo", "ixigua", "haokan", "acfun", "zhihu"]
        for clist in discover_yahoo_multi_cn(queries_list, yahoo_pfs, page_start=page_start, pages_dy=3, pages_other=2).values():
            add_candidates(clist)

        # 5. Mainland Baidu Mobile + 360 Search Discovery
        for clist in discover_mbaidu_and_360_cn(queries_list, platforms).values():
            add_candidates(clist)

        # 6. Bilibili đã được nghỉ trong lúc chạy các nguồn trên: chạy nốt từ khóa còn lại
        if bili_deferred:
            print(f"  [Bilibili] Chạy tiếp {len(bili_deferred)} từ khóa để lại lúc bị chặn", flush=True)
            still: list[str] = []
            add_candidates(discover_bilibili_vertical(bili_deferred, deferred=still, **bili_kw))
            if still:
                print(f"  [Bilibili] Vẫn bị chặn: {len(still)} từ khóa chưa tìm được trong đợt này", flush=True)

    print("\n[Discovery Summary — Brand-New Unseen Candidates by Chinese Platform]:", flush=True)
    for pf in platforms:
        print(f"  - {pf:12s}: {len(pool_by_pf[pf])} unseen candidates", flush=True)

    if skipped_known_bad:
        print(f"  (bỏ qua {skipped_known_bad} link đã biết là hỏng/ngang/lạc đề từ các đợt trước)", flush=True)

    queue = build_download_queue(pool_by_pf, platforms)

    print(f"[Download Engine] Total queued candidates={len(queue)} | Target new vertical videos={max_new_videos}\n", flush=True)

    saved_new = 0
    saved_by_pf = defaultdict(int)
    tried_by_pf = defaultdict(int)
    fails_by_pf = defaultdict(lambda: defaultdict(int))

    def note_fail(c, reason):
        fails_by_pf[c["platform"]][reason] += 1
        skip.add(c["platform"], c["item_id"], reason)

    q_idx = 0
    batch_size = 24

    while q_idx < len(queue) and saved_new < max_new_videos:
        batch = queue[q_idx : q_idx + batch_size]
        q_idx += len(batch)

        pool = concurrent.futures.ThreadPoolExecutor(max_workers=8)
        try:
            futs = {pool.submit(download_cn_candidate, c, FAST_SSD_STAGING): c for c in batch}
            done_f, late_f = concurrent.futures.wait(futs, timeout=50)
            not_started = {fut for fut in late_f if fut.cancel()}
            queue.extend(futs[fut] for fut in not_started)  # chưa kịp chạy: xếp lại cuối hàng
            for fut, c in futs.items():
                if fut not in not_started:
                    tried_by_pf[c["platform"]] += 1
            for fut in late_f - not_started:
                note_fail(futs[fut], "timeout")
            for fut in done_f:
                try:
                    res = fut.result()
                except Exception as ex:
                    note_fail(futs[fut], f"error:{type(ex).__name__}")
                    continue
                if not res:
                    note_fail(futs[fut], futs[fut].get("fail") or "unknown")
                    continue
                if saved_new >= max_new_videos:
                    if os.path.exists(res["local_path"]):
                        try:
                            os.remove(res["local_path"])
                        except OSError:
                            pass
                    continue

                is_dup, md5_v = dedup.is_duplicate_file(res["local_path"], res["douyin_vid"])
                if is_dup:
                    note_fail(futs[fut], "duplicate")
                    try:
                        os.remove(res["local_path"])
                    except OSError:
                        pass
                    continue

                pf = res["platform"]
                pf_disp = PF_DISPLAY.get(pf, pf.capitalize())
                short_id = re.sub(r"[^A-Za-z0-9]", "", res["item_id"])[-12:]
                vcand = VideoCandidate(pf, res["item_id"], res["url"], res["title"], "", ACTIVE_TOPIC["name"], res["query"])
                dmed = DownloadedMedia(vcand, res["local_path"], res["title"], res["duration"], res["width"], res["height"], res["douyin_vid"])
                heur = analyze_heuristic(dmed, "", default_slug=t_def_slug)
                orient_tag = "Doc9x16_" if res["height"] > res["width"] else "Ngang_"
                fname = f"{t_prefix}_{orient_tag}{sanitize_slug(heur.vn_slug, t_def_slug)}_{pf_disp}_{short_id}.mp4"
                dest_path = os.path.join(out_dir, fname)
                if os.path.exists(dest_path):
                    base, ext = os.path.splitext(fname)
                    fname = f"{base}_{uuid.uuid4().hex[:4]}{ext}"
                    dest_path = os.path.join(out_dir, fname)

                shutil.move(res["local_path"], dest_path)
                saved_new += 1
                saved_by_pf[pf] += 1

                rec = {
                    "topic": ACTIVE_TOPIC["name"],
                    "filename": fname,
                    "saved_path": dest_path,
                    "platform": pf,
                    "platform_id": f"{pf}:{res['item_id']}",
                    "url": res["url"],
                    "title": res["title"],
                    "duration_sec": res["duration"],
                    "resolution": f"{res['width']}x{res['height']}",
                    "is_vertical": res["height"] > res["width"],
                    "summary_vi": f"[{res['width']}x{res['height']}, {res['duration']}s] {res['title'][:150]}",
                    "douyin_vid": res["douyin_vid"],
                    "md5": md5_v,
                }
                dedup.register(rec)

                if saved_new % 10 == 0 or saved_new <= 5:
                    print(
                        f"  [Saved +{saved_new} | Total={existing_count + saved_new}] {fname} ({res['width']}x{res['height']}, {res['duration']}s) | Mix={dict(saved_by_pf)}",
                        flush=True,
                    )
                if saved_new % 25 == 0:
                    rebuild_vertical_csv(out_dir, csv_path, dedup.history_records)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    # Final CSV sync & staging cleanup
    total_csv_rows = rebuild_vertical_csv(out_dir, csv_path, dedup.history_records)
    shutil.rmtree(FAST_SSD_STAGING, ignore_errors=True)
    print("\n[Kết quả theo nguồn] nguồn: đã thử / lưu được | lý do hỏng", flush=True)
    for pf in platforms:
        if tried_by_pf[pf]:
            why = ", ".join(f"{k}={v}" for k, v in sorted(fails_by_pf[pf].items(), key=lambda kv: -kv[1]))
            print(f"  - {pf:12s}: {tried_by_pf[pf]} / {saved_by_pf[pf]} | {why}", flush=True)
    print(
        f"\n[CAMPAIGN WAVE COMPLETE in {time.time()-t0:.1f}s] Added +{saved_new} new videos ({dict(saved_by_pf)}) -> Folder Total = {total_csv_rows} MP4s in '{out_dir}'!",
        flush=True,
    )


def main():
    ap = argparse.ArgumentParser(description="Multi-Platform Chinese Short-Video AI Crawler (Any Topic/Product)")
    ap.add_argument("--preset", default="", help="Topic preset name or JSON path (e.g. 'vslg' or 'presets/template_topic.json')")
    ap.add_argument("--query", action="append", help="Chinese search keyword(s) for any new topic/product (repeatable)")
    ap.add_argument("--keywords-file", default="", help="Text file of Chinese search keywords (one per line)")
    ap.add_argument("--must-contain", default="", help="Comma-separated core Chinese keywords required in video title")
    ap.add_argument("--exclude", default="", help="Comma-separated negative keywords to exclude")
    ap.add_argument("--output-dir", default="", help="Target folder to save downloaded MP4s and CSV manifest")
    ap.add_argument("--prefix", default="", help="Filename prefix for the topic (e.g. 'TayDauMo', 'DoGiaDung', 'MyPham')")
    ap.add_argument("--allow-horizontal", action="store_true", help="Also allow 16:9 horizontal videos (default: vertical 9:16 only)")
    ap.add_argument("--max-new", type=int, default=350, help="Max new videos to download in this run")
    ap.add_argument("--urls-file", default="", help="Optional text file of direct Douyin/Xiaohongshu/CN URLs")
    ap.add_argument("--scratch-root", default="")
    ap.add_argument("--page-start", type=int, default=1, help="Search pagination start page (1, 2, 3...)")
    ap.add_argument("--seeds-only", action="store_true", help="Only download URLs from --urls-file without running web search")
    args = ap.parse_args()

    configure_topic_profile(
        preset=args.preset,
        queries=args.query,
        keywords_file=args.keywords_file,
        must_contain=args.must_contain,
        exclude=args.exclude,
        output_dir=args.output_dir,
        prefix=args.prefix,
        allow_horizontal=args.allow_horizontal,
    )
    run_massive_vertical_campaign(
        max_new_videos=args.max_new,
        extra_urls_file=args.urls_file,
        scratch_root=args.scratch_root,
        page_start=args.page_start,
        seeds_only=args.seeds_only,
    )


if __name__ == "__main__":
    main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)
