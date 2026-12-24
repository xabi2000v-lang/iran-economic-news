
import os
import re
import json
import time
import html
import hashlib
import logging
import tempfile
from urllib.parse import urlparse

import requests
import feedparser
from bs4 import BeautifulSoup

# ================== CONFIG ==================

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
CHAT_ID = os.getenv("CHAT_ID", "-1005807864266").strip()
SIGNATURE = "@eco_mohammad1"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SENT_FILE = os.path.join(BASE_DIR, "sent_news.json")
OFFSET_FILE = os.path.join(BASE_DIR, "telegram_offset.json")

API = f"https://api.telegram.org/bot{BOT_TOKEN}/"
SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "EconomicNewsBot/2.0"
})

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

# ================== RSS SOURCES ==================

RSS_FEEDS = [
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
    "https://www.cnbc.com/id/10001147/device/rss/rss.html",
    "https://feeds.marketwatch.com/marketwatch/topstories/",
    "https://www.ft.com/rss/home",
    "https://news.google.com/rss/search?q=economy+OR+inflation+OR+oil+OR+markets&hl=en-US&gl=US&ceid=US:en",
    "https://news.google.com/rss/search?q=Iran+economy+OR+Iran+oil+OR+Iran+currency&hl=en-US&gl=US&ceid=US:en",
]

# ================== ECONOMIC FILTER ==================

ECONOMIC_WORDS = [
    "اقتصاد", "اقتصادی", "بازار", "بورس", "سهام", "شاخص",
    "دلار", "ارز", "یورو", "طلا", "سکه", "نفت", "بنزین",
    "گاز", "انرژی", "تورم", "گرانی", "قیمت", "افزایش قیمت",
    "کاهش قیمت", "مسکن", "اجاره", "خودرو", "صنعت", "تولید",
    "صادرات", "واردات", "تجارت", "گمرک", "بانک", "وام",
    "تسهیلات", "نرخ بهره", "مالیات", "بودجه", "حقوق",
    "دستمزد", "یارانه", "کالابرگ", "نقدینگی", "پول",
    "سرمایه گذاری", "سرمایه‌گذاری", "ارزش", "فروش",
    "خرید", "عرضه", "تقاضا", "بازار جهانی", "تحریم",
    "صنایع", "کشاورزی", "فولاد", "پتروشیمی", "پالایشگاه",
    "بیت کوین", "بیت‌کوین", "رمزارز", "کریپتو",
    "bitcoin", "crypto", "economy", "economic", "business",
    "market", "markets", "stock", "stocks", "oil", "gas",
    "inflation", "trade", "bank", "banking", "finance",
    "financial", "dollar", "gold", "energy", "export",
    "import", "tariff", "interest rate", "central bank",
    "GDP", "employment", "jobs", "housing", "industry",
    "manufacturing", "investment", "recession"
]

NON_ECONOMIC_WORDS = [
    "فوتبالی", "فوتبال", "والیبال", "بسکتبال", "ورزشی",
    "بازیگر", "خواننده", "سینما", "تلویزیون", "موسیقی",
    "کنسرت", "تئاتر", "جشنواره فیلم", "هنرمند",
    "سرگرمی", "مدلینگ", "بازیگر زن", "بازیگر مرد",
    "football", "soccer", "basketball", "celebrity",
    "actor", "actress", "singer", "entertainment",
    "movie", "cinema", "music", "sports"
]

def clean_text(value):
    if not value:
        return ""
    soup = BeautifulSoup(str(value), "html.parser")
    text = soup.get_text(" ", strip=True)
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()

def is_economic(title, summary=""):
    text = (title + " " + summary).lower()

    if any(word.lower() in text for word in NON_ECONOMIC_WORDS):
        # واژه‌های اقتصادی قوی اجازه عبور خبرهای اقتصادی را می‌دهند
        strong = [
            "اقتصاد", "دلار", "نفت", "تورم", "بورس", "طلا",
            "قیمت", "بانک", "تجارت", "economic", "inflation",
            "oil", "market", "finance", "bitcoin"
        ]
        if not any(w in text for w in strong):
            return False

    return any(word.lower() in text for word in ECONOMIC_WORDS)

# ================== IMAGE TOPICS ==================

