
import os
import re
import json
import time
import random
import hashlib
import logging
from difflib import SequenceMatcher
from urllib.parse import urljoin

import requests
import feedparser
from bs4 import BeautifulSoup

# ---------------- CONFIG ----------------

BOT_TOKEN = os.getenv("BOT_TOKEN")
CHAT_ID = os.getenv("CHAT_ID", "-1005807864266")

SENT_FILE = "sent_news.json"
MAX_NEWS_PER_SOURCE = 15
DELAY_BETWEEN_POSTS = 3
SIMILARITY_THRESHOLD = 0.78

SOURCES = {
    "تجارت نیوز": "https://tejaratnews.com/feed",
    "ایرنا": "https://www.irna.ir/rss/tp/20",
    "ایسنا": "https://www.isna.ir/rss/tp/34",
    "پول نیوز": "https://poollnews.ir/feed/",
}

KEYWORDS = [
    "اقتصاد", "بازار", "دلار", "طلا", "سکه", "بورس",
    "بانک", "تورم", "قیمت", "ارز", "نفت", "مسکن",
    "خودرو", "تجارت", "صادرات", "واردات", "سهام",
    "حقوق", "دستمزد", "یارانه", "انرژی", "بیت کوین",
    "کریپتو", "سرمایه", "تولید", "صنعت", "مالیات",
    "اقتصادی", "صنایع", "جهانی", "نرخ بهره", "بازار کار"
]

SOURCE_NAMES = [
    "تجارت نیوز", "تجارت‌نیوز", "ایرنا", "ایسنا",
    "پول نیوز", "پول‌نیوز", "خبرگزاری ایسنا",
    "خبرگزاری ایرنا", "خبرگزاری"
]

TITLE_EMOJIS = [
    "📉", "🏦", "🌍", "💹", "🪙", "⚡",
    "🚨", "📊", "💵", "🏭", "🛢️", "📈"
]

BODY_EMOJIS = [
    "🥇", "💰", "📈", "🔹", "🛢️", "🏭",
    "💵", "📌", "🌐", "📦", "💎", "🔸",
    "💶", "🏗️", "📍", "🔻", "🔺", "💱"
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; EconomicNewsBot/2.0)"
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

# ---------------- TEXT CLEANING ----------------

def clean(text):
    soup = BeautifulSoup(text or "", "html.parser")
    text = soup.get_text(" ", strip=True)
    return re.sub(r"\s+", " ", text).strip()


def remove_sources(text):
    text = clean(text)

    for name in SOURCE_NAMES:
        text = re.sub(
            rf"(?<!\S){re.escape(name)}(?!\S)",
            "",
            text,
            flags=re.IGNORECASE
        )

    text = re.sub(
        r"(به گزارش|به نقل از|گزارش اختصاصی|اختصاصی)\s*[:：،\-]*",
        "",
        text
    )

    text = re.sub(r"\s+", " ", text)
    return text.strip(" ،:؛-")


def normalize(text):
    text = remove_sources(text).lower()

    replacements = {
        "ي": "ی",
        "ك": "ک",
        "ۀ": "ه",
        "‌": " ",
        "ة": "ه",
    }

    for old, new in replacements.items():
        text = text.replace(old, new)

    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text)

    return text.strip()


def is_economic(title, summary):
    text = normalize(title + " " + summary)
    return any(word in text for word in KEYWORDS)


# ---------------- DUPLICATE DETECTION ----------------

