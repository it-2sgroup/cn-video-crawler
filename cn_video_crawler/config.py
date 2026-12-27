"""Configuration and default keyword pool for CN Multi-Platform Short-Video AI Crawler."""
import os

# Thư mục Google Drive cũ: CHỈ đọc tên file để chống trùng, không bao giờ ghi vào đây
DRIVE_PROJECT_ROOT = os.environ.get("CN_CRAWLER_DRIVE_ROOT", r"G:\My Drive\1. VỆ SINH LỒNG GIẶT - SAIZA")

# Local workspace staging & metadata cache (stored under DATA_ROOT per D:\project\AGENTS.md)
DATA_ROOT = os.environ.get("DATA_ROOT", r"D:\data")
LOCAL_WORK_DIR = os.environ.get("CN_CRAWLER_DATA", os.path.join(DATA_ROOT, "cn-video-crawler"))
STAGING_DIR = os.path.join(LOCAL_WORK_DIR, "staging")
SHEETS_DIR = os.path.join(LOCAL_WORK_DIR, "contact_sheets")
HISTORY_PATH = os.path.join(LOCAL_WORK_DIR, "crawl_history.json")
SKIP_CACHE_PATH = os.path.join(LOCAL_WORK_DIR, "skip_candidates.jsonl")

# Nơi lưu video mặc định khi không truyền --output-dir / --preset (luôn ở ổ D, theo D:\project\AGENTS.md)
OUTPUTS_DIR = os.path.join(LOCAL_WORK_DIR, "outputs")
DEFAULT_OUTPUT_DIR = os.path.join(OUTPUTS_DIR, "vslg_cli")

# Expanded 10-platform ecosystem (Chinese mainland + Pan-Asian/Global no-watermark sources)
SUPPORTED_PLATFORMS = [
    "douyin",
    "xiaohongshu",
    "weibo",
    "haokan",
    "ixigua",
    "zhihu",
    "acfun",
    "bilibili",
    "tiktok",
    "youtube_shorts",
]

# Video duration constraints (seconds) - keep punchy short/mid-form clips
MIN_DURATION_SEC = 5
MAX_DURATION_SEC = 180

# Deep & broad Chinese mainland queries (for Douyin, Xiaohongshu, Ixigua, Zhihu, AcFun, Bilibili, Weibo)
BROAD_VSLG_QUERIES = [
    # Deep new sub-niches & high-contrast visual hooks
    "洗衣机洗出紫菜",
    "洗衣机洗出海带汤",
    "波轮洗衣机底座有多脏",
    "洗衣机拆洗前后对比",
    "清洗波轮洗衣机全过程",
    "家政小哥清洗洗衣机",
    "滚筒洗衣机胶圈黑霉",
    "洗衣机排水管排出脏水",
    "日本洗衣机槽清洁剂",
    "威猛先生洗衣机清洁剂",
    "滴露洗衣机除菌液实测",
    "爆炸盐清洗洗衣机",
    "柠檬酸清洗洗衣机水垢",
    "洗衣机半年没洗有多脏",
    "白醋小苏打清洗洗衣机",
    "氧净泡洗衣机黑渣",
    "宿舍公用洗衣机清洁",
    "洗衣机排污口清理脏水",
    # Proven core broad queries
    "沉浸式清洁洗衣机",
    "沉浸式洗洗衣机",
    "租房洗衣机清洗",
    "出租屋洗衣机清洁",
    "洗衣机大扫除",
    "三年没洗的洗衣机",
    "洗衣机洗出脏东西",
    "洗衣机泡出黑水",
    "洗衣机槽清洁剂",
    "过碳酸钠洗洗衣机",
    "洗衣机泡腾片清洁",
    "滚筒洗衣机深度清洁",
    "波轮洗衣机深度清洁",
    "拆洗洗衣机内筒",
]

# Pan-Asian & Global viral washing-machine tub cleaning queries (for TikTok & YouTube Shorts - 0% watermark)
GLOBAL_SHORT_QUERIES = [
    # Simplified & Traditional Chinese (TW/HK/CN reuploads)
    "洗衣机槽清洁剂 脏水",
    "沉浸式清洗洗衣机",
    "過碳酸鈉 洗洗衣機 黑渣",
    "洗衣機槽清潔劑 海苔",
    "清洗洗衣機 髒水",
    # Japanese (famous for ultra-graphic 'wakame' black flakes floating in top-load tubs!)
    "洗濯槽クリーナー ごっそり",
    "洗濯槽 掃除 ワカメ",
    "オキシ漬け 洗濯槽 汚れ",
    # Korean (appliance deep-clean & tub cleaner demos)
    "세탁조 클리너 청소",
    "세탁기 통세척 더러운물",
    # English / Global satisfying deep clean
    "washing machine tub cleaner dirty water",
    "deep cleaning filthy washing machine sludge",
]

SCENE_QUERIES = {
    "General_VSLG": BROAD_VSLG_QUERIES,
}

# Multi-language relevance terms (Simplified CN, Traditional CN, JP, KR, EN, VI)
CORE_RELEVANCE_TERMS = [
    "洗衣机", "内筒", "内桶", "内胆", "滚筒", "波轮", "槽清洁", "槽清洗", "洁桶", "桶自洁", "筒自洁",
    "洗衣桶", "泡桶", "三脚架", "沫檬", "沐檬", "清洁除垢实验",
    "洗衣機", "洗衣槽", "內槽",
    "洗濯機", "洗濯槽",
    "세탁기", "세탁조", "통세척",
    "washing machine", "washer", "washing tub", "drum clean",
    "máy giặt", "lồng giặt",
]

CLEANING_ACTION_TERMS = [
    "洗", "清", "洁", "脏", "垢", "霉", "泡", "浸", "黑", "污", "排", "菌", "味", "粉", "剂", "片", "过碳酸钠", "氧", "拆",
    "溶", "实验", "实测", "测评", "对比", "净", "药水", "草酸", "柠檬酸",
    "髒", "潔", "過碳酸鈉", "海苔",
    "掃除", "クリーナー", "汚れ", "ワカメ", "オキシ", "カビ", "洗浄",
    "청소", "클리너", "분해", "더러운", "곰팡이",
    "clean", "dirty", "filthy", "sludge", "grime", "mold", "descal", "tablet", "powder", "soak",
    "vệ sinh", "tẩy", "cặn",
]

NEGATIVE_TERMS = [
    "电视剧", "电影", "综艺", "MV", "歌曲", "王者荣耀", "和平精英", "穿搭", "化妆",
    "怎么选", "选购", "买哪款", "推荐榜", "双十一", "国补", "分区洗衣机", "迷你洗衣机推荐",
    "不脱水", "不进水", "不转", "故障代码", "换轴承", "换离合器", "维修教程", "蛙博士", "毛衣缩水",
    "三立新聞", "東森新聞", "新闻", "新聞", "news", "unboxing new washer", "buying guide"
]
