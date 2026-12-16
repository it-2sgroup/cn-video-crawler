"""AI Visual & Semantic Scene Analyzer + Smart Scene Filename Formatter."""
import base64
import json
import os
import re
import subprocess
from dataclasses import dataclass
from typing import List, Optional
import requests

from .downloader import DownloadedMedia


@dataclass
class SceneAnalysis:
    is_relevant: bool
    has_platform_watermark: bool
    scenes: List[str]  # Subset of ["Canh1", "Canh2", "Canh3"]
    vn_slug: str
    summary_vi: str
    contact_sheet_path: str
    method: str  # "gemini_vision" or "semantic_heuristic"


def generate_contact_sheet(video_path: str, duration: float, out_jpg: str) -> Optional[str]:
    os.makedirs(os.path.dirname(out_jpg), exist_ok=True)
    fps = max(16.0 / max(duration, 4.0), 0.08)
    vf = f"fps={fps:.4f},scale=300:-1,tile=4x4"
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", video_path, "-vf", vf, "-frames:v", "1", "-q:v", "3", out_jpg],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=45,
        )
        return out_jpg if os.path.exists(out_jpg) else None
    except Exception:
        return None


def analyze_with_gemini_vision(
    sheet_path: str, title: str, platform: str, api_key: str
) -> Optional[SceneAnalysis]:
    if not sheet_path or not os.path.exists(sheet_path):
        return None
    prompt = f"""Bạn là chuyên gia phân tích video viral vệ sinh lồng giặt (bột tẩy lồng giặt).
Đây là bảng 16 khung hình (4x4 theo thứ tự thời gian) của một video từ {platform}. Tiêu đề gốc: "{title}".

Hãy kiểm tra hình ảnh thực tế và phân loại theo 3 cảnh sau:
- "Canh1": Cảnh hook tháo rời lồng giặt inox nhúng/ngâm trực tiếp vào thùng/chậu nước lớn pha chất tẩy làm cặn bẩn tan ra và lồng sáng sạch.
- "Canh2": Cảnh hiệu quả tẩy rửa — bọt sủi đẩy cặn đen/bùn bẩn nổi trong lồng máy giặt, vớt cặn bẩn, hoặc nước bẩn/đen xả ra từ ống thoát nước / cửa xả đáy máy giặt.
- "Canh3": Cảnh hướng dẫn sử dụng / kết quả — xé gói đổ bột/dung dịch tẩy vào lồng máy giặt, bấm nút chọn chế độ (筒自洁 / giặt ngâm), hoặc quay lồng giặt sạch bóng sau khi vệ sinh.

Lưu ý quan trọng:
- Video có chèn phụ đề/chữ tiếng Trung VẪN HỢP LỆ (`has_platform_watermark`: false). Chỉ đánh dấu `has_platform_watermark`: true nếu có logo watermark nền tảng (logo Douyin/TikTok/Kuaishou/Bilibili có ID tài khoản nhảy ở góc).
- Nếu video KHÔNG liên quan tới vệ sinh máy giặt/lồng giặt (ví dụ phim, ca nhạc, quảng cáo khác, chỉ nói chuyện không có cảnh máy giặt), đặt `is_relevant`: false.

Trả về đúng JSON (không markdown):
{{
  "is_relevant": true,
  "has_platform_watermark": false,
  "scenes": ["Canh2", "Canh3"],
  "vn_slug": "DoBotTay_CanDenNoiLen_LongSach",
  "summary_vi": "Đổ bột tẩy vào máy giặt cửa trên, ngâm sủi cặn đen nổi đầy mặt nước và xả sạch"
}}"""
    try:
        with open(sheet_path, "rb") as f:
            b64_img = base64.b64encode(f.read()).decode("ascii")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
        payload = {
            "contents": [
                {
                    "parts": [
                        {"text": prompt},
                        {"inline_data": {"mime_type": "image/jpeg", "data": b64_img}},
                    ]
                }
            ],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
        }
        resp = requests.post(url, json=payload, timeout=30)
        if resp.status_code != 200:
            return None
        cand_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(cand_text)
        scenes = [s for s in parsed.get("scenes", []) if s in ("Canh1", "Canh2", "Canh3")]
        slug = sanitize_slug(parsed.get("vn_slug") or "VeSinhLongGiat")
        return SceneAnalysis(
            is_relevant=bool(parsed.get("is_relevant", False)),
            has_platform_watermark=bool(parsed.get("has_platform_watermark", False)),
            scenes=scenes,
            vn_slug=slug,
            summary_vi=str(parsed.get("summary_vi") or ""),
            contact_sheet_path=sheet_path,
            method="gemini_vision",
        )
    except Exception:
        return None


