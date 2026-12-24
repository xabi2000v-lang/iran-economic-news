
import os
import re
import json
import time
import html
import hashlib
import logging
from difflib import SequenceMatcher
from urllib.parse import quote_plus, urljoin, urlparse

import requests
import feedparser
from bs4 import BeautifulSoup

# ================= CONFIG =================

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
CHAT_ID = os.getenv("CHAT_ID", "-1005807864266").strip()
SIGNATURE = "@eco_mohammad1"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SENT_FILE = os.path.join(BASE_DIR, "sent_news.json")
OFFSET_FILE = os.path.join(BASE_DIR, "telegram_offset.json")

API = f"https://api.telegram.org/bot{BOT_TOKEN}/"

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 EconomicNewsBot/5.0"
})

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

# ================= RSS SOURCES =================

IRAN_FEEDS = [
    # خبرگزاری‌ها و رسانه‌های اقتصادی
    "https://www.tasnimnews.com/fa/rss/feed/0/8/0",
    "https://www.irna.ir/rss/tp/1",
    "https://www.isna.ir/rss/tp/5",
    "https://www.mehrnews.com/rss/tp/1",
    "https://www.ilna.ir/rss/tp/6",
    "https://www.khabaronline.ir/rss/tp/1",
    "https://www.eghtesadnews.com/rss",
    "https://www.donya-e-eqtesad.com/rss",
    "https://www.tejaratnews.com/feed",
    "https://www.poolnews.ir/fa/rss/allnews",
    "https://www.yjc.ir/fa/rss/allnews",
    "https://www.irib-news.ir/fa/rss/allnews",

    # جست‌وجوی گسترده اخبار اقتصادی ایران
    "https://news.google.com/rss/search?q=اقتصاد+ایران+OR+بازار+ارز+OR+دلار+OR+تورم&hl=fa&gl=IR&ceid=IR:fa",
    "https://news.google.com/rss/search?q=بورس+OR+سهام+OR+شاخص+کل+OR+فرابورس&hl=fa&gl=IR&ceid=IR:fa",
    "https://news.google.com/rss/search?q=طلا+OR+سکه+OR+قیمت+طلا+OR+قیمت+سکه&hl=fa&gl=IR&ceid=IR:fa",
    "https://news.google.com/rss/search?q=مسکن+OR+اجاره+OR+قیمت+خانه+OR+بازار+املاک&hl=fa&gl=IR&ceid=IR:fa",
    "https://news.google.com/rss/search?q=خودرو+OR+قیمت+خودرو+OR+خودروسازی&hl=fa&gl=IR&ceid=IR:fa",
    "https://news.google.com/rss/search?q=بودجه+OR+یارانه+OR+کالابرگ+OR+حقوق+OR+دستمزد&hl=fa&gl=IR&ceid=IR:fa",
    "https://news.google.com/rss/search?q=نفت+OR+گاز+OR+بنزین+OR+برق+OR+انرژی&hl=fa&gl=IR&ceid=IR:fa",
    "https://news.google.com/rss/search?q=صادرات+OR+واردات+OR+گمرک+OR+تجارت+OR+صنعت&hl=fa&gl=IR&ceid=IR:fa",
    "https://news.google.com/rss/search?q=بانک+OR+وام+OR+تسهیلات+OR+نقدینگی&hl=fa&gl=IR&ceid=IR:fa",
    "https://news.google.com/rss/search?q=کشاورزی+OR+گندم+OR+برنج+OR+مواد+غذایی&hl=fa&gl=IR&ceid=IR:fa",
]

