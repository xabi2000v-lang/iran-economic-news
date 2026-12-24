
import os
import re
import json
import time
import html
import hashlib
import logging
import tempfile
from difflib import SequenceMatcher
from urllib.parse import urlparse, urljoin, quote

import requests
import feedparser
from bs4 import BeautifulSoup

# =========================================================
# تنظیمات اصلی
# =========================================================

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
CHAT_ID = os.getenv("CHAT_ID", "-1005807864266").strip()
SIGNATURE = "@eco_mohammad1"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SENT_FILE = os.path.join(BASE_DIR, "sent_news.json")
OFFSET_FILE = os.path.join(BASE_DIR, "telegram_offset.json")

API = f"https://api.telegram.org/bot{BOT_TOKEN}"
TIMEOUT = 25

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36"
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

# =========================================================
# منابع خبری داخلی و خارجی
# =========================================================

RSS_FEEDS = [
    # ایران
    "https://www.tasnimnews.com/fa/rss/feed/0/8/0/اقتصادی",
    "https://www.irna.ir/rss/tp/1",
    "https://www.isna.ir/rss/tp/5",
    "https://www.mehrnews.com/rss/tp/1",
    "https://www.ilna.ir/rss/tp/6",
    "https://www.khabaronline.ir/rss/tp/1",
    "https://www.eghtesadnews.com/rss",
    "https://www.donya-e-eqtesad.com/rss",
    "https://www.tejaratnews.com/feed",
    "https://www.poolnews.ir/fa/rss/allnews",

    # منابع خارجی
    "https://feeds.reuters.com/reuters/businessNews",
    "https://feeds.reuters.com/reuters/financialNews",
    "https://www.cnbc.com/id/10001147/device/rss/rss.html",
    "https://www.cnbc.com/id/100003114/device/rss/rss.html",
    "https://feeds.marketwatch.com/marketwatch/topstories/",
    "https://www.ft.com/?format=rss",
    "https://www.economist.com/finance-and-economics/rss.xml",

    # جست‌وجوی خبری گوگل؛ اقتصاد ایران و جهان
    "https://news.google.com/rss/search?q=economy+OR+inflation+OR+oil+OR+gold+OR+markets&hl=en-US&gl=US&ceid=US:en",
    "https://news.google.com/rss/search?q=اقتصاد+OR+تورم+OR+دلار+OR+بورس+OR+طلا&hl=fa&gl=IR&ceid=IR:fa",
    "https://news.google.com/rss/search?q=Iran+economy+OR+Iran+currency+OR+Iran+oil&hl=en-US&gl=US&ceid=US:en",
]

# =========================================================
# فیلتر اقتصادی
# =========================================================

ECONOMIC_KEYWORDS = [
    "اقتصاد", "اقتصادی", "تورم", "نقدینگی",
    "پایه پولی", "رشد اقتصادی", "تولید ناخالص",
    "بودجه", "کسری بودجه", "مالیات", "یارانه",
    "کالابرگ", "حقوق", "دستمزد", "بازنشستگی",
    "اشتغال", "بیکاری", "صادرات", "واردات",
    "تجارت", "گمرک", "تعرفه", "تحریم اقتصادی",
    "نرخ ارز", "ارز", "دلار", "یورو", "تتر",
    "درهم", "بازار ارز", "سکه", "طلا",
    "طلای جهانی", "اونس", "نفت", "بنزین",
    "گازوئیل", "گاز", "برق", "انرژی",
    "پتروشیمی", "پالایشگاه", "فولاد",
    "خودرو", "خودروساز", "مسکن", "اجاره",
    "وام", "تسهیلات", "بانک", "بانکی",
    "بانک مرکزی", "نرخ بهره", "سود بانکی",
    "بورس", "فرابورس", "شاخص کل", "سهام",
    "سرمایه گذاری", "سرمایه‌گذاری",
    "بازار سرمایه", "عرضه اولیه", "اوراق",
    "صندوق سرمایه", "کریپتو", "رمزارز",
    "ارز دیجیتال", "بیت کوین", "بیت‌کوین",
    "اتریوم", "بایننس", "فدرال رزرو",
    "فدرال‌رزرو", "شاخص قیمت", "قیمت جهانی",
    "قیمت نفت", "قیمت طلا", "قیمت دلار",
    "قیمت خودرو", "قیمت مسکن", "معدن",
    "کارخانه", "تولید", "بازرگانی",
    "بازار جهانی", "کسب و کار", "کسب‌وکار",
    "شرکت بورسی", "سهامدار", "عرضه", "تقاضا"
]

