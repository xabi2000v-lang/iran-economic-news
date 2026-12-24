
import os
import re
import json
import time
import html
import hashlib
import logging
from difflib import SequenceMatcher
from urllib.parse import urlparse, urljoin, quote_plus

import requests
import feedparser
from bs4 import BeautifulSoup

# ==================================================
# CONFIG
# ==================================================

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
CHAT_ID = os.getenv("CHAT_ID", "-1005807864266").strip()
SIGNATURE = "@eco_mohammad1"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SENT_FILE = os.path.join(BASE_DIR, "sent_news.json")
OFFSET_FILE = os.path.join(BASE_DIR, "telegram_offset.json")

API = f"https://api.telegram.org/bot{BOT_TOKEN}/"

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (compatible; EconomicNewsBot/4.0)"
})

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

# ==================================================
# RSS SOURCES
# ==================================================

IRAN_FEEDS = [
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

    "https://news.google.com/rss/search?q=دلار+OR+تورم+OR+بورس+OR+طلا+OR+مسکن+OR+خودرو&hl=fa&gl=IR&ceid=IR:fa",
    "https://news.google.com/rss/search?q=اقتصاد+ایران+OR+بازار+ارز+OR+قیمت+OR+بانک&hl=fa&gl=IR&ceid=IR:fa",
    "https://news.google.com/rss/search?q=بودجه+OR+یارانه+OR+کالابرگ+OR+حقوق+OR+دستمزد&hl=fa&gl=IR&ceid=IR:fa",
    "https://news.google.com/rss/search?q=خودرو+OR+مسکن+OR+اجاره+OR+صنعت+OR+تولید&hl=fa&gl=IR&ceid=IR:fa",
]

WORLD_FEEDS = [
    "https://news.google.com/rss/search?q=اقتصاد+جهان+OR+بازارهای+جهانی+OR+اقتصاد+آمریکا&hl=fa&gl=IR&ceid=IR:fa",
    "https://news.google.com/rss/search?q=قیمت+نفت+OR+قیمت+طلا+OR+فدرال+رزرو+OR+نرخ+بهره&hl=fa&gl=IR&ceid=IR:fa",
    "https://news.google.com/rss/search?q=تورم+جهانی+OR+اقتصاد+چین+OR+اقتصاد+اروپا&hl=fa&gl=IR&ceid=IR:fa",
    "https://news.google.com/rss/search?q=بازار+سهام+جهانی+OR+بیت+کوین+OR+رمزارز&hl=fa&gl=IR&ceid=IR:fa",
]

# ==================================================
# SOURCE REMOVAL
# ==================================================

SOURCE_NAMES = [
    "خبرگزاری تسنیم",
    "خبرگزاری ایرنا",
    "خبرگزاری ایسنا",
    "خبرگزاری مهر",
    "خبرگزاری ایلنا",
    "خبرگزاری فارس",
    "خبرگزاری صدا و سیما",
    "باشگاه خبرنگاران جوان",
    "خبرآنلاین",
    "اقتصادنیوز",
    "دنیای اقتصاد",
    "تجارت نیوز",
    "تجارت‌نیوز",
    "پول نیوز",
    "پول‌نیوز",
    "اکوایران",
    "اقتصاد آنلاین",
    "اقتصادآنلاین",
    "تابناک",
    "انتخاب",
    "همشهری آنلاین",
    "رویترز",
    "بلومبرگ",
    "فایننشال تایمز",
    "سی ان بی سی",
    "CNBC",
    "Reuters",
    "Bloomberg",
    "Financial Times",
    "MarketWatch",
    "Associated Press",
    "AP News",
]

SOURCE_PHRASES = [
    r"به\s+گزارش",
    r"به\s+نقل\s+از",
    r"به\s+نوشته",
    r"بر\s+اساس\s+گزارش",
    r"گزارش\s+اختصاصی",
    r"منبع\s*[:：]",
    r"منابع\s*[:：]",
    r"منبع\s+خبر\s*[:：]?",
    r"خبرنگار\s+[^،؛\n]+",
    r"ارسالی\s+از\s+[^،؛\n]+",
    r"انتهای\s+پیام",
]