WORLD_FEEDS = [
    "https://news.google.com/rss/search?q=اقتصاد+جهان+OR+بازارهای+جهانی+OR+اقتصاد+آمریکا&hl=fa&gl=IR&ceid=IR:fa",
    "https://news.google.com/rss/search?q=قیمت+نفت+OR+قیمت+طلا+OR+فدرال+رزرو+OR+نرخ+بهره&hl=fa&gl=IR&ceid=IR:fa",
    "https://news.google.com/rss/search?q=تورم+جهانی+OR+اقتصاد+چین+OR+اقتصاد+اروپا&hl=fa&gl=IR&ceid=IR:fa",
    "https://news.google.com/rss/search?q=بازار+سهام+جهانی+OR+بیت+کوین+OR+رمزارز&hl=fa&gl=IR&ceid=IR:fa",
    "https://news.google.com/rss/search?q=قیمت+جهانی+نفت+OR+اوپک+OR+تولید+نفت&hl=fa&gl=IR&ceid=IR:fa",
    "https://news.google.com/rss/search?q=بانک+مرکزی+آمریکا+OR+فدرال+رزرو+OR+نرخ+بهره&hl=fa&gl=IR&ceid=IR:fa",
    "https://news.google.com/rss/search?q=اقتصاد+جهانی+OR+تجارت+جهانی+OR+بازار+جهانی&hl=fa&gl=IR&ceid=IR:fa",
]

# ================= TEXT CLEANING =================

SOURCE_NAMES = [
    "خبرگزاری تسنیم", "تسنیم",
    "خبرگزاری ایرنا", "ایرنا",
    "خبرگزاری ایسنا", "ایسنا",
    "خبرگزاری مهر", "مهرنیوز",
    "خبرگزاری ایلنا", "ایلنا",
    "خبرگزاری فارس", "فارس",
    "خبرگزاری صدا و سیما", "صدا و سیما",
    "باشگاه خبرنگاران جوان", "باشگاه خبرنگاران",
    "خبرآنلاین", "خبر آنلاین",
    "اقتصادنیوز", "دنیای اقتصاد",
    "تجارت نیوز", "تجارت‌نیوز",
    "پول نیوز", "پول‌نیوز",
    "اکوایران", "اقتصاد آنلاین", "اقتصادآنلاین",
    "تابناک", "انتخاب", "همشهری آنلاین",
    "شانا", "ایبنا", "میزان", "مشرق نیوز",
    "رویداد۲۴", "رویداد ۲۴",
    "فرارو", "عصر ایران",
    "Reuters", "Bloomberg", "CNBC", "BBC",
    "Associated Press", "Financial Times",
    "رویترز", "بلومبرگ", "سی‌ان‌بی‌سی",
    "بی‌بی‌سی", "آسوشیتدپرس"
]

def clean_text(value):
    if not value:
        return ""

    soup = BeautifulSoup(str(value), "html.parser")
    text = html.unescape(soup.get_text(" ", strip=True))

    # حذف لینک و ایمیل
    text = re.sub(r"https?://\S+|www\.\S+", " ", text)
    text = re.sub(
        r"\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b",
        " ",
        text,
        flags=re.IGNORECASE
    )

    # حذف نام رسانه‌ها
    for name in sorted(SOURCE_NAMES, key=len, reverse=True):
        text = re.sub(
            re.escape(name),
            " ",
            text,
            flags=re.IGNORECASE
        )

    # حذف عبارت‌های انتساب به رسانه
    text = re.sub(
        r"(به گزارش|به نقل از|به نوشته|به گفته خبرنگار|گزارش اختصاصی|منبع خبر|منابع خبری|منبع|منابع)\s*[:：]?",
        " ",
        text,
        flags=re.IGNORECASE
    )

    # حذف دامنه‌ها
    text = re.sub(
        r"\b[\w-]+\.(ir|com|net|org|news)\b",
        " ",
        text,
        flags=re.IGNORECASE
    )

    # مرتب‌سازی فاصله‌ها و علائم
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([،؛.!؟])", r"\1", text)
    text = re.sub(r"([،؛])\s*[،؛]+", r"\1", text)

    return text.strip(" -|،؛:")

def normalize(text):
    text = clean_text(text).lower()
    text = text.replace("ي", "ی").replace("ك", "ک")
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()

# ================= LANGUAGE FILTER =================

PERSIAN_MARKERS = {
    "از", "به", "در", "برای", "است", "شد", "شود",
    "کرد", "کرده", "اعلام", "گفت", "خواهد", "می",
    "این", "آن", "یک", "با", "را", "بر", "تا",
    "دارد", "ندارد", "افزایش", "کاهش", "کشور",
    "ایران", "قیمت", "بازار", "بانک"
}