IMAGE_TOPICS = {
    "oil": {
        "keywords": ["نفت", "بنزین", "پالایشگاه", "پتروشیمی", "opec", "crude oil", "petroleum"],
        "expected": ["oil", "petroleum", "crude", "barrel", "refinery", "opec", "oilfield"]
    },
    "gas": {
        "keywords": ["گاز", "گاز طبیعی", "صادرات گاز", "ال ان جی", "lng"],
        "expected": ["natural gas", "lng", "gas pipeline", "gas field"]
    },
    "gold": {
        "keywords": ["طلا", "سکه", "طلای جهانی"],
        "expected": ["gold bar", "gold bullion", "gold coin", "gold market"]
    },
    "dollar": {
        "keywords": ["دلار", "ارز", "یورو", "نرخ ارز", "بازار ارز"],
        "expected": ["us dollar", "currency exchange", "foreign exchange", "banknotes"]
    },
    "bitcoin": {
        "keywords": ["بیت کوین", "بیت‌کوین", "رمزارز", "کریپتو", "bitcoin", "crypto"],
        "expected": ["bitcoin", "cryptocurrency", "crypto coin"]
    },
    "stock": {
        "keywords": ["بورس", "سهام", "شاخص بورس", "بازار سرمایه"],
        "expected": ["stock exchange", "stock market", "trading floor", "stock chart"]
    },
    "bank": {
        "keywords": ["بانک", "بانکی", "وام", "تسهیلات"],
        "expected": ["bank building", "central bank", "banking", "bank vault"]
    },
    "housing": {
        "keywords": ["مسکن", "خانه", "آپارتمان", "اجاره", "ملک"],
        "expected": ["housing", "apartment building", "real estate", "residential building"]
    },
    "car": {
        "keywords": ["خودرو", "ماشین", "خودروساز", "خودروسازی"],
        "expected": ["automobile", "car factory", "car production", "vehicle"]
    },
    "electricity": {
        "keywords": ["برق", "نیروگاه", "خاموشی", "انرژی خورشیدی"],
        "expected": ["power plant", "electricity", "solar panel", "wind turbine"]
    },
    "agriculture": {
        "keywords": ["کشاورزی", "گندم", "برنج", "محصولات کشاورزی"],
        "expected": ["agriculture", "wheat field", "rice farming", "farm machinery"]
    },
    "industry": {
        "keywords": ["صنعت", "کارخانه", "تولید", "فولاد", "معدن"],
        "expected": ["factory", "industrial production", "steel plant", "manufacturing"]
    },
    "trade": {
        "keywords": ["صادرات", "واردات", "تجارت", "گمرک", "حمل و نقل دریایی"],
        "expected": ["cargo ship", "container port", "shipping containers", "trade port"]
    }
}

BAD_IMAGE_WORDS = [
    "portrait", "selfie", "woman", "girl", "boy", "celebrity",
    "actor", "actress", "wedding", "fashion", "model",
    "forest", "mountain landscape", "flower", "wildlife",
    "tourism", "vacation", "family", "person"
]

def detect_topic(text):
    text = text.lower()

    for topic, data in IMAGE_TOPICS.items():
        if any(word.lower() in text for word in data["keywords"]):
            return topic

    return None

# ================== IMAGE SEARCH ==================

def find_commons_image(topic):
    if not topic or topic not in IMAGE_TOPICS:
        return None

    expected = IMAGE_TOPICS[topic]["expected"]

    for term in expected[:5]:
        try:
            response = SESSION.get(
                "https://commons.wikimedia.org/w/api.php",
                params={
                    "action": "query",
                    "generator": "search",
                    "gsrsearch": f"filetype:bitmap {term}",
                    "gsrnamespace": 6,
                    "gsrlimit": 8,
                    "prop": "imageinfo",
                    "iiprop": "url|extmetadata",
                    "iiurlwidth": 1000,
                    "format": "json"
                },
                timeout=15
            )
            response.raise_for_status()
            pages = response.json().get("query", {}).get("pages", {})

            for page in pages.values():
                title = page.get("title", "").lower()
                info = page.get("imageinfo", [{}])[0]
                meta = info.get("extmetadata", {})
                description = meta.get("ImageDescription", {}).get("value", "")
                description = clean_text(description).lower()

                combined = title + " " + description

                if any(bad in combined for bad in BAD_IMAGE_WORDS):
                    continue

                if not any(word.lower() in combined for word in expected):
                    continue

                image_url = info.get("thumburl") or info.get("url")
                if not image_url:
                    continue

                # دانلود واقعی تصویر؛ ارسال URL خام به تلگرام انجام نمی‌شود
                img = SESSION.get(image_url, timeout=20)
                img.raise_for_status()

                content_type = img.headers.get("Content-Type", "")
                if not content_type.startswith("image/"):
                    continue

                if len(img.content) < 5000 or len(img.content) > 9_000_000:
                    continue

                return img.content

        except Exception as exc:
            logging.warning("Image search error: %s", exc)

    return None