def remove_sources(text):
    if not text:
        return ""

    text = html.unescape(str(text))

    # حذف لینک و ایمیل
    text = re.sub(
        r"https?://\S+|www\.\S+",
        " ",
        text,
        flags=re.I
    )

    text = re.sub(
        r"\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b",
        " ",
        text,
        flags=re.I
    )

    # حذف عبارت منبع همراه نام رسانه
    for phrase in SOURCE_PHRASES:
        text = re.sub(
            phrase + r"\s*[^،؛\n.!؟]*",
            " ",
            text,
            flags=re.I
        )

    # حذف نام رسانه وقتی به صورت انتساب یا امضای انتهای خبر آمده
    for name in SOURCE_NAMES:
        escaped = re.escape(name)

        patterns = [
            r"[\(\[]\s*" + escaped + r"\s*[\)\]]",
            r"(?:^|\s)[\-–—|]\s*" + escaped + r"\s*$",
            r"(?:^|\s)" + escaped + r"\s*$",
            r"(?:^|\s)" + escaped + r"\s*[:：]",
        ]

        for pattern in patterns:
            text = re.sub(pattern, " ", text, flags=re.I)

    # حذف دامنه‌ها
    text = re.sub(
        r"\b[\w-]+\.(?:ir|com|net|org|news|co)\b",
        " ",
        text,
        flags=re.I
    )

    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([،؛.!؟])", r"\1", text)

    return text.strip(" -|،؛")


def clean_text(value):
    if not value:
        return ""

    soup = BeautifulSoup(str(value), "html.parser")
    result = soup.get_text(" ", strip=True)
    result = html.unescape(result)

    return remove_sources(result)


def normalize(text):
    text = clean_text(text).lower()
    text = text.replace("ي", "ی").replace("ك", "ک")
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


# ==================================================
# ECONOMIC FILTER
# ==================================================

ECONOMIC_WORDS = [
    "اقتصاد", "اقتصادی", "بازار", "بورس", "سهام", "شاخص",
    "دلار", "ارز", "یورو", "طلا", "سکه", "نفت", "بنزین",
    "گاز", "انرژی", "تورم", "گرانی", "قیمت", "مسکن",
    "اجاره", "خودرو", "صنعت", "تولید", "صادرات", "واردات",
    "تجارت", "گمرک", "بانک", "وام", "تسهیلات", "بهره",
    "مالیات", "بودجه", "حقوق", "دستمزد", "یارانه",
    "کالابرگ", "نقدینگی", "سرمایه گذاری", "سرمایه‌گذاری",
    "فروش", "خرید", "عرضه", "تقاضا", "تحریم", "فولاد",
    "پتروشیمی", "پالایشگاه", "کشاورزی", "معدن",
    "بیت کوین", "بیت‌کوین", "رمزارز", "کریپتو",
    "تولید ناخالص", "اشتغال", "بازنشستگی", "تامین اجتماعی",
    "قیمت جهانی", "نرخ ارز", "نرخ دلار", "نرخ تورم",
    "بازار جهانی", "سرمایه", "صنایع", "خودروسازی",
    "بورس کالا", "عرضه اولیه", "سود بانکی", "بازار سرمایه",
    "قیمت مسکن", "قیمت خودرو", "قیمت طلا"
]

NON_ECONOMIC_WORDS = [
    "فوتبال", "والیبال", "بسکتبال", "ورزشی", "بازیگر",
    "خواننده", "سینما", "تلویزیون", "موسیقی", "کنسرت",
    "تئاتر", "جشنواره فیلم", "هنرمند", "سرگرمی",
    "مدلینگ", "فوتبالیست", "نتیجه بازی", "مسابقه فوتبال",
    "سریال", "فیلم سینمایی", "چهره هنری", "حواشی بازیگران"
]


def is_economic(title, summary=""):
    text = normalize(title + " " + summary)

    if not any(word in text for word in ECONOMIC_WORDS):
        return False

    if any(word in text for word in NON_ECONOMIC_WORDS):
        strong_words = [
            "اقتصاد", "دلار", "نفت", "تورم", "بورس",
            "طلا", "قیمت", "بانک", "تجارت", "بازار"
        ]

        if not any(word in text for word in strong_words):
            return False

    return True