ARABIC_WORDS = {
    "الاقتصاد", "اقتصاد", "العالم", "الدول", "السعودية",
    "الإمارات", "مصر", "لبنان", "العراق", "سوريا",
    "اليوم", "أمس", "غدا", "ارتفاع", "انخفاض",
    "أسعار", "سعر", "النفط", "الذهب", "الدولار",
    "البنك", "الأسواق", "شركة", "الرئيس", "الحكومة",
    "بيان", "أعلن", "قال", "الجديد", "العربية"
}

def is_persian(text):
    if not text:
        return False

    text = str(text)
    letters = re.findall(r"[A-Za-zآ-یء]", text)

    if len(letters) < 8:
        return False

    persian_letters = re.findall(r"[آ-یء]", text)
    latin_letters = re.findall(r"[A-Za-z]", text)

    if len(latin_letters) > len(persian_letters) * 0.20:
        return False

    words = set(normalize(text).split())

    if len(words & ARABIC_WORDS) >= 2:
        return False

    if len(words & PERSIAN_MARKERS) == 0:
        return False

    return True

# ================= ECONOMIC FILTER =================

ECONOMIC_WORDS = [
    "اقتصاد", "اقتصادی", "بازار", "بورس", "سهام", "شاخص",
    "دلار", "ارز", "یورو", "طلا", "سکه", "نفت", "بنزین",
    "گاز", "انرژی", "تورم", "گرانی", "قیمت", "مسکن",
    "اجاره", "خودرو", "صنعت", "تولید", "صادرات", "واردات",
    "تجارت", "گمرک", "بانک", "وام", "تسهیلات", "بهره",
    "مالیات", "بودجه", "حقوق", "دستمزد", "یارانه",
    "کالابرگ", "نقدینگی", "سرمایه گذاری", "سرمایه‌گذاری",
    "عرضه", "تقاضا", "تحریم", "فولاد", "پتروشیمی",
    "پالایشگاه", "کشاورزی", "معدن", "بیت کوین",
    "بیت‌کوین", "رمزارز", "کریپتو", "تولید ناخالص",
    "اشتغال", "بازنشستگی", "تامین اجتماعی", "نرخ ارز",
    "نرخ دلار", "نرخ تورم", "بازار جهانی", "سرمایه",
    "خودروسازی", "بورس کالا", "عرضه اولیه", "سود بانکی",
    "بازار سرمایه", "قیمت مسکن", "قیمت خودرو", "قیمت طلا",
    "صنایع", "تولیدکننده", "صنعتی", "صندوق سرمایه"
]

NON_ECONOMIC_WORDS = [
    "فوتبال", "والیبال", "بسکتبال", "ورزشی", "بازیگر",
    "خواننده", "سینما", "تلویزیون", "موسیقی", "کنسرت",
    "تئاتر", "جشنواره فیلم", "هنرمند", "سرگرمی",
    "مدلینگ", "فوتبالیست", "نتیجه بازی", "مسابقه فوتبال",
    "سریال", "فیلم سینمایی", "چهره هنری", "حواشی بازیگران",
    "آلبوم موسیقی", "آهنگ جدید", "ترانه", "نوازنده",
    "نمایشگاه نقاشی", "گالری هنری", "بازیگر سینما",
    "جشنواره موسیقی", "اجرای زنده", "تولید موسیقی",
    "عکس هنری", "نقاشی", "مجسمه سازی", "موسیقی سنتی"
]

def is_economic(title, summary=""):
    text = normalize(title + " " + summary)

    if any(word in text for word in NON_ECONOMIC_WORDS):
        return False

    if not is_persian(title + " " + summary):
        return False

    matches = sum(1 for word in ECONOMIC_WORDS if word in text)

    if matches == 0:
        return False

    return True

# ================= FORMATTING =================

def get_emoji(text):
    text = normalize(text)

    rules = [
        (["نفت", "بنزین", "پالایشگاه"], "🛢️"),
        (["طلا", "سکه"], "🥇"),
        (["دلار", "ارز", "یورو"], "💵"),
        (["بورس", "سهام", "شاخص"], "📈"),
        (["مسکن", "اجاره"], "🏠"),
        (["خودرو", "ماشین"], "🚗"),
        (["بانک", "وام"], "🏦"),
        (["برق", "انرژی", "گاز"], "⚡"),
        (["بیت کوین", "رمزارز", "کریپتو"], "₿"),
        (["کشاورزی", "گندم", "برنج"], "🌾"),
        (["صنعت", "کارخانه", "فولاد"], "🏭"),
        (["صادرات", "واردات", "تجارت"], "🚢"),
        (["تورم", "گرانی", "قیمت"], "📊"),
    ]

    for words, emoji in rules:
        if any(word in text for word in words):
            return emoji

    return "💹"

