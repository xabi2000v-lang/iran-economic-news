
import os
import re
import json
import time
import random
import hashlib
import logging
import html
from pathlib import Path
from urllib.parse import urljoin

import requests
import feedparser
from bs4 import BeautifulSoup

# ================= CONFIG =================

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
CHAT_ID = os.getenv("CHAT_ID", "-1005807864266").strip()
SIGNATURE = "@eco_mohammad1"

SOURCES = {
    "تجارت نیوز": "https://tejaratnews.com/feed",
    "ایرنا": "https://www.irna.ir/rss/tp/20",
    "ایسنا": "https://www.isna.ir/rss/tp/34",
    "پول نیوز": "https://poollnews.ir/feed/",
    "تسنیم اقتصادی": "https://www.tasnimnews.ir/fa/rss/feeds/7/0/0/0",
    "مهر اقتصادی": "https://www.mehrnews.com/rss/tp/25",
    "BBC Business": "https://feeds.bbci.co.uk/news/business/rss.xml",
    "CNBC Economy": "https://www.cnbc.com/id/20910258/device/rss/rss.html",
    "Bloomberg Markets": "https://feeds.bloomberg.com/markets/news.rss",
}

SENT_FILE = Path("sent_news.json")
OFFSET_FILE = Path("telegram_offset.json")

MAX_FEED_ITEMS = 30
MAX_RSS_SEND_PER_RUN = 8
MAX_HISTORY = 5000
REQUEST_TIMEOUT = 20

USER_AGENT = "Mozilla/5.0 (compatible; EcoMohammadNewsBot/2.0)"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

log = logging.getLogger("eco-news-bot")

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": USER_AGENT})


# ================= SOURCE REMOVAL =================

SOURCE_NAMES = [
    "تجارت نیوز", "تجارت‌نیوز", "ایرنا", "ایسنا",
    "پول نیوز", "پول‌نیوز", "تسنیم", "مهر",
    "خبرگزاری مهر", "خبرگزاری فارس", "فارس", "ایلنا",
    "خبرآنلاین", "اقتصادنیوز", "دنیای اقتصاد",
    "تابناک", "انتخاب", "باشگاه خبرنگاران",
    "صدا و سیما", "ایبنا", "اکوایران",
    "Reuters", "Bloomberg", "CNBC", "BBC",
    "AP News", "AFP"
]


# ================= ECONOMIC FILTER =================

ECONOMIC_KEYWORDS = [
    "اقتصاد", "اقتصادی", "بازار", "دلار", "ارز",
    "یورو", "طلا", "سکه", "بورس", "سهام",
    "فرابورس", "بانک", "بانکی", "تورم", "قیمت",
    "نفت", "مسکن", "اجاره", "خودرو", "تجارت",
    "صادرات", "واردات", "گمرک", "حقوق",
    "دستمزد", "یارانه", "کالابرگ", "انرژی",
    "برق", "گاز", "بنزین", "سوخت", "سرمایه",
    "سرمایه‌گذاری", "تولید", "صنعت", "مالیات",
    "نرخ بهره", "نقدینگی", "پایه پولی",
    "اعتبار", "وام", "تسهیلات", "بدهی",
    "درآمد", "بودجه", "کسری", "بازار کار",
    "اشتغال", "کارگر", "کارفرما",
    "حداقل دستمزد", "رمزارز", "کریپتو",
    "بیت کوین", "بیت‌کوین", "اتریوم",
    "فدرال رزرو", "بانک مرکزی",
    "شاخص قیمت", "تولید ناخالص", "GDP",
    "نرخ ارز", "اقتصاد جهانی",
    "economy", "economic", "markets",
    "market", "inflation", "interest rate",
    "central bank", "finance", "financial",
    "banking", "stocks", "shares",
    "oil prices", "crude oil", "trade",
    "exports", "imports", "tariff",
    "gdp", "employment", "jobs", "wages",
    "bonds", "treasury", "bitcoin",
    "cryptocurrency", "crypto", "forex",
    "currency", "recession", "growth",
    "budget", "debt", "investment",
    "investor", "earnings", "commodity"
]

NON_ECONOMIC_KEYWORDS = [
    "مسابقه فوتبال", "لیگ برتر", "نتیجه بازی",
    "ترکیب تیم", "والیبال", "بسکتبال",
    "فوتسال", "قهرمانی فوتبال", "بازیگر",
    "سریال", "فیلم سینمایی", "کنسرت",
    "موسیقی", "جشنواره فیلم", "تئاتر",
    "حوادث رانندگی", "تصادف مرگبار",
    "قتل", "سرقت", "زلزله",
    "آب و هوا", "پیش بینی هوا", "فال روزانه"
]