# ==================================================
# EMOJI AND FORMATTING
# ==================================================

EMOJIS = {
    "oil": "🛢️",
    "gold": "🥇",
    "dollar": "💵",
    "stock": "📈",
    "housing": "🏠",
    "car": "🚗",
    "bank": "🏦",
    "energy": "⚡",
    "crypto": "₿",
    "agriculture": "🌾",
    "industry": "🏭",
    "trade": "🚢",
    "inflation": "📊",
    "default": "💹"
}


def get_emoji(text):
    text = normalize(text)

    rules = [
        (["نفت", "بنزین", "پالایشگاه"], "oil"),
        (["طلا", "سکه"], "gold"),
        (["دلار", "ارز", "یورو"], "dollar"),
        (["بورس", "سهام", "شاخص"], "stock"),
        (["مسکن", "اجاره", "آپارتمان"], "housing"),
        (["خودرو", "ماشین"], "car"),
        (["بانک", "وام", "تسهیلات"], "bank"),
        (["برق", "انرژی", "گاز"], "energy"),
        (["بیت کوین", "رمزارز", "کریپتو"], "crypto"),
        (["کشاورزی", "گندم", "برنج"], "agriculture"),
        (["صنعت", "کارخانه", "فولاد"], "industry"),
        (["صادرات", "واردات", "تجارت", "گمرک"], "trade"),
        (["تورم", "گرانی", "قیمت"], "inflation"),
    ]

    for words, key in rules:
        if any(word in text for word in words):
            return EMOJIS[key]

    return EMOJIS["default"]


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

    if summary:
        return (
            f"{emoji} <b>{html.escape(title)}</b>\n\n"
            f"📝 {html.escape(summary)}"
        )

    return f"{emoji} <b>{html.escape(title)}</b>"


# ==================================================
# IMAGE HANDLING
# ==================================================

def download_image(url):
    if not url:
        return None

    try:
        parsed = urlparse(url)

        if parsed.scheme not in ("http", "https"):
            return None

        response = SESSION.get(url, timeout=20)
        response.raise_for_status()

        content_type = response.headers.get(
            "Content-Type", ""
        ).lower()

        if "image/" not in content_type:
            return None

        if not 5000 <= len(response.content) <= 9_000_000:
            return None

        return response.content

    except Exception as exc:
        logging.warning("Image download failed: %s", exc)
        return None


def extract_rss_image(entry):
    candidates = []

    for item in entry.get("media_content", []) or []:
        candidates.append(item.get("url", ""))

    for item in entry.get("media_thumbnail", []) or []:
        candidates.append(item.get("url", ""))

    for item in entry.get("enclosures", []) or []:
        if "image" in item.get("type", "").lower():
            candidates.append(
                item.get("href") or item.get("url", "")
            )

    for item in entry.get("links", []) or []:
        if "image" in item.get("type", "").lower():
            candidates.append(item.get("href", ""))

    for url in candidates:
        image = download_image(url)
        if image:
            return image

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

        if "text/html" not in response.headers.get(
            "Content-Type", ""
        ):
            return None

        soup = BeautifulSoup(response.text, "html.parser")

        image_url = None

        for attr, value in [
            ("property", "og:image"),
            ("name", "twitter:image"),
            ("property", "twitter:image"),
        ]:
            tag = soup.find("meta", attrs={attr: value})

            if tag and tag.get("content"):
                image_url = tag["content"]
                break

        if not image_url:
            return None

        image_url = urljoin(response.url, image_url)

        return download_image(image_url)

    except Exception as exc:
        logging.warning("Article image unavailable: %s", exc)
        return None


# ==================================================
# MANUAL IMAGE SEARCH
# ==================================================

STOP_WORDS = {
    "از", "به", "در", "با", "برای", "که", "این", "آن",
    "را", "و", "یا", "اما", "تا", "بر", "یک", "شد",
    "شود", "کرد", "کرده", "است", "هست", "اعلام",
    "گفت", "گزارش", "جدید", "آخرین", "امروز", "دیروز",
    "خواهد", "می‌شود", "می شود", "شدند", "کردند"
}