def format_news(title, summary=""):
    title = clean_text(title)
    summary = clean_text(summary)

    if not title:
        return ""

    emoji = get_emoji(title + " " + summary)

    if summary.lower() == title.lower():
        summary = ""

    if len(summary) > 1600:
        summary = summary[:1600].rsplit(" ", 1)[0] + "..."

    result = f"{emoji} <b>{html.escape(title)}</b>"

    if summary:
        result += f"\n\n📝 {html.escape(summary)}"

    return result

# ================= TELEGRAM =================

def telegram(method, data=None, files=None, timeout=30):
    response = SESSION.post(
        API + method,
        data=data,
        files=files,
        timeout=timeout
    )
    response.raise_for_status()
    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(result.get("description", "Telegram error"))

    return result.get("result")

def send_text(text):
    if not text:
        return False

    full = text + "\n\n" + SIGNATURE

    try:
        telegram("sendMessage", {
            "chat_id": CHAT_ID,
            "text": full[:4000],
            "parse_mode": "HTML",
            "disable_web_page_preview": True
        })
        logging.info("Text published")
        return True
    except Exception:
        logging.exception("Text send failed")
        return False

def send_photo(image_bytes, caption):
    if not image_bytes:
        return send_text(caption)

    full_caption = caption + "\n\n" + SIGNATURE

    try:
        telegram(
            "sendPhoto",
            data={
                "chat_id": CHAT_ID,
                "caption": full_caption[:1000],
                "parse_mode": "HTML"
            },
            files={
                "photo": ("news.jpg", image_bytes, "image/jpeg")
            }
        )
        logging.info("Photo published")
        return True
    except Exception:
        logging.exception("Photo send failed; sending text")
        return send_text(caption)

# ================= IMAGE SEARCH =================

STOP_WORDS = {
    "از", "به", "در", "با", "برای", "که", "این", "آن",
    "را", "و", "یا", "اما", "تا", "بر", "یک", "شد",
    "شود", "کرد", "کرده", "است", "هست", "اعلام",
    "گفت", "گزارش", "جدید", "آخرین", "امروز", "دیروز",
    "خواهد", "می‌شود", "می", "کردند", "شده", "میشود"
}

def download_image(url):
    if not url:
        return None

    try:
        if urlparse(url).scheme not in ("http", "https"):
            return None

        response = SESSION.get(url, timeout=20)
        response.raise_for_status()

        content_type = response.headers.get("Content-Type", "").lower()

        if "image/" not in content_type:
            return None

        if not 5000 <= len(response.content) <= 9_000_000:
            return None

        return response.content

    except Exception:
        logging.warning("Image download failed")
        return None

def extract_article_image(link):
    if not link:
        return None

    try:
        response = SESSION.get(
            link,
            timeout=15,
            allow_redirects=True
        )
        response.raise_for_status()

        if "text/html" not in response.headers.get("Content-Type", ""):
            return None

        soup = BeautifulSoup(response.text, "html.parser")

        image_url = None

        for attr, value in [
            ("property", "og:image"),
            ("name", "twitter:image"),
            ("property", "twitter:image")
        ]:
            tag = soup.find("meta", attrs={attr: value})
            if tag and tag.get("content"):
                image_url = tag["content"]
                break

        if not image_url:
            return None

        return download_image(urljoin(response.url, image_url))

    except Exception:
        logging.warning("Article image unavailable")
        return None

def extract_rss_image(entry):
    candidates = []

    for item in entry.get("media_content", []) or []:
        candidates.append(item.get("url", ""))

    for item in entry.get("media_thumbnail", []) or []:
        candidates.append(item.get("url", ""))

    for item in entry.get("enclosures", []) or []:
        if "image" in item.get("type", "").lower():
            candidates.append(item.get("href") or item.get("url", ""))

    for url in candidates:
        image = download_image(url)
        if image:
            return image

    return None