def load_history():
    if not os.path.exists(SENT_FILE):
        return []

    try:
        with open(SENT_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception as error:
        logging.error("History read error: %s", error)
        return []


def save_history(history):
    temp_file = SENT_FILE + ".tmp"

    with open(temp_file, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)

    os.replace(temp_file, SENT_FILE)


def make_id(link):
    return hashlib.sha256(
        link.encode("utf-8")
    ).hexdigest()


def is_duplicate(title, summary, link, history):
    news_id = make_id(link)

    for old in history:
        if old.get("id") == news_id:
            return True

        old_link = old.get("link", "")
        if old_link and old_link == link:
            return True

        old_title = normalize(old.get("title", ""))
        new_title = normalize(title)

        if not old_title or not new_title:
            continue

        title_score = SequenceMatcher(
            None, old_title, new_title
        ).ratio()

        if title_score >= SIMILARITY_THRESHOLD:
            return True

        old_summary = normalize(old.get("summary", ""))
        new_summary = normalize(summary)

        if len(old_summary) > 40 and len(new_summary) > 40:
            summary_score = SequenceMatcher(
                None, old_summary[:500], new_summary[:500]
            ).ratio()

            if title_score >= 0.55 and summary_score >= 0.65:
                return True

    return False


# ---------------- IMAGE EXTRACTION ----------------

def valid_image(url, base_url=""):
    if not url:
        return None

    url = urljoin(base_url, url.strip())

    if not url.startswith(("http://", "https://")):
        return None

    if url.startswith("data:"):
        return None

    return url


def get_image(item):
    for field in ("media_content", "media_thumbnail"):
        for media in item.get(field, []) or []:
            image = valid_image(media.get("url"))
            if image:
                return image

    for enclosure in item.get("enclosures", []) or []:
        if "image" in enclosure.get("type", "").lower():
            image = valid_image(
                enclosure.get("href") or enclosure.get("url")
            )
            if image:
                return image

    content = item.get("content", []) or []

    for block in content:
        soup = BeautifulSoup(block.get("value", ""), "html.parser")
        img = soup.find("img")

        if img:
            image = valid_image(
                img.get("src") or img.get("data-src")
            )
            if image:
                return image

    summary = BeautifulSoup(
        item.get("summary", ""), "html.parser"
    )

    img = summary.find("img")

    if img:
        image = valid_image(
            img.get("src") or img.get("data-src")
        )
        if image:
            return image

    link = item.get("link", "")

    if not link:
        return None

    try:
        response = requests.get(
            link,
            headers=HEADERS,
            timeout=15
        )
        response.raise_for_status()

        page = BeautifulSoup(response.text, "html.parser")

        for prop in (
            "og:image",
            "twitter:image",
            "twitter:image:src"
        ):
            meta = page.find("meta", property=prop) or page.find(
                "meta", attrs={"name": prop}
            )

            if meta and meta.get("content"):
                return valid_image(meta["content"], link)

    except Exception as error:
        logging.warning("Image extraction failed: %s", error)

    return None


# ---------------- NEWS FORMATTING ----------------

def choose_emoji(options, forbidden=None):
    forbidden = forbidden or set()

    available = [
        emoji for emoji in options
        if emoji not in forbidden
    ]

    return random.choice(available or options)


def prepare_news(title, summary):
    title = remove_sources(title)
    summary = remove_sources(summary)

    if not summary:
        summary = (
            "جزئیات بیشتری برای این خبر در متن منتشرشده ارائه نشده است."
        )

    title_emoji = choose_emoji(TITLE_EMOJIS)
    used = {title_emoji}

    sentences = re.split(r"(?<=[.!؟])\s+", summary)
    sentences = [s.strip() for s in sentences if s.strip()]

    paragraphs = []

    for sentence in sentences[:4]:
        emoji = choose_emoji(BODY_EMOJIS, used)
        used.add(emoji)

        paragraphs.append(
            f"{emoji} {sentence}"
        )

    if not paragraphs:
        paragraphs = [f"📰 {summary}"]

    body = (
        f"{title_emoji} <b>{title}</b>\n\n"
        + "\n\n".join(paragraphs)
        + "\n\n@eco_mohammad1"
    )

    return body


# ---------------- TELEGRAM ----------------

def telegram_request(method, data=None, files=None):
    if not BOT_TOKEN:
        logging.error("BOT_TOKEN is missing")
        return None

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"

    try:
        response = requests.post(
            url,
            data=data,
            files=files,
            timeout=45
        )

        result = response.json()

        if not response.ok or not result.get("ok"):
            logging.error("Telegram error: %s", result)
            return None

        return result

    except Exception as error:
        logging.error("Telegram request failed: %s", error)
        return None


def send_text(message):
    # Telegram text limit: 4096 characters.
    chunks = []

    while len(message) > 4000:
        cut = message.rfind("\n\n", 0, 4000)

        if cut < 1000:
            cut = 4000

        chunks.append(message[:cut])
        message = message[cut:].strip()

    if message:
        chunks.append(message)

    for chunk in chunks:
        result = telegram_request(
            "sendMessage",
            {
                "chat_id": CHAT_ID,
                "text": chunk,
                "parse_mode": "HTML",
                "disable_web_page_preview": True
            }
        )

        if not result:
            return False

    return True


def send_news(message, image_url=None):
    if image_url:
        # Photo caption limit is 1024 characters.
        if len(message) <= 1000:
            result = telegram_request(
                "sendPhoto",
                {
                    "chat_id": CHAT_ID,
                    "photo": image_url,
                    "caption": message,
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
                    "photo": image_url
                }
            )

            if result:
                return send_text(message)

    return send_text(message)


# ---------------- RSS READER ----------------

def get_entries(address):
    response = requests.get(
        address,
        headers=HEADERS,
        timeout=25
    )
    response.raise_for_status()

    feed = feedparser.parse(response.content)

    if feed.bozo and not feed.entries:
        logging.warning("RSS parsing issue: %s", feed.bozo_exception)

    return list(feed.entries[:MAX_NEWS_PER_SOURCE])


def process_entry(item, history):
    raw_title = clean(item.get("title", ""))

    raw_summary = clean(
        item.get("summary", "")
        or item.get("description", "")
    )

    title = remove_sources(raw_title)
    summary = remove_sources(raw_summary)

    link = item.get("link", "").strip()

    if not title or not link:
        return False

    if not is_economic(title, summary):
        return False

    if is_duplicate(title, summary, link, history):
        logging.info("Duplicate skipped: %s", title)
        return False

    image_url = get_image(item)
    message = prepare_news(title, summary)

    if not send_news(message, image_url):
        logging.error("Sending failed: %s", title)
        return False

    history.append({
        "id": make_id(link),
        "title": title,
        "summary": summary[:1000],
        "link": link,
        "sent_at": int(time.time())
    })

    save_history(history)

    logging.info("Published: %s", title)

    time.sleep(DELAY_BETWEEN_POSTS)

    return True


# ---------------- MAIN ----------------

def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is not configured")

    history = load_history()
    new_count = 0

    # Collect entries first, then publish oldest first.
    collected = []

    for source, address in SOURCES.items():
        try:
            entries = get_entries(address)

            logging.info(
                "Source checked: %s | Entries: %s",
                source,
                len(entries)
            )

            for item in entries:
                collected.append(item)

        except Exception as error:
            logging.error("Source failed: %s | %s", source, error)

    for item in collected:
        try:
            if process_entry(item, history):
                new_count += 1

        except Exception as error:
            logging.exception("Entry processing failed: %s", error)

    logging.info("New news published: %s", new_count)


if __name__ == "__main__":
    main()