def analyze_heuristic(media: DownloadedMedia, sheet_path: str = "", default_slug: str = "Video") -> SceneAnalysis:
    text = f"{media.resolved_title} {media.candidate.title} {media.candidate.snippet}"
    scenes: List[str] = []

    # Scene 1 signals: disassembled inner drum soaked/dipped in bucket/vat with descaler
    c1_terms = ["泡桶", "一泡就", "内胆浸泡", "拆洗", "全拆", "拆下", "内筒除垢"]
    if any(t in text for t in c1_terms) or (
        media.candidate.target_scene == "Canh1_HookNhungLong"
        and any(t in text for t in ["内筒", "内胆", "除垢"])
        and "泡" in text
    ):
        scenes.append("Canh1")

    # Scene 2 signals: black sludge, flakes, dirty water draining, filter filth
    c2_terms = ["黑水", "黑渣", "黑泥", "脏水", "脏东西", "污垢", "海苔", "紫菜", "排污", "排水", "飘出来", "泡出", "洗出"]
    if any(t in text for t in c2_terms):
        scenes.append("Canh2")

    # Scene 3 signals: how-to tutorial, pouring powder/cleaner, tub-clean mode, sparkling clean result
    c3_terms = ["教程", "使用方法", "怎么用", "步骤", "手把手", "倒入", "投入", "筒自洁", "标准模式", "正确方法", "测评", "实测"]
    if any(t in text for t in c3_terms):
        scenes.append("Canh3")

    if not scenes:
        if media.candidate.target_scene.startswith("Canh1"):
            scenes = ["Canh1"]
        elif media.candidate.target_scene.startswith("Canh2"):
            scenes = ["Canh2"]
        else:
            scenes = ["Canh3"]

    # Build descriptive Vietnamese slug from detected features
    parts = []
    if "沉浸式" in text:
        parts.append("ImmersiveVeSinh")
    elif "租房" in text or "出租屋" in text or "宿舍" in text:
        parts.append("MayGiatPhongTro")
    elif "大扫除" in text:
        parts.append("TongVeSinhMayGiat")

    if "波轮" in text:
        parts.append("MayCuaTren")
    elif "滚筒" in text:
        parts.append("MayCuaNgang")

    if "过碳酸钠" in text or "活氧" in text or "爆氧" in text or "氧净" in text or "爆炸盐" in text:
        parts.append("BotOxyHoatTinh")
    elif "泡腾片" in text or "清洁片" in text:
        parts.append("VienSuiTayLong")
    elif "粉" in text or "槽清洗剂" in text or "槽清洁剂" in text:
        parts.append("BotTayLongGiat")

    if "过滤网" in text or "滤网" in text:
        parts.append("VeSinhLuoiLoc")
    elif "胶圈" in text or "除霉" in text:
        parts.append("TayMocGioang")
    elif "排污" in text or "排水" in text:
        parts.append("XaCanOngThoat")
    elif "黑水" in text or "脏水" in text:
        parts.append("XaNuocDenBan")
    elif "黑渣" in text or "黑泥" in text or "海苔" in text or "脏东西" in text:
        parts.append("TayCanBanLongGiat")
    elif "拆" in text:
        parts.append("ThaoRuaLongGiat")
    elif "筒自洁" in text or "桶自洁" in text:
        parts.append("CheDoTuVeSinh")
    elif "异味" in text:
        parts.append("KhuMuiLongGiat")

    # Generic Chinese viral short-video format tags (works across all niches/products!)
    if "测评" in text or "实测" in text or "横评" in text:
        parts.append("ReviewThucTe")
    if "对比" in text or "前后" in text:
        parts.append("SoSanhTruocSau")
    if "实验" in text:
        parts.append("ThiNghiem")
    if "教程" in text or "方法" in text or "妙招" in text:
        parts.append("HuongDan")
    if "工厂" in text or "厂家" in text or "源头" in text or "代工" in text:
        parts.append("XuongGoc")
    if "开箱" in text:
        parts.append("Unboxing")

    slug = "_".join(dict.fromkeys(parts)) if parts else default_slug
    return SceneAnalysis(
        is_relevant=True,
        has_platform_watermark=False,
        scenes=scenes,
        vn_slug=sanitize_slug(slug, default_slug),
        summary_vi=media.resolved_title[:120],
        contact_sheet_path=sheet_path or "",
        method="semantic_heuristic",
    )


def sanitize_slug(text: str, fallback: str = "Video") -> str:
    clean = re.sub(r"[^A-Za-z0-9_-]+", "_", text).strip("_")
    clean = re.sub(r"_+", "_", clean)
    return clean[:48] or fallback


def build_scene_filename(scenes: List[str], vn_slug: str, platform: str, item_id: str, prefix: str = "Video") -> str:
    pf_map = {
        "douyin": "Douyin",
        "xiaohongshu": "Xiaohongshu",
        "haokan": "Haokan",
        "ixigua": "Ixigua",
        "zhihu": "Zhihu",
        "acfun": "AcFun",
        "kuaishou": "Kuaishou",
        "bilibili": "Bilibili",
        "weibo": "Weibo",
        "tiktok": "TikTok",
        "youtube_shorts": "YouTubeShorts",
    }
    pf_label = pf_map.get(platform.lower(), platform.capitalize())
    short_id = re.sub(r"[^A-Za-z0-9]", "", item_id)[-12:]
    slug = sanitize_slug(vn_slug)
    return f"{sanitize_slug(prefix)}_{slug}_{pf_label}_{short_id}.mp4"


class VideoSceneAnalyzer:
    def __init__(self, sheets_dir: str, api_key: Optional[str] = None):
        self.sheets_dir = sheets_dir
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        os.makedirs(self.sheets_dir, exist_ok=True)

    def analyze(self, media: DownloadedMedia) -> SceneAnalysis:
        safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", media.candidate.item_id)
        sheet_path = os.path.join(self.sheets_dir, f"{media.candidate.platform}_{safe_id}.jpg")
        generated = generate_contact_sheet(media.local_path, media.duration, sheet_path)

        if self.api_key and generated:
            ai_res = analyze_with_gemini_vision(
                generated, media.resolved_title, media.candidate.platform, self.api_key
            )
            if ai_res is not None:
                return ai_res

        return analyze_heuristic(media, generated or "")