def manual_image_search(news_text):
    news_text = clean_text(news_text)

    if len(news_text) < 15:
        return None

    words = [
        word for word in normalize(news_text).split()
        if len(word) >= 3 and word not in STOP_WORDS
    ]

    if not words:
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

        for entry in feed.entries[:12]:
            candidate = normalize(
                clean_text(entry.get("title", "")) + " " +
                clean_text(entry.get("summary", ""))
            )

            candidate_words = set(candidate.split())

            if not candidate_words:
                continue

            overlap = len(source_words & candidate_words)
            score = overlap / max(1, len(source_words))

            title_similarity = SequenceMatcher(
                None,
                normalize(news_text)[:180],
                normalize(clean_text(entry.get("title", "")))
            ).ratio()

            final_score = max(score, title_similarity)

            if final_score > best_score:
                best_score = final_score
                best_entry = entry

        if not best_entry or best_score < 0.30:
            logging.info(
                "No relevant manual image found. Score=%s",
                best_score
            )
            return None

        link = best_entry.get("link", "")

        if not link:
            return None

        image = extract_article_image(link)

        if image:
            logging.info(
                "Manual image found. Match score=%s",
                best_score
            )

        return image

    except Exception:
        logging.exception("Manual image search failed")
        return None


# ==================================================
# TELEGRAM
# ==================================================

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
        raise RuntimeError(
            result.get("description", "Telegram error")
        )

    return result.get("result")


def send_text(text):
    if not text:
        return False

    full_text = text + "\n\n" + SIGNATURE

    if len(full_text) > 4000:
        full_text = full_text[:3900] + "...\n\n" + SIGNATURE

    try:
        telegram("sendMessage", {
            "chat_id": CHAT_ID,
            "text": full_text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True
        })

        logging.info("Text published")
        return True

    except Exception:
        logging.exception("Text sending failed")
        return False


def send_photo(image_bytes, caption):
    if not image_bytes:
        return send_text(caption)

    full_caption = caption + "\n\n" + SIGNATURE

    if len(full_caption) > 1000:
        full_caption = full_caption[:900] + "...\n\n" + SIGNATURE

    try:
        telegram(
            "sendPhoto",
            data={
                "chat_id": CHAT_ID,
                "caption": full_caption,
                "parse_mode": "HTML"
            },
            files={
                "photo": ("news.jpg", image_bytes, "image/jpeg")
            }
        )

        logging.info("Photo published")
        return True

    except Exception:
        logging.exception("Photo sending failed; text fallback")
        return send_text(caption)


def publish_news(text, image_bytes=None):
    text = clean_text(text)

    if not text:
        return False

    formatted = format_news(text, "")

    if image_bytes:
        return send_photo(image_bytes, formatted)

    image = manual_image_search(text)

    if image:
        return send_photo(image, formatted)

    return send_text(formatted)


# ==================================================
# PERSISTENT STATE
# ==================================================

def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as file:
            return json.load(file)
    except Exception:
        return default


def save_json(path, data):
    temp = path + ".tmp"

    with open(temp, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)

    os.replace(temp, path)


def load_offset():
    data = load_json(OFFSET_FILE, {"offset": 0})

    try:
        return int(data.get("offset", 0))
    except Exception:
        return 0


def save_offset(offset):
    save_json(OFFSET_FILE, {"offset": int(offset)})


def load_sent():
    data = load_json(SENT_FILE, [])

    if isinstance(data, list):
        return {
            "ids": data,
            "titles": []
        }

    if isinstance(data, dict):
        return {
            "ids": data.get("ids", []),
            "titles": data.get("titles", [])
        }

    return {"ids": [], "titles": []}


def save_sent(data):
    data["ids"] = data["ids"][-5000:]
    data["titles"] = data["titles"][-2500:]
    save_json(SENT_FILE, data)


# ==================================================
# DUPLICATE DETECTION
# ==================================================

def identity_hash(identity):
    return hashlib.sha256(
        identity.encode("utf-8")
    ).hexdigest()