# ================== TELEGRAM ==================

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
        raise RuntimeError(result.get("description", "Telegram API error"))

    return result.get("result")

def send_text(text):
    text = (text or "").strip()

    if not text:
        logging.error("Empty message blocked. Nothing sent.")
        return False

    full_text = text + "\n\n" + SIGNATURE

    # محدودیت تلگرام برای پیام متنی
    if len(full_text) > 4000:
        full_text = full_text[:3950].rsplit(" ", 1)[0] + "...\n\n" + SIGNATURE

    try:
        telegram("sendMessage", {
            "chat_id": CHAT_ID,
            "text": full_text,
            "disable_web_page_preview": True
        })
        logging.info("Text message sent.")
        return True
    except Exception as exc:
        logging.exception("Text send failed: %s", exc)
        return False

def send_photo(image_bytes, caption):
    if not image_bytes:
        return send_text(caption)

    caption = (caption or "").strip()
    if not caption:
        logging.error("Empty photo caption blocked.")
        return False

    full_caption = caption + "\n\n" + SIGNATURE

    if len(full_caption) > 1000:
        full_caption = full_caption[:950].rsplit(" ", 1)[0] + "...\n\n" + SIGNATURE

    try:
        telegram(
            "sendPhoto",
            data={
                "chat_id": CHAT_ID,
                "caption": full_caption
            },
            files={
                "photo": ("economic-news.jpg", image_bytes, "image/jpeg")
            }
        )
        logging.info("Photo message sent.")
        return True

    except Exception as exc:
        logging.warning("Photo send failed; sending text only: %s", exc)
        return send_text(caption)

def publish_news(text, allow_image=True):
    text = clean_text(text)

    if not text:
        logging.error("Empty news rejected.")
        return False

    image_bytes = None

    if allow_image:
        topic = detect_topic(text)
        if topic:
            image_bytes = find_commons_image(topic)

    if image_bytes:
        return send_photo(image_bytes, text)

    return send_text(text)

# ================== PERSISTENT STATE ==================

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
    return set(data if isinstance(data, list) else [])

def save_sent(sent):
    save_json(SENT_FILE, list(sent)[-5000:])

def load_offset():
    data = load_json(OFFSET_FILE, {"offset": 0})
    try:
        return int(data.get("offset", 0))
    except Exception:
        return 0

def save_offset(offset):
    save_json(OFFSET_FILE, {"offset": int(offset)})

# ================== MANUAL MESSAGES ==================

def process_manual_messages():
    offset = load_offset()

    try:
        updates = telegram("getUpdates", {
            "offset": offset,
            "timeout": 2,
            "allowed_updates": json.dumps(["message"])
        }, timeout=10)

    except Exception as exc:
        logging.error("getUpdates failed: %s", exc)
        return

    if not updates:
        return

    for update in updates:
        update_id = update.get("update_id", 0)
        message = update.get("message", {})
        chat = message.get("chat", {})
        chat_type = chat.get("type")

        try:
            # فقط پیام خصوصی برای جلوگیری از حلقه انتشار
            if chat_type == "private":
                text = message.get("text") or message.get("caption") or ""
                text = text.strip()

                if text.startswith("#خبر"):
                    news_text = text[4:].strip()

                    if not news_text:
                        telegram("sendMessage", {
                            "chat_id": chat["id"],
                            "text": "بعد از #خبر متن خبر را هم بنویس."
                        })
                    else:
                        success = publish_news(news_text, allow_image=True)

                        if success:
                            telegram("sendMessage", {
                                "chat_id": chat["id"],
                                "text": "خبر برای کانال ارسال شد."
                            })
                        else:
                            telegram("sendMessage", {
                                "chat_id": chat["id"],
                                "text": "ارسال خبر ناموفق بود. گزارش خطا در Actions ثبت شده است."
                            })

                elif message.get("photo"):
                    telegram("sendMessage", {
                        "chat_id": chat["id"],
                        "text": "برای ارسال خبر همراه عکس، متن را با #خبر شروع کن و عکس را به‌صورت پیوست همان پیام بفرست."
                    })

        except Exception as exc:
            logging.exception("Manual message processing failed: %s", exc)

        finally:
            offset = max(offset, update_id + 1)
            save_offset(offset)