def manual_image_search(news_text):
    news_text = clean_text(news_text)

    words = [
        w for w in normalize(news_text).split()
        if len(w) >= 3 and w not in STOP_WORDS
    ]

    if len(words) < 2:
        return None

    query_words = list(dict.fromkeys(words))[:7]
    query = " ".join(query_words)

    search_url = (
        "https://news.google.com/rss/search?q="
        + quote_plus(query)
        + "&hl=fa&gl=IR&ceid=IR:fa"
    )

    try:
        feed = feedparser.parse(search_url)

        best_entry = None
        best_score = 0
        source_words = set(query_words)

        for entry in feed.entries[:15]:
            candidate_title = clean_text(entry.get("title", ""))
            candidate_summary = clean_text(entry.get("summary", ""))

            if not is_persian(candidate_title + " " + candidate_summary):
                continue

            candidate_words = set(
                normalize(candidate_title + " " + candidate_summary).split()
            )

            overlap = len(source_words & candidate_words)
            score = overlap / max(1, len(source_words))

            if score > best_score:
                best_score = score
                best_entry = entry

        if not best_entry or best_score < 0.50:
            logging.info("No sufficiently relevant image found")
            return None

        image = extract_article_image(best_entry.get("link", ""))

        if image:
            logging.info("Relevant image found: score %.2f", best_score)

        return image

    except Exception:
        logging.exception("Manual image search failed")
        return None

def publish_news(text, image_bytes=None):
    text = clean_text(text)

    if not is_economic(text):
        return False

    formatted = format_news(text)

    if image_bytes:
        return send_photo(image_bytes, formatted)

    image = manual_image_search(text)

    if image:
        return send_photo(image, formatted)

    return send_text(formatted)

# ================= STATE =================

def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default