def is_duplicate(title, summary, identity, sent):
    normalized_title = normalize(title)

    if not normalized_title:
        return True

    key = identity_hash(identity)

    if key in sent["ids"]:
        return True

    for old_title in sent["titles"][-1500:]:
        old = normalize(old_title)

        if not old:
            continue

        similarity = SequenceMatcher(
            None,
            normalized_title,
            old
        ).ratio()

        if similarity >= 0.84:
            return True

        if len(normalized_title) > 25 and (
            normalized_title in old or old in normalized_title
        ):
            return True

    return False


def remember_news(title, identity, sent):
    key = identity_hash(identity)

    sent["ids"].append(key)
    sent["titles"].append(title)

    save_sent(sent)


# ==================================================
# MANUAL TELEGRAM MESSAGES
# ==================================================

def download_telegram_photo(message):
    photos = message.get("photo", [])

    if not photos:
        return None

    file_id = photos[-1].get("file_id")

    if not file_id:
        return None

    try:
        result = telegram("getFile", {"file_id": file_id})
        file_path = result.get("file_path")

        if not file_path:
            return None

        response = SESSION.get(
            f"https://api.telegram.org/file/bot{BOT_TOKEN}/{file_path}",
            timeout=30
        )
        response.raise_for_status()

        if not 5000 <= len(response.content) <= 9_000_000:
            return None

        return response.content

    except Exception:
        logging.exception("Manual photo download failed")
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

            if not text.startswith("#خبر"):
                continue

            news_text = clean_text(text[4:].strip())

            if not news_text:
                telegram("sendMessage", {
                    "chat_id": chat["id"],
                    "text": "بعد از #خبر متن خبر را بنویس."
                })
                continue

            # عکس پیوست‌شده در اولویت است
            image = download_telegram_photo(message)

            # اگر عکس نداشت، جست‌وجوی عکس مرتبط
            if not image:
                image = manual_image_search(news_text)

            formatted = format_news(news_text, "")

            if image:
                success = send_photo(image, formatted)
            else:
                success = send_text(formatted)

            telegram("sendMessage", {
                "chat_id": chat["id"],
                "text": (
                    "پست برای کانال ارسال شد."
                    if success else
                    "ارسال ناموفق بود. گزارش خطا در Actions موجود است."
                )
            })

        except Exception:
            logging.exception("Manual message error")

        finally:
            offset = max(offset, update_id + 1)
            save_offset(offset)


# ==================================================
# RSS PROCESSING
# ==================================================

def collect_feed(feed_url, region):
    try:
        feed = feedparser.parse(feed_url)

        if getattr(feed, "bozo", False):
            logging.warning("RSS warning: %s", feed_url)

        results = []

        for entry in feed.entries[:30]:
            title = clean_text(entry.get("title", ""))
            summary = clean_text(entry.get("summary", ""))

            if not title or not is_economic(title, summary):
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

    logging.info("Collecting Iranian news")

    for url in IRAN_FEEDS:
        iran_news.extend(collect_feed(url, "iran"))

    logging.info("Collecting world news")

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
                item["summary"],
                item["identity"],
                sent
            ):
                continue

            seen.add(key)
            output.append(item)

        return output

    iran_news = unique_items(iran_news)
    world_news = unique_items(world_news)

    total_limit = 20
    iran_limit = 16
    world_limit = 4

    selected = (
        iran_news[:iran_limit] +
        world_news[:world_limit]
    )

    if len(selected) < total_limit:
        remaining = total_limit - len(selected)

        extra_iran = iran_news[iran_limit:]
        extra_world = world_news[world_limit:]

        selected.extend(extra_iran[:remaining])
        remaining = total_limit - len(selected)

        if remaining > 0:
            selected.extend(extra_world[:remaining])

    logging.info(
        "Selected %s news items: Iran=%s, World=%s",
        len(selected),
        sum(1 for x in selected if x["region"] == "iran"),
        sum(1 for x in selected if x["region"] == "world")
    )

    for item in selected:
        try:
            title = clean_text(item["title"])
            summary = clean_text(item["summary"])

            formatted = format_news(title, summary)

            if not formatted:
                continue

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
            logging.exception("News publication failed")


# ==================================================
# MAIN
# ==================================================

def main():
    if not BOT_TOKEN:
        raise RuntimeError(
            "BOT_TOKEN is missing. Add BOT_TOKEN in GitHub Secrets."
        )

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