STRONG_ECONOMIC_KEYWORDS = [
    "تورم", "نقدینگی", "پایه پولی", "بودجه",
    "کسری بودجه", "مالیات", "یارانه", "کالابرگ",
    "دستمزد", "حقوق", "نرخ ارز", "دلار",
    "بانک مرکزی", "نرخ بهره", "بورس", "فرابورس",
    "شاخص کل", "بازار سرمایه", "سکه", "طلای جهانی",
    "اونس", "قیمت نفت", "صادرات", "واردات",
    "گمرک", "تعرفه", "تسهیلات", "وام",
    "بیت کوین", "بیت‌کوین", "رمزارز",
    "ارز دیجیتال", "فدرال رزرو", "فدرال‌رزرو",
    "رشد اقتصادی", "تولید ناخالص", "اشتغال",
    "بیکاری", "مسکن", "اجاره", "پتروشیمی",
    "پالایشگاه", "قیمت طلا", "قیمت دلار"
]

NON_ECONOMIC_KEYWORDS = [
    "سینما", "بازیگر", "خواننده", "کنسرت",
    "موسیقی", "تئاتر", "فیلم", "سریال",
    "جشنواره فیلم", "هنرمند", "آلبوم موسیقی",
    "فوتبال", "والیبال", "بسکتبال", "کشتی",
    "تیم ملی", "نتیجه بازی", "ترکیب تیم",
    "گلزنی", "مسابقه ورزشی", "بازیگر سینما",
    "کارگردان", "جشنواره هنری", "نمایشگاه نقاشی"
]