def save_json(path, data):
    temp = path + ".tmp"

    with open(temp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    os.replace(temp, path)

def load_offset():
    data = load_json(OFFSET_FILE, {"offset": 0})

    if isinstance(data, dict):
        try:
            return int(data.get("offset", 0))
        except Exception:
            return 0

    return 0

def save_offset(offset):
    save_json(OFFSET_FILE, {"offset": int(offset)})

def load_sent():
    data = load_json(SENT_FILE, [])

    if isinstance(data, list):
        raw_ids = data
        raw_titles = []
    elif isinstance(data, dict):
        raw_ids = data.get("ids", [])
        raw_titles = data.get("titles", [])
    else:
        raw_ids = []
        raw_titles = []

    ids = []

    for item in raw_ids:
        if isinstance(item, str):
            ids.append(item)
        elif isinstance(item, dict):
            value = (
                item.get("id")
                or item.get("hash")
                or item.get("identity")
                or item.get("link")
            )
            if value:
                ids.append(str(value))

    titles = [
        str(x) for x in raw_titles
        if isinstance(x, (str, int, float))
    ]

    return {
        "ids": list(dict.fromkeys(ids)),
        "titles": titles
    }

def save_sent(data):
    data["ids"] = data["ids"][-5000:]
    data["titles"] = data["titles"][-2500:]
    save_json(SENT_FILE, data)

# ================= DUPLICATE FILTER =================

def identity_hash(identity):
    return hashlib.sha256(
        str(identity).encode("utf-8")
    ).hexdigest()

def is_duplicate(title, identity, sent):
    title = normalize(title)

    if not title:
        return True

    key = identity_hash(identity)

    if key in sent["ids"]:
        return True

    for old_title in sent["titles"][-1500:]:
        old = normalize(old_title)

        if not old:
            continue

        similarity = SequenceMatcher(
            None, title, old
        ).ratio()

        if similarity >= 0.84:
            return True

        if len(title) > 25 and (title in old or old in title):
            return True

    return False

def remember_news(title, identity, sent):
    sent["ids"].append(identity_hash(identity))
    sent["titles"].append(title)
    save_sent(sent)

# ================= MANUAL MESSAGES =================

def download_telegram_photo(message):
    photos = message.get("photo", [])

    if not photos:
        return None

    try:
        file_id = photos[-1].get("file_id")
        result = telegram("getFile", {"file_id": file_id})
        file_path = result.get("file_path")

        if not file_path:
            return None

        response = SESSION.get(
            f"https://api.telegram.org/file/bot{BOT_TOKEN}/{file_path}",
            timeout=30
        )
        response.raise_for_status()

        if 5000 <= len(response.content) <= 9_000_000:
            return response.content

    except Exception:
        logging.exception("Telegram photo download failed")

    return None

def process_manual_messages():
    offset = load_offset()

    try:
        updates = telegram("getUpdates", {
            "offset": offset,
            "timeout": 2,
            "allowed_updates": json.dumps(["message"])
        }, timeout=10)

    except Exception:
        logging.exception("getUpdates failed")
        return

    for update in updates or []:
        update_id = update.get("update_id", 0)
        message = update.get("message", {})
        chat = message.get("chat", {})

        try:
            if chat.get("type") != "private":
                continue

            text = (
                message.get("text")
                or message.get("caption")
                or ""
            ).strip()

            if not text or text.startswith("/"):
                continue

            if text.startswith("#خبر"):
                text = text[4:].strip()

            news_text = clean_text(text)

            if not is_economic(news_text):
                telegram("sendMessage", {
                    "chat_id": chat["id"],
                    "text": "این متن به‌عنوان خبر اقتصادی فارسی تأیید نشد و منتشر نشد."
                })
                continue

            image = download_telegram_photo(message)

            if not image:
                image = manual_image_search(news_text)

            formatted = format_news(news_text)

            if image:
                success = send_photo(image, formatted)
            else:
                success = send_text(formatted)

            telegram("sendMessage", {
                "chat_id": chat["id"],
                "text": (
                    "پست در کانال ارسال شد."
                    if success else
                    "ارسال ناموفق بود؛ گزارش خطا را در GitHub Actions بررسی کن."
                )
            })

        except Exception:
            logging.exception("Manual message failed")

        finally:
            offset = max(offset, update_id + 1)
            save_offset(offset)

# ================= RSS PROCESSING =================

def collect_feed(feed_url, region):
    try:
        feed = feedparser.parse(feed_url)
        results = []

        for entry in feed.entries[:30]:
            title = clean_text(entry.get("title", ""))
            summary = clean_text(entry.get("summary", ""))

            if not title:
                continue

            if not is_economic(title, summary):
                continue

            link = entry.get("link", "")
            identity = link or (title + summary[:200])

            results.append({
                "title": title,
                "summary": summary,
                "link": link,
                "identity": identity,
                "entry": entry,
                "region": region
            })

        return results

    except Exception:
        logging.exception("Feed failed: %s", feed_url)
        return []

def process_rss():
    sent = load_sent()

    iran_news = []
    world_news = []

    for url in IRAN_FEEDS:
        iran_news.extend(collect_feed(url, "iran"))

    for url in WORLD_FEEDS:
        world_news.extend(collect_feed(url, "world"))

    seen = set()

    def unique_items(items):
        output = []

        for item in items:
            key = normalize(item["title"])

            if not key or key in seen:
                continue

            if is_duplicate(
                item["title"],
                item["identity"],
                sent
            ):
                continue

            seen.add(key)
            output.append(item)

        return output

    iran_news = unique_items(iran_news)
    world_news = unique_items(world_news)

    # اولویت با اخبار ایران
    selected = iran_news[:16] + world_news[:4]

    if len(selected) < 20:
        remaining = 20 - len(selected)
        selected += iran_news[16:16 + remaining]

    for item in selected:
        try:
            title = clean_text(item["title"])
            summary = clean_text(item["summary"])

            if not is_economic(title, summary):
                continue

            formatted = format_news(title, summary)

            image = extract_rss_image(item["entry"])

            if not image and item["link"]:
                image = extract_article_image(item["link"])

            if image:
                success = send_photo(image, formatted)
            else:
                success = send_text(formatted)

            if success:
                remember_news(
                    title,
                    item["identity"],
                    sent
                )
                time.sleep(2)

        except Exception:
            logging.exception("RSS publication failed")

# ================= MAIN =================

def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is missing in GitHub Secrets")

    logging.info("Economic News Bot started")

    try:
        telegram("deleteWebhook", {
            "drop_pending_updates": "false"
        })
    except Exception:
        logging.warning("Webhook check failed")

    process_manual_messages()
    process_rss()

    logging.info("Economic News Bot finished")

if __name__ == "__main__":
    main()