# ================== RSS PROCESSING ==================

def get_entry_image(entry):
    # فقط تصویر دارای نشانه موضوعی معتبر پذیرفته می‌شود
    topic = detect_topic(
        clean_text(entry.get("title", "")) + " " +
        clean_text(entry.get("summary", ""))
    )

    if not topic:
        return None

    expected = IMAGE_TOPICS[topic]["expected"]

    candidates = []

    for link in entry.get("links", []):
        if link.get("type", "").startswith("image/"):
            candidates.append(link.get("href", ""))

    for key in ["media_content", "media_thumbnail"]:
        for item in entry.get(key, []) or []:
            candidates.append(item.get("url", ""))

    for candidate in candidates:
        if not candidate:
            continue

        try:
            parsed = urlparse(candidate)
            if parsed.scheme not in ("http", "https"):
                continue

            # تصویر RSS فقط وقتی پذیرفته می‌شود که URL خودش موضوع را نشان دهد
            url_text = candidate.lower()
            if not any(word.lower().replace(" ", "") in url_text.replace("%20", "") for word in expected):
                continue

            response = SESSION.get(candidate, timeout=15)
            response.raise_for_status()

            if not response.headers.get("Content-Type", "").startswith("image/"):
                continue

            if 5000 <= len(response.content) <= 9_000_000:
                return response.content

        except Exception:
            continue

    return None

def make_news_text(entry):
    title = clean_text(entry.get("title", ""))
    summary = clean_text(entry.get("summary", ""))

    if not title:
        return ""

    if summary and summary.lower() != title.lower():
        body = summary
    else:
        body = ""

    text = title
    if body:
        text += "\n\n" + body

    return text.strip()

def process_rss():
    sent = load_sent()
    new_sent = set(sent)

    for feed_url in RSS_FEEDS:
        try:
            feed = feedparser.parse(feed_url)

            if getattr(feed, "bozo", False):
                logging.warning("RSS parse warning: %s", feed_url)

            for entry in feed.entries[:20]:
                title = clean_text(entry.get("title", ""))
                summary = clean_text(entry.get("summary", ""))

                if not title:
                    continue

                if not is_economic(title, summary):
                    continue

                link = entry.get("link", "")
                identity = link or (title + summary[:150])
                key = hashlib.sha256(identity.encode("utf-8")).hexdigest()

                if key in sent:
                    continue

                news_text = make_news_text(entry)

                if not news_text:
                    logging.warning("Empty RSS item rejected.")
                    continue

                # ابتدا ارسال متن/عکس؛ سپس ثبت در فهرست منتشرشده‌ها
                image_bytes = get_entry_image(entry)

                if not image_bytes:
                    topic = detect_topic(title + " " + summary)
                    if topic:
                        image_bytes = find_commons_image(topic)

                if image_bytes:
                    success = send_photo(image_bytes, news_text)
                else:
                    success = send_text(news_text)

                if success:
                    new_sent.add(key)
                    save_sent(new_sent)
                    time.sleep(2)

        except Exception as exc:
            logging.exception("RSS feed failed: %s", feed_url)

    save_sent(new_sent)

# ================== MAIN ==================

def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is missing. Add it in GitHub Secrets.")

    logging.info("Economic News Bot started.")

    try:
        # getUpdates با webhook هم‌زمان کار نمی‌کند
        telegram("deleteWebhook", {
            "drop_pending_updates": "false"
        })
    except Exception as exc:
        logging.warning("Webhook check: %s", exc)

    # پیام‌های دستی
    process_manual_messages()

    # اخبار خودکار
    process_rss()

    logging.info("Economic News Bot finished.")

if __name__ == "__main__":
    main()