# ================= EMOJIS =================

TITLE_EMOJIS = [
    "📊", "💹", "🏦", "🌍", "🪙",
    "⚡", "📈", "💵", "🏭", "🛢️",
    "🚨", "📉"
]

BODY_EMOJIS = [
    "💰", "📌", "🌐", "📦", "💶",
    "🏗️", "📍", "🔻", "🔺", "💱",
    "🥇", "🏭"
]


# ================= COMMON HELPERS =================

def normalize(text):
    text = str(text or "")
    text = text.replace("ي", "ی").replace("ك", "ک")
    text = text.replace("‌", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip().lower()


def stable_hash(value):
    return hashlib.sha256(
        normalize(value).encode("utf-8")
    ).hexdigest()


def load_json(path, default):
    try:
        if path.exists():
            with path.open("r", encoding="utf-8") as f:
                return json.load(f)
    except Exception as exc:
        log.warning("Could not read %s: %s", path, exc)

    return default


def save_json_atomic(path, data):
    temp = path.with_suffix(path.suffix + ".tmp")

    with temp.open("w", encoding="utf-8") as f:
        json.dump(
            data,
            f,
            ensure_ascii=False,
            indent=2
        )

    temp.replace(path)


# ================= TEXT CLEANING =================

def clean_text(value):
    soup = BeautifulSoup(
        str(value or ""),
        "html.parser"
    )

    text = soup.get_text(" ", strip=True)

    text = re.sub(
        r"https?://\S+|www\.\S+",
        "",
        text,
        flags=re.I
    )

    text = re.sub(r"@\w+", "", text)

    patterns = [
        r"منبع\s*[:：].*$",
        r"منابع\s*[:：].*$",
        r"به\s*گزارش\s+[^،؛.!؟]+",
        r"به\s*نقل\s*از\s+[^،؛.!؟]+",
        r"این\s*خبرگزاری\s+[^،؛.!؟]+",
    ]

    for pattern in patterns:
        text = re.sub(pattern, "", text, flags=re.I)

    for name in SOURCE_NAMES:
        text = re.sub(
            re.escape(name),
            "",
            text,
            flags=re.I
        )

    text = re.sub(r"\s+([،؛.!؟:])", r"\1", text)
    text = re.sub(r"([،؛])\s*[،؛]+", r"\1", text)
    text = re.sub(r"\s{2,}", " ", text)

    return text.strip(" -|،؛: ")


def is_economic(title, summary):
    text = normalize(title + " " + summary)

    has_economic = any(
        normalize(word) in text
        for word in ECONOMIC_KEYWORDS
    )

    if not has_economic:
        return False

    strong_keywords = [
        "اقتصاد", "دلار", "ارز", "طلا", "سکه",
        "بورس", "تورم", "نفت", "بانک مرکزی",
        "بودجه", "نقدینگی", "صادرات", "واردات",
        "قیمت", "تولید", "اشتغال", "دستمزد",
        "رمزارز", "بیت کوین", "نرخ بهره",
        "economy", "inflation", "interest rate",
        "central bank", "finance", "markets",
        "stocks", "oil prices", "gdp",
        "employment", "trade", "treasury",
        "bitcoin", "cryptocurrency",
        "recession", "earnings"
    ]

    has_strong = any(
        normalize(word) in text
        for word in strong_keywords
    )

    has_irrelevant = any(
        normalize(word) in text
        for word in NON_ECONOMIC_KEYWORDS
    )

    if has_irrelevant and not has_strong:
        return False

    return True


def choose_emoji(items, used=None):
    used = used or set()

    choices = [
        item for item in items
        if item not in used
    ]

    return random.choice(choices or items)


# ================= TELEGRAM API =================

def telegram_call(method, data=None, files=None):
    if not BOT_TOKEN:
        log.error("BOT_TOKEN secret is missing")
        return None

    url = (
        f"https://api.telegram.org/"
        f"bot{BOT_TOKEN}/{method}"
    )

    try:
        response = SESSION.post(
            url,
            data=data,
            files=files,
            timeout=REQUEST_TIMEOUT
        )

        result = response.json()

        if not response.ok or not result.get("ok"):
            log.error(
                "Telegram %s failed: %s",
                method,
                result
            )
            return None

        return result.get("result")

    except Exception as exc:
        log.error(
            "Telegram %s error: %s",
            method,
            exc
        )
        return None


def send_text(text, chat_id=None, parse_mode=None):
    payload = {
        "chat_id": chat_id or CHAT_ID,
        "text": text,
        "disable_web_page_preview": "true"
    }

    if parse_mode:
        payload["parse_mode"] = parse_mode

    result = telegram_call(
        "sendMessage",
        payload
    )

    return result is not None


def send_post(text, image_url=None, chat_id=None, parse_mode=None):
    target = chat_id or CHAT_ID

    if image_url:
        try:
            if len(text) <= 1000:
                payload = {
                    "chat_id": target,
                    "photo": image_url,
                    "caption": text
                }

                if parse_mode:
                    payload["parse_mode"] = parse_mode

                result = telegram_call(
                    "sendPhoto",
                    payload
                )

                if result is not None:
                    return True

            else:
                result = telegram_call(
                    "sendPhoto",
                    {
                        "chat_id": target,
                        "photo": image_url
                    }
                )

                if result is not None:
                    return send_text(
                        text,
                        target,
                        parse_mode
                    )

        except Exception as exc:
            log.warning("Photo send failed: %s", exc)

    return send_text(
        text,
        target,
        parse_mode
    )


# ================= IMAGE SELECTION =================

BAD_IMAGE_TERMS = [
    "logo", "banner", "placeholder",
    "default", "avatar", "icon", "sprite",
    "poster", "map", "flag", "background",
    "template", "watermark", "نشان",
    "لوگو", "بنر", "پوستر", "نقشه",
    "پرچم", "پس زمینه", "پس‌زمینه",
    "آواتار", "آیکون", "نماد", "تبلیغ"
]


def image_url_allowed(url):
    if not url:
        return False

    if not url.startswith(("http://", "https://")):
        return False

    lowered = url.lower()

    return not any(
        term in lowered
        for term in BAD_IMAGE_TERMS
    )


def get_article_image(item):
    for field in (
        "media_content",
        "media_thumbnail"
    ):
        for media in item.get(field, []) or []:
            url = media.get("url")

            if image_url_allowed(url):
                return url

    for enclosure in item.get("enclosures", []) or []:
        url = (
            enclosure.get("href")
            or enclosure.get("url")
        )

        mime = enclosure.get("type", "")

        if (
            "image" in mime.lower()
            and image_url_allowed(url)
        ):
            return url

    summary = BeautifulSoup(
        item.get("summary", "") or "",
        "html.parser"
    )

    img = summary.find("img")

    if img:
        url = (
            img.get("src")
            or img.get("data-src")
        )

        if image_url_allowed(url):
            return url

    link = item.get("link")

    if link:
        try:
            response = SESSION.get(
                link,
                timeout=REQUEST_TIMEOUT
            )

            if response.ok:
                page = BeautifulSoup(
                    response.text,
                    "html.parser"
                )

                for selector in [
                    ("meta", {"property": "og:image"}),
                    ("meta", {"name": "twitter:image"})
                ]:
                    tag = page.find(
                        selector[0],
                        selector[1]
                    )

                    if tag and tag.get("content"):
                        image = urljoin(
                            link,
                            tag["content"]
                        )

                        if image_url_allowed(image):
                            return image

        except Exception as exc:
            log.info(
                "Article image lookup failed: %s",
                exc
            )

    return None


# ================= MANUAL IMAGE SEARCH =================

def title_tokens(text):
    words = re.findall(
        r"[\wآ-ی]+",
        normalize(text)
    )

    stop = {
        "برای", "از", "با", "در", "به",
        "و", "این", "آن", "یک",
        "the", "and", "of"
    }

    return {
        word for word in words
        if len(word) > 2 and word not in stop
    }


def search_relevant_image(news_text):
    headline = re.split(
        r"[\n.!؟]",
        news_text,
        maxsplit=1
    )[0].strip()

    tokens = title_tokens(headline)

    if len(tokens) < 2:
        return None

    query = " ".join(list(tokens)[:6])

    try:
        response = SESSION.get(
            "https://commons.wikimedia.org/w/api.php",
            params={
                "action": "query",
                "generator": "search",
                "gsrsearch": query,
                "gsrnamespace": 6,
                "gsrlimit": 10,
                "prop": "imageinfo",
                "iiprop": "url|extmetadata",
                "iiurlwidth": 1000,
                "format": "json"
            },
            timeout=REQUEST_TIMEOUT
        )

        data = response.json()

        pages = (
            data.get("query", {})
            .get("pages", {}) or {}
        ).values()

        best_url = None
        best_score = 0

        for page in pages:
            title = page.get("title", "")

            info = (
                page.get("imageinfo") or [{}]
            )[0]

            meta = info.get("extmetadata", {})

            description = " ".join([
                title,
                meta.get(
                    "ObjectName", {}
                ).get("value", ""),
                meta.get(
                    "ImageDescription", {}
                ).get("value", "")
            ])

            description = BeautifulSoup(
                description,
                "html.parser"
            ).get_text(" ", strip=True)

            if any(
                term in normalize(description)
                for term in BAD_IMAGE_TERMS
            ):
                continue

            candidate_tokens = title_tokens(description)

            overlap = len(
                tokens & candidate_tokens
            )

            score = overlap / max(1, len(tokens))

            url = (
                info.get("thumburl")
                or info.get("url")
            )

            if (
                score >= 0.30
                and overlap >= 2
                and image_url_allowed(url)
                and score > best_score
            ):
                best_url = url
                best_score = score

        return best_url

    except Exception as exc:
        log.info(
            "Free image search failed: %s",
            exc
        )

        return None


# ================= NEWS FORMATTING =================

def format_rss_news(title, summary):
    title = clean_text(title)
    summary = clean_text(summary)

    if not summary:
        summary = (
            "جزئیات بیشتری در متن خبر منتشر نشده است."
        )

    summary = summary[:2800]

    title_emoji = choose_emoji(TITLE_EMOJIS)

    body_emoji = choose_emoji(
        BODY_EMOJIS,
        {title_emoji}
    )

    return (
        f"{title_emoji} "
        f"<b>{html.escape(title)}</b>\n\n"
        f"{body_emoji} {html.escape(summary)}\n\n"
        f"{SIGNATURE}"
    )


def format_manual_news(text):
    text = text.strip()

    text = re.sub(
        r"^\s*#خبر\s*",
        "",
        text,
        count=1
    )

    if SIGNATURE not in text:
        text = (
            text.rstrip()
            + "\n\n"
            + SIGNATURE
        )

    return text


# ================= HISTORY =================

def load_history():
    data = load_json(
        SENT_FILE,
        {}
    )

    if isinstance(data, list):
        ids = [
            str(x) for x in data if x
        ]
        titles = []

    elif isinstance(data, dict):
        ids = (
            data.get("ids")
            or data.get("sent_ids")
            or data.get("sent")
            or data.get("news_ids")
            or []
        )

        titles = (
            data.get("titles")
            or data.get("sent_titles")
            or []
        )

        if isinstance(ids, dict):
            ids = list(ids.keys())

        if not isinstance(ids, list):
            ids = [str(ids)] if ids else []

        if not isinstance(titles, list):
            titles = [str(titles)] if titles else []

        ids = [
            str(x) for x in ids if x
        ]

        titles = [
            str(x) for x in titles if x
        ]

    else:
        ids = []
        titles = []

    # انتقال سوابق فایل قدیمی
    legacy_file = Path("sent_news.txt")

    if legacy_file.exists():
        try:
            with legacy_file.open(
                "r",
                encoding="utf-8"
            ) as f:
                ids.extend(
                    line.strip()
                    for line in f
                    if line.strip()
                )

        except Exception as exc:
            log.warning(
                "Could not import legacy history: %s",
                exc
            )

    return {
        "ids": list(dict.fromkeys(ids))[-MAX_HISTORY:],
        "titles": list(dict.fromkeys(titles))[-MAX_HISTORY:]
    }


def save_history(history):
    history["ids"] = history.get(
        "ids", []
    )[-MAX_HISTORY:]

    history["titles"] = history.get(
        "titles", []
    )[-MAX_HISTORY:]

    save_json_atomic(
        SENT_FILE,
        history
    )


def remember_news(history, news_id, title_hash):
    if news_id not in history["ids"]:
        history["ids"].append(news_id)

    if title_hash not in history["titles"]:
        history["titles"].append(title_hash)

    save_history(history)


# ================= RSS PROCESSING =================

def process_rss(history):
    sent_this_run = 0

    for source_name, feed_url in SOURCES.items():

        try:
            feed = feedparser.parse(feed_url)

            if getattr(feed, "bozo", False):
                log.warning(
                    "RSS warning for %s: %s",
                    source_name,
                    getattr(
                        feed,
                        "bozo_exception",
                        "unknown"
                    )
                )

            entries = list(
                feed.entries[:MAX_FEED_ITEMS]
            )

            log.info(
                "%s: %s entries received",
                source_name,
                len(entries)
            )

            for item in reversed(entries):

                title = clean_text(
                    item.get("title", "")
                )

                link = item.get(
                    "link", ""
                ).strip()

                summary = clean_text(
                    item.get("summary", "")
                    or item.get("description", "")
                )

                if not title or not link:
                    continue

                news_id = stable_hash(link)
                title_hash = stable_hash(title)

                if (
                    news_id in history["ids"]
                    or title_hash in history["titles"]
                ):
                    continue

                # خبر غیر اقتصادی دوباره بررسی نشود
                if not is_economic(title, summary):
                    remember_news(
                        history,
                        news_id,
                        title_hash
                    )
                    continue

                if sent_this_run >= MAX_RSS_SEND_PER_RUN:
                    log.info(
                        "Per-run RSS limit reached"
                    )
                    return sent_this_run

                image_url = get_article_image(item)

                message = format_rss_news(
                    title,
                    summary
                )

                success = send_post(
                    message,
                    image_url,
                    parse_mode="HTML"
                )

                if success:

                    remember_news(
                        history,
                        news_id,
                        title_hash
                    )

                    sent_this_run += 1

                    log.info(
                        "RSS published: %s | %s",
                        source_name,
                        title
                    )

                    time.sleep(2)

                else:
                    log.error(
                        "Could not publish RSS item: %s",
                        title
                    )

        except Exception as exc:
            log.exception(
                "RSS source failed (%s): %s",
                source_name,
                exc
            )

    return sent_this_run


# ================= MANUAL TELEGRAM POSTS =================

def load_offset():
    data = load_json(
        OFFSET_FILE,
        {"offset": 0}
    )

    try:
        return int(
            data.get("offset", 0)
        )

    except Exception:
        return 0


def save_offset(offset):
    save_json_atomic(
        OFFSET_FILE,
        {"offset": int(offset)}
    )


def split_manual_posts(text):
    text = (text or "").strip()

    text = re.sub(
        r"^\s*#خبر\s*",
        "",
        text,
        count=1
    )

    if not text:
        return []

    chunks = [
        part.strip()
        for part in text.split(SIGNATURE)
        if part.strip()
    ]

    return [
        format_manual_news(chunk)
        for chunk in chunks
    ]


def process_manual_updates():
    offset = load_offset()

    updates = telegram_call(
        "getUpdates",
        {
            "offset": offset,
            "timeout": 5,
            "allowed_updates": json.dumps([
                "message",
                "channel_post"
            ])
        }
    )

    if updates is None:
        return

    for update in updates:

        update_id = int(
            update.get("update_id", 0)
        )

        message = (
            update.get("channel_post")
            or update.get("message")
        )

        if not message:
            save_offset(update_id + 1)
            continue

        chat = message.get("chat", {})

        chat_type = chat.get("type", "")

        text = (
            message.get("text")
            or message.get("caption")
            or ""
        )

        if (
            chat_type not in (
                "group",
                "supergroup",
                "channel"
            )
            or not text.lstrip().startswith("#خبر")
        ):
            save_offset(update_id + 1)
            continue

        posts = split_manual_posts(text)

        log.info(
            "Manual update received: %s posts",
            len(posts)
        )

        for post in posts:

            image_url = search_relevant_image(post)

            success = send_post(
                post,
                image_url
            )

            if not success:
                log.error(
                    "Manual post failed"
                )

            time.sleep(2)

        save_offset(update_id + 1)


# ================= MAIN =================

def main():

    if not BOT_TOKEN:
        raise RuntimeError(
            "BOT_TOKEN is not configured in GitHub Secrets"
        )

    history = load_history()

    log.info(
        "Starting bot. Saved IDs: %s | saved titles: %s",
        len(history["ids"]),
        len(history["titles"])
    )

    # ابتدا پیام‌های دستی
    process_manual_updates()

    # سپس اخبار RSS
    count = process_rss(history)

    log.info(
        "New RSS posts sent this run: %s",
        count
    )


if __name__ == "__main__":
    main()