def normalize(text):
    text = html.unescape(str(text or ""))
    text = text.replace("ي", "ی").replace("ك", "ک")
    text = text.replace("\u200c", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip().lower()


def is_economic_news(title, summary=""):
    title = normalize(title)
    summary = normalize(summary)

    if not title or len(title) < 8:
        return False

    strong = any(
        normalize(word) in title
        for word in STRONG_ECONOMIC_KEYWORDS
    )

    non_economic = any(
        normalize(word) in title
        for word in NON_ECONOMIC_KEYWORDS
    )

    if non_economic and not strong:
        return False

    # تیتر باید خودش نشانه اقتصادی داشته باشد
    title_hits = [
        word for word in ECONOMIC_KEYWORDS
        if normalize(word) in title
    ]

    if strong:
        return True

    specific = [
        word for word in title_hits
        if normalize(word) not in {
            "بازار", "قیمت", "شرکت", "تولید",
            "عرضه", "تقاضا"
        }
    ]

    if specific:
        return True

    # فقط متن توضیحات به‌تنهایی برای تأیید کافی نیست
    return False


# =========================================================
# تشخیص موضوع برای انتخاب عکس
# =========================================================

IMAGE_TOPICS = {
    "oil": {
        "words": [
            "نفت", "نفت خام", "بشکه نفت", "پالایشگاه",
            "اوپک", "قیمت نفت", "صادرات نفت",
            "نفت برنت", "نفت وست تگزاس"
        ],
        "query": "crude oil barrels oil refinery petroleum",
        "expected": [
            "oil", "petroleum", "crude", "barrel",
            "refinery", "petrochemical", "opec"
        ]
    },
    "gas": {
        "words": ["گاز", "گاز طبیعی", "صادرات گاز", "ال ان جی"],
        "query": "natural gas LNG gas pipeline",
        "expected": ["gas", "lng", "pipeline", "natural"]
    },
    "gold": {
        "words": ["طلا", "سکه", "اونس", "طلای جهانی", "قیمت طلا"],
        "query": "gold bullion gold bars gold market",
        "expected": ["gold", "bullion", "bar", "coin"]
    },
    "dollar": {
        "words": ["دلار", "نرخ ارز", "بازار ارز", "یورو", "تتر", "درهم"],
        "query": "US dollar banknotes currency exchange",
        "expected": ["dollar", "currency", "banknote", "money", "exchange"]
    },
    "bitcoin": {
        "words": ["بیت کوین", "بیت‌کوین", "btc", "رمزارز", "ارز دیجیتال"],
        "query": "Bitcoin cryptocurrency symbol",
        "expected": ["bitcoin", "cryptocurrency", "btc"]
    },
    "ethereum": {
        "words": ["اتریوم", "ethereum", "eth"],
        "query": "Ethereum cryptocurrency logo",
        "expected": ["ethereum", "ether", "cryptocurrency"]
    },
    "stock": {
        "words": ["بورس", "فرابورس", "شاخص کل", "سهام", "بازار سرمایه"],
        "query": "stock exchange financial market trading",
        "expected": ["stock", "exchange", "trading", "market", "finance"]
    },
    "bank": {
        "words": ["بانک", "بانک مرکزی", "نرخ بهره", "سود بانکی"],
        "query": "central bank banking finance building",
        "expected": ["bank", "banking", "finance", "financial"]
    },
    "inflation": {
        "words": ["تورم", "گرانی", "افزایش قیمت", "شاخص قیمت"],
        "query": "inflation consumer prices shopping price index",
        "expected": ["inflation", "price", "consumer", "economy"]
    },
    "housing": {
        "words": ["مسکن", "خانه", "اجاره", "قیمت ملک", "آپارتمان"],
        "query": "real estate housing apartment buildings",
        "expected": ["housing", "house", "real", "estate", "apartment"]
    },
    "car": {
        "words": ["خودرو", "ماشین", "خودروساز", "قیمت خودرو"],
        "query": "automobile car manufacturing factory",
        "expected": ["car", "automobile", "vehicle", "auto", "factory"]
    },
    "electricity": {
        "words": ["برق", "نیروگاه", "خاموشی", "انرژی برق"],
        "query": "electric power station electricity power plant",
        "expected": ["electric", "electricity", "power", "plant"]
    },
    "trade": {
        "words": ["صادرات", "واردات", "تجارت", "گمرک"],
        "query": "international trade shipping cargo containers port",
        "expected": ["trade", "cargo", "shipping", "container", "port"]
    },
    "industry": {
        "words": ["صنعت", "کارخانه", "تولید", "فولاد", "معدن"],
        "query": "industrial factory manufacturing production",
        "expected": ["industrial", "factory", "manufacturing", "production"]
    },
    "food": {
        "words": ["گندم", "برنج", "غذا", "مواد غذایی", "کشاورزی", "محصولات کشاورزی"],
        "query": "agriculture wheat rice food production",
        "expected": ["agriculture", "wheat", "rice", "food", "farm"]
    }
}


def detect_image_topic(text):
    text = normalize(text)

    # موضوعات خاص اولویت دارند
    priority = [
        "oil", "gas", "gold", "bitcoin", "ethereum",
        "dollar", "stock", "bank", "inflation",
        "housing", "car", "electricity", "trade",
        "food", "industry"
    ]

    for topic in priority:
        info = IMAGE_TOPICS[topic]

        if any(normalize(word) in text for word in info["words"]):
            return topic

    return None


# =========================================================
# جست‌وجوی عکس رایگان Wikimedia Commons
# =========================================================

def search_commons_image(topic):
    if topic not in IMAGE_TOPICS:
        return None

    info = IMAGE_TOPICS[topic]

    api_url = "https://commons.wikimedia.org/w/api.php"

    params = {
        "action": "query",
        "generator": "search",
        "gsrsearch": info["query"],
        "gsrnamespace": 6,
        "gsrlimit": 15,
        "prop": "imageinfo",
        "iiprop": "url|extmetadata",
        "iiurlwidth": 1000,
        "format": "json"
    }

    try:
        response = requests.get(
            api_url,
            params=params,
            headers=HEADERS,
            timeout=TIMEOUT
        )

        response.raise_for_status()
        data = response.json()

        pages = data.get("query", {}).get("pages", {})

        candidates = []

        forbidden = [
            "portrait", "selfie", "woman", "man",
            "girl", "boy", "person", "people",
            "forest", "mountain", "flower",
            "nature landscape", "wedding",
            "celebrity", "actor"
        ]

        for page in pages.values():
            title = normalize(page.get("title", ""))

            image_info = page.get("imageinfo", [])

            if not image_info:
                continue

            item = image_info[0]
            metadata = item.get("extmetadata", {})

            description = ""

            for field in [
                "ImageDescription",
                "ObjectName",
                "Headline"
            ]:
                value = metadata.get(field, {}).get("value", "")
                description += " " + clean_html(value)

            searchable = normalize(title + " " + description)

            # حذف تصاویر انسانی، طبیعت و موضوعات نامربوط
            if any(word in searchable for word in forbidden):
                continue

            expected = info["expected"]

            if not any(word in searchable for word in expected):
                continue

            image_url = (
                item.get("thumburl")
                or item.get("url")
            )

            if not image_url:
                continue

            candidates.append(image_url)

        if candidates:
            return candidates[0]

    except Exception as exc:
        logging.warning("Wikimedia image search failed: %s", exc)

    return None


def download_image(image_url):
    if not image_url:
        return None

    try:
        response = requests.get(
            image_url,
            headers=HEADERS,
            timeout=TIMEOUT,
            stream=True
        )

        response.raise_for_status()

        content_type = response.headers.get("Content-Type", "")

        if not content_type.startswith("image/"):
            return None

        content = response.content

        if len(content) > 8 * 1024 * 1024:
            return None

        suffix = ".jpg"

        if "png" in content_type:
            suffix = ".png"
        elif "webp" in content_type:
            suffix = ".webp"

        temp = tempfile.NamedTemporaryFile(
            delete=False,
            suffix=suffix
        )

        temp.write(content)
        temp.close()

        return temp.name

    except Exception as exc:
        logging.warning("Image download failed: %s", exc)
        return None


def get_manual_image(text):
    topic = detect_image_topic(text)

    if not topic:
        logging.info("No reliable image topic found; text-only.")
        return None

    image_url = search_commons_image(topic)

    if not image_url:
        logging.info("No matching image found for topic %s", topic)
        return None

    return download_image(image_url)


# =========================================================
# ذخیره اطلاعات و جلوگیری از تکرار
# =========================================================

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


def load_sent():
    data = load_json(SENT_FILE, [])

    if isinstance(data, list):
        return data

    return []


def save_sent(sent):
    save_json(SENT_FILE, sent[-5000:])


def load_offset():
    data = load_json(OFFSET_FILE, {"offset": 0})

    try:
        return int(data.get("offset", 0))
    except Exception:
        return 0


def save_offset(offset):
    save_json(OFFSET_FILE, {"offset": int(offset)})


def make_key(entry):
    identity = (
        entry.get("id")
        or entry.get("guid")
        or entry.get("link")
        or entry.get("title")
        or ""
    )

    return hashlib.sha256(
        str(identity).encode("utf-8")
    ).hexdigest()


def is_duplicate(title, sent_titles):
    title = normalize(title)

    for old_title in sent_titles[-500:]:
        old_title = normalize(old_title)

        if not old_title:
            continue

        similarity = SequenceMatcher(
            None,
            title,
            old_title
        ).ratio()

        if similarity >= 0.83:
            return True

    return False


# =========================================================
# ابزارهای خبر و عکس RSS
# =========================================================

def clean_html(raw):
    if not raw:
        return ""

    soup = BeautifulSoup(str(raw), "html.parser")

    for tag in soup(["script", "style", "iframe", "noscript"]):
        tag.decompose()

    text = soup.get_text(" ", strip=True)
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text)

    return text.strip()


def make_summary(entry):
    raw = (
        entry.get("summary")
        or entry.get("description")
        or ""
    )

    summary = clean_html(raw)

    if len(summary) > 700:
        summary = summary[:700].rsplit(" ", 1)[0] + "…"

    return summary


def safe_image_url(url, base=""):
    if not url:
        return None

    url = str(url).strip()

    if url.startswith("//"):
        url = "https:" + url
    elif base:
        url = urljoin(base, url)

    if urlparse(url).scheme not in ("http", "https"):
        return None

    return url


def get_rss_image(entry):
    title = clean_html(entry.get("title", ""))
    topic = detect_image_topic(title)

    # عکس RSS فقط وقتی پذیرفته می‌شود که توضیحاتش با موضوع تیتر
    # همخوانی داشته باشد.
    if not topic:
        return None

    expected = IMAGE_TOPICS[topic]["expected"]
    candidates = []

    for item in entry.get("media_content", []) or []:
        if isinstance(item, dict):
            description = normalize(
                item.get("title", "")
                + " "
                + item.get("description", "")
            )

            if any(word in description for word in expected):
                candidates.append(item.get("url"))

    for item in entry.get("media_thumbnail", []) or []:
        if isinstance(item, dict):
            description = normalize(
                item.get("title", "")
                + " "
                + item.get("description", "")
            )

            if any(word in description for word in expected):
                candidates.append(item.get("url"))

    raw = entry.get("summary", "") or ""

    if raw:
        soup = BeautifulSoup(str(raw), "html.parser")

        for img in soup.find_all("img"):
            description = normalize(
                img.get("alt", "") + " " + img.get("title", "")
            )

            if any(word in description for word in expected):
                candidates.append(
                    img.get("src") or img.get("data-src")
                )

    for candidate in candidates:
        candidate = safe_image_url(
            candidate,
            entry.get("link", "")
        )

        if candidate:
            return candidate

    # اگر عکس RSS قابل اعتماد نبود، عکس موضوعی رایگان جست‌وجو می‌شود
    image_url = search_commons_image(topic)

    return image_url


# =========================================================
# ارسال تلگرام
# =========================================================

def telegram_request(method, data=None, files=None):
    if not BOT_TOKEN:
        logging.error("BOT_TOKEN is missing.")
        return None

    try:
        response = requests.post(
            f"{API}/{method}",
            data=data or {},
            files=files,
            timeout=TIMEOUT
        )

        response.raise_for_status()

        result = response.json()

        if not result.get("ok"):
            logging.error("Telegram error: %s", result)
            return None

        return result.get("result")

    except Exception as exc:
        logging.error("Telegram request failed: %s", exc)
        return None


def send_text(text, chat_id=None):
    return telegram_request(
        "sendMessage",
        {
            "chat_id": chat_id or CHAT_ID,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True
        }
    )


def send_photo_file(path, caption="", chat_id=None):
    try:
        with open(path, "rb") as photo:
            return telegram_request(
                "sendPhoto",
                {
                    "chat_id": chat_id or CHAT_ID,
                    "caption": caption[:950],
                    "parse_mode": "HTML"
                },
                files={
                    "photo": photo
                }
            )
    except Exception as exc:
        logging.error("Could not send photo: %s", exc)
        return None


def send_photo_url(url, caption="", chat_id=None):
    return telegram_request(
        "sendPhoto",
        {
            "chat_id": chat_id or CHAT_ID,
            "photo": url,
            "caption": caption[:950],
            "parse_mode": "HTML"
        }
    )


def send_long_text(text, chat_id=None):
    text = (text or "").strip()

    if not text:
        return None

    result = None

    while len(text) > 3900:
        cut = text.rfind("\n", 0, 3900)

        if cut < 1000:
            cut = 3900

        result = send_text(text[:cut], chat_id)

        if result is None:
            return None

        text = text[cut:].strip()

    if text:
        result = send_text(text, chat_id)

    return result


# =========================================================
# انتشار اخبار خودکار
# =========================================================

def format_news(title, summary):
    title = html.escape(clean_html(title))
    summary = html.escape(summary or "")

    text = f"<b>📰 {title}</b>"

    if summary:
        text += f"\n\n📌 {summary}"

    text += f"\n\n{SIGNATURE}"

    return text


def publish_rss(entry):
    title = clean_html(entry.get("title", ""))
    summary = make_summary(entry)

    if not is_economic_news(title, summary):
        return False

    text = format_news(title, summary)
    image_url = get_rss_image(entry)

    if image_url and len(text) <= 950:
        result = send_photo_url(image_url, text)

        if result:
            logging.info("Published with image: %s", title)
            return True

    result = send_long_text(text)

    if result:
        logging.info("Published text only: %s", title)
        return True

    return False


def process_rss(sent):
    published = 0
    sent_titles = load_json(
        os.path.join(BASE_DIR, "sent_titles.json"),
        []
    )

    for feed_url in RSS_FEEDS:
        try:
            logging.info("Reading feed: %s", feed_url)

            feed = feedparser.parse(feed_url)

            if getattr(feed, "bozo", False):
                logging.warning(
                    "Feed warning: %s",
                    feed.get("bozo_exception")
                )

            for entry in feed.entries[:35]:
                title = clean_html(entry.get("title", ""))
                summary = make_summary(entry)

                if not is_economic_news(title, summary):
                    continue

                key = make_key(entry)

                if key in sent:
                    continue

                if is_duplicate(title, sent_titles):
                    logging.info("Duplicate skipped: %s", title)
                    continue

                if publish_rss(entry):
                    sent.append(key)
                    sent_titles.append(title)

                    save_sent(sent)
                    save_json(
                        os.path.join(BASE_DIR, "sent_titles.json"),
                        sent_titles[-1000:]
                    )

                    published += 1
                    time.sleep(2)

        except Exception:
            logging.exception("Feed error: %s", feed_url)

    logging.info("Total published: %s", published)


# =========================================================
# انتشار خبر دستی
# =========================================================

def clean_manual_text(text):
    text = (text or "").strip()

    text = re.sub(
        r"(?m)^\s*#خبر\s*",
        "",
        text,
        count=1
    )

    return text.strip()


def publish_manual(text, photo_file_id=None):
    text = clean_manual_text(text)

    if not text:
        return False

    if not text.rstrip().endswith(SIGNATURE):
        text += "\n\n" + SIGNATURE

    # اگر خودت عکس فرستاده باشی، همان عکس استفاده می‌شود
    if photo_file_id:
        if len(text) <= 950:
            result = telegram_request(
                "sendPhoto",
                {
                    "chat_id": CHAT_ID,
                    "photo": photo_file_id,
                    "caption": text,
                    "parse_mode": "HTML"
                }
            )

            if result:
                return True

        else:
            result = telegram_request(
                "sendPhoto",
                {
                    "chat_id": CHAT_ID,
                    "photo": photo_file_id,
                    "caption": "📰 " + SIGNATURE
                }
            )

            if result:
                return send_long_text(text) is not None

    # عکس باید از موضوع خبر انتخاب شود
    image_path = get_manual_image(text)

    if image_path:
        try:
            if len(text) <= 950:
                result = send_photo_file(image_path, text)

                if result:
                    return True
            else:
                result = send_photo_file(
                    image_path,
                    "📰 " + SIGNATURE
                )

                if result:
                    return send_long_text(text) is not None

        finally:
            try:
                os.remove(image_path)
            except OSError:
                pass

    # اگر عکس مرتبط پیدا نشد، فقط متن ارسال می‌شود
    logging.info("Manual post sent without image.")
    return send_long_text(text) is not None


# =========================================================
# دریافت پیام‌های تلگرام
# =========================================================

def get_message_text(message):
    return (
        message.get("text")
        or message.get("caption")
        or ""
    ).strip()


def get_photo_id(message):
    photos = message.get("photo") or []

    if photos:
        return photos[-1].get("file_id")

    return None


def process_updates():
    offset = load_offset()

    params = {
        "offset": offset + 1,
        "timeout": 1,
        "allowed_updates": json.dumps([
            "message",
            "channel_post"
        ])
    }

    try:
        response = requests.get(
            f"{API}/getUpdates",
            params=params,
            timeout=TIMEOUT
        )

        response.raise_for_status()
        data = response.json()

        if not data.get("ok"):
            logging.error("getUpdates error: %s", data)
            return

        for update in data.get("result", []):
            update_id = int(update.get("update_id", 0))

            message = (
                update.get("message")
                or update.get("channel_post")
            )

            if message:
                chat = message.get("chat", {})
                chat_type = chat.get("type", "")

                text = get_message_text(message)
                photo_id = get_photo_id(message)

                # پیام خصوصی به ربات
                if chat_type == "private" and (text or photo_id):
                    publish_manual(text, photo_id)

                # پیام کانال فقط با #خبر
                elif (
                    "channel_post" in update
                    and text.lstrip().startswith("#خبر")
                ):
                    publish_manual(text, photo_id)

            offset = max(offset, update_id)
            save_offset(offset)

    except Exception as exc:
        logging.error("Update processing error: %s", exc)


# =========================================================
# اجرای اصلی
# =========================================================

def main():
    if not BOT_TOKEN:
        raise SystemExit(
            "خطا: BOT_TOKEN را در GitHub Secrets تنظیم کن."
        )

    logging.info("Economic News Bot started.")

    process_updates()

    sent = load_sent()
    process_rss(sent)

    logging.info("Economic News Bot finished.")


if __name__ == "__main__":
    main()
