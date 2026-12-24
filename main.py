
import os
import re
import json
import time
import random
import hashlib
import logging
from html import escape
from difflib import SequenceMatcher
from urllib.parse import urljoin, quote

import requests
import feedparser
from bs4 import BeautifulSoup

# ---------------- CONFIG ----------------

BOT_TOKEN = os.getenv("BOT_TOKEN")
CHAT_ID = os.getenv("CHAT_ID", "-1005807864266")

SIGNATURE = "@eco_mohammad1"
CHANNEL_PREFIX = "#خبر"

SENT_FILE = "sent_news.json"
OFFSET_FILE = "telegram_offset.json"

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
    "User-Agent": "Mozilla/5.0 (compatible; EconomicNewsBot/4.0)"
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)


# ---------------- TEXT ----------------

def clean(text):
    soup = BeautifulSoup(text or "", "html.parser")
    return re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()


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

    return re.sub(r"\s+", " ", text).strip(" ،:؛-")


def normalize(text):
    text = remove_sources(text).lower()

    for old, new in {
        "ي": "ی", "ك": "ک", "ۀ": "ه",
        "‌": " ", "ة": "ه"
    }.items():
        text = text.replace(old, new)

    return re.sub(
        r"\s+", " ",
        re.sub(r"[^\w\s]", " ", text)
    ).strip()


def is_economic(title, summary):
    text = normalize(title + " " + summary)
    return any(word in text for word in KEYWORDS)


# ---------------- NEWS SEPARATOR ----------------

def split_news(text):
    """
    هر خبر با امضای کانال تمام می‌شود.
    خود امضا داخل متن خبر باقی می‌ماند.
    متن خبرها دست‌کاری نمی‌شود.
    """

    text = text.replace("\r\n", "\n").replace("\r", "\n")

    if not text.strip():
        return []

    pattern = re.compile(re.escape(SIGNATURE), re.IGNORECASE)

    matches = list(pattern.finditer(text))

    if not matches:
        return [text.strip()] if text.strip() else []

    news_list = []
    start = 0

    for match in matches:
        # متن خبر تا انتهای امضا
        part = text[start:match.end()]

        if part.strip():
            news_list.append(part.strip())

        start = match.end()

    # اگر بعد از آخرین امضا متن دیگری وجود داشته باشد
    remainder = text[start:]

    if remainder.strip():
        news_list.append(remainder.strip())

    return news_list


def get_manual_title(news):
    """
    فقط برای جست‌وجوی عکس استفاده می‌شود.
    متن اصلی خبر تغییر نمی‌کند.
    """

    for line in news.splitlines():
        if line.strip():
            return line.strip()

    return ""


def extract_title_summary(text):
    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip()
    ]

    if not lines:
        return "", ""

    title = lines[0]
    summary = "\n".join(lines[1:])

    return remove_sources(title), remove_sources(summary)


# ---------------- HISTORY ----------------

def load_history():
    if not os.path.exists(SENT_FILE):
        return []

    try:
        with open(SENT_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception as error:
        logging.error("History error: %s", error)
        return []


def save_history(history):
    with open(SENT_FILE + ".tmp", "w", encoding="utf-8") as f:
        json.dump(
            history[-3000:],
            f,
            ensure_ascii=False,
            indent=2
        )

    os.replace(SENT_FILE + ".tmp", SENT_FILE)


def make_id(link):
    return hashlib.sha256(
        link.encode("utf-8")
    ).hexdigest()


def is_duplicate(title, summary, link, history):
    new_title = normalize(title)
    new_summary = normalize(summary)

    for old in history:
        if old.get("id") == make_id(link):
            return True

        if old.get("link") == link:
            return True

        old_title = normalize(old.get("title", ""))

        if not old_title or not new_title:
            continue

        title_score = SequenceMatcher(
            None, old_title, new_title
        ).ratio()

        if title_score >= SIMILARITY_THRESHOLD:
            return True

        old_summary = normalize(old.get("summary", ""))

        if len(old_summary) > 40 and len(new_summary) > 40:
            summary_score = SequenceMatcher(
                None,
                old_summary[:500],
                new_summary[:500]
            ).ratio()

            if title_score >= 0.55 and summary_score >= 0.65:
                return True

    return False


# ---------------- IMAGE: RSS ----------------

def valid_image(url, base_url=""):
    if not url:
        return None

    url = urljoin(base_url, url.strip())

    if not url.startswith(("http://", "https://")):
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

    for block in item.get("content", []) or []:
        soup = BeautifulSoup(
            block.get("value", ""),
            "html.parser"
        )

        img = soup.find("img")

        if img:
            image = valid_image(
                img.get("src") or img.get("data-src")
            )

            if image:
                return image

    soup = BeautifulSoup(
        item.get("summary", ""),
        "html.parser"
    )

    img = soup.find("img")

    if img:
        image = valid_image(
            img.get("src") or img.get("data-src")
        )

        if image:
            return image

    link = item.get("link", "")

    if link:
        try:
            response = requests.get(
                link,
                headers=HEADERS,
                timeout=15
            )

            response.raise_for_status()

            page = BeautifulSoup(
                response.text,
                "html.parser"
            )

            for prop in ("og:image", "twitter:image"):
                meta = (
                    page.find("meta", property=prop)
                    or page.find("meta", attrs={"name": prop})
                )

                if meta and meta.get("content"):
                    return valid_image(meta["content"], link)

        except Exception as error:
            logging.warning("Image lookup failed: %s", error)

    return None


# ---------------- IMAGE: MANUAL NEWS ----------------

def search_manual_image(title):
    """
    جست‌وجوی رایگان عکس مرتبط با تیتر خبر.
    از DuckDuckGo استفاده می‌کند.
    اگر عکس مناسبی پیدا نشود، None برمی‌گرداند.
    """

    if not title:
        return None

    try:
        logging.info("Searching image for: %s", title)

        search_url = "https://duckduckgo.com/"

        response = requests.get(
            search_url,
            params={
                "q": title,
                "iax": "images",
                "ia": "images"
            },
            headers=HEADERS,
            timeout=20
        )

        response.raise_for_status()

        vqd_match = re.search(
            r'vqd=["\']([^"\']+)',
            response.text
        )

        if not vqd_match:
            vqd_match = re.search(
                r'"vqd"\s*:\s*"([^"]+)"',
                response.text
            )

        if not vqd_match:
            logging.warning("Image search token not found")
            return None

        image_response = requests.get(
            "https://duckduckgo.com/i.js",
            params={
                "l": "us-en",
                "o": "json",
                "q": title,
                "vqd": vqd_match.group(1),
                "f": ",,,,,",
                "p": "1"
            },
            headers={
                **HEADERS,
                "Referer": "https://duckduckgo.com/"
            },
            timeout=25
        )

        image_response.raise_for_status()

        results = image_response.json().get("results", [])

        for item in results[:12]:
            image_url = (
                item.get("image")
                or item.get("thumbnail")
            )

            if not image_url:
                continue

            if not image_url.startswith(("http://", "https://")):
                continue

            try:
                check = requests.get(
                    image_url,
                    headers=HEADERS,
                    timeout=15,
                    stream=True
                )

                content_type = check.headers.get(
                    "Content-Type", ""
                ).lower()

                content_length = int(
                    check.headers.get("Content-Length", "0") or 0
                )

                if not content_type.startswith("image/"):
                    check.close()
                    continue

                if content_length > 8 * 1024 * 1024:
                    check.close()
                    continue

                check.close()

                logging.info("Manual image found")
                return image_url

            except Exception:
                continue

        logging.warning("No suitable manual image found")
        return None

    except Exception as error:
        logging.warning("Manual image search failed: %s", error)
        return None


# ---------------- FORMATTING: AUTOMATIC RSS ONLY ----------------

def choose_emoji(options, forbidden=None):
    forbidden = forbidden or set()

    available = [
        emoji for emoji in options
        if emoji not in forbidden
    ]

    return random.choice(available or options)


def prepare_news(title, summary):
    """
    این تابع فقط برای اخبار خودکار RSS است.
    برای متن‌های دستی هرگز استفاده نمی‌شود.
    """

    title = remove_sources(title)
    summary = remove_sources(summary)

    title_emoji = choose_emoji(TITLE_EMOJIS)
    used = {title_emoji}

    paragraphs = []

    lines = [
        line.strip()
        for line in summary.splitlines()
        if line.strip()
    ]

    if not lines and summary.strip():
        lines = [
            sentence.strip()
            for sentence in re.split(
                r"(?<=[.!؟])\s+",
                summary
            )
            if sentence.strip()
        ]

    for line in lines:
        emoji = choose_emoji(BODY_EMOJIS, used)
        used.add(emoji)

        paragraphs.append(
            f"{emoji} {escape(line)}"
        )

    if not paragraphs:
        paragraphs.append(
            "📰 جزئیات بیشتری برای این خبر ارائه نشده است."
        )

    message = (
        f"{title_emoji} <b>{escape(title)}</b>\n\n"
        + "\n\n".join(paragraphs)
        + f"\n\n{SIGNATURE}"
    )

    return message


# ---------------- TELEGRAM API ----------------

def telegram_request(method, data=None, files=None):
    if not BOT_TOKEN:
        logging.error("BOT_TOKEN is missing")
        return None

    url = (
        f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    )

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


def send_text(message, target_chat):
    """
    ارسال متن HTML برای اخبار خودکار.
    """

    chunks = []

    while len(message) > 3900:
        cut = message.rfind("\n", 0, 3900)

        if cut < 1000:
            cut = 3900

        chunks.append(message[:cut])
        message = message[cut:].lstrip()

    if message:
        chunks.append(message)

    for chunk in chunks:
        result = telegram_request(
            "sendMessage",
            {
                "chat_id": target_chat,
                "text": chunk,
                "parse_mode": "HTML",
                "disable_web_page_preview": True
            }
        )

        if not result:
            return False

    return True


def send_plain_text(message, target_chat):
    """
    ارسال متن دستی بدون HTML و بدون تغییر متن.
    """

    while message:
        if len(message) <= 4000:
            chunk = message
            message = ""
        else:
            cut = message.rfind("\n", 0, 4000)

            if cut < 1000:
                cut = 4000
                chunk = message[:cut]
                message = message[cut:]
            else:
                chunk = message[:cut]
                message = message[cut + 1:]

        result = telegram_request(
            "sendMessage",
            {
                "chat_id": target_chat,
                "text": chunk,
                "disable_web_page_preview": True
            }
        )

        if not result:
            return False

    return True


def send_news(
    message,
    target_chat,
    image_url=None,
    photo_file_id=None
):
    """
    مخصوص اخبار خودکار RSS.
    """

    photo = photo_file_id or image_url

    if photo:
        if len(message) <= 1000:
            result = telegram_request(
                "sendPhoto",
                {
                    "chat_id": target_chat,
                    "photo": photo,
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
                    "chat_id": target_chat,
                    "photo": photo
                }
            )

            if result:
                return send_text(message, target_chat)

    return send_text(message, target_chat)


def send_manual_news(message, target_chat, image_url=None):
    """
    مخصوص خبرهای دستی.
    متن کاملاً دست‌نخورده ارسال می‌شود.
    """

    if image_url:
        # محدودیت کپشن عکس تلگرام
        if len(message) <= 1000:
            result = telegram_request(
                "sendPhoto",
                {
                    "chat_id": target_chat,
                    "photo": image_url,
                    "caption": message
                }
            )

            if result:
                return True

            logging.warning(
                "Sending photo with caption failed; trying separate messages"
            )

        # متن بلند: ابتدا عکس، سپس متن کامل
        else:
            result = telegram_request(
                "sendPhoto",
                {
                    "chat_id": target_chat,
                    "photo": image_url
                }
            )

            if result:
                return send_plain_text(message, target_chat)

    # اگر عکس پیدا نشد یا ارسال عکس ناموفق بود
    return send_plain_text(message, target_chat)


# ---------------- INCOMING TELEGRAM MESSAGES ----------------

def load_offset():
    if not os.path.exists(OFFSET_FILE):
        return 0

    try:
        with open(OFFSET_FILE, "r", encoding="utf-8") as f:
            return int(json.load(f).get("offset", 0))
    except Exception:
        return 0


def save_offset(offset):
    with open(OFFSET_FILE + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"offset": offset}, f)

    os.replace(OFFSET_FILE + ".tmp", OFFSET_FILE)


def prepare_polling():
    info = telegram_request("getWebhookInfo")

    if info:
        webhook_url = info.get("result", {}).get("url", "")

        if webhook_url:
            telegram_request(
                "deleteWebhook",
                {"drop_pending_updates": False}
            )


def get_telegram_updates(offset):
    result = telegram_request(
        "getUpdates",
        {
            "offset": offset,
            "timeout": 0,
            "allowed_updates": json.dumps(
                ["message", "channel_post"]
            )
        }
    )

    return result.get("result", []) if result else []


def handle_manual_message(update):
    message = (
        update.get("message")
        or update.get("channel_post")
    )

    if not message:
        return True

    chat = message.get("chat", {})
    chat_type = chat.get("type")

    text = (
        message.get("text")
        or message.get("caption")
        or ""
    )

    # پیام خصوصی به ربات:
    # مقصد انتشار همیشه کانال است.
    if chat_type == "private":
        target_chat = CHAT_ID
        reply_chat = chat.get("id")

    # پیام داخل کانال:
    # فقط با #خبر پردازش می‌شود.
    elif chat_type == "channel":
        if str(chat.get("id")) != str(CHAT_ID):
            return True

        if not text.strip().startswith(CHANNEL_PREFIX):
            return True

        text = re.sub(
            r"^\s*#خبر\s*",
            "",
            text,
            count=1
        )

        target_chat = CHAT_ID
        reply_chat = None

    else:
        return True

    if not text.strip():
        return True

    if text.strip().startswith("/"):
        if reply_chat:
            telegram_request(
                "sendMessage",
                {
                    "chat_id": reply_chat,
                    "text": (
                        "سلام! خبرها را بفرست. "
                        "برای جدا کردن خبرها، هر خبر را "
                        f"با {SIGNATURE} تمام کن."
                    )
                }
            )

        return True

    # جداسازی خبرها؛ متن هر خبر حفظ می‌شود.
    news_list = split_news(text)

    if not news_list:
        return True

    logging.info(
        "Manual news detected: %s",
        len(news_list)
    )

    for index, news in enumerate(news_list, start=1):
        title = get_manual_title(news)

        if not title:
            continue

        logging.info(
            "Manual news %s: %s",
            index,
            title
        )

        # فقط تیتر برای جست‌وجوی عکس استفاده می‌شود.
        # خود متن خبر تغییر نمی‌کند.
        image_url = search_manual_image(title)

        success = send_manual_news(
            news,
            target_chat,
            image_url=image_url
        )

        if not success:
            logging.error(
                "Manual news sending failed: %s",
                title
            )
            return False

        logging.info(
            "Manual news published: %s | Image: %s",
            title,
            bool(image_url)
        )

        time.sleep(DELAY_BETWEEN_POSTS)

    return True


def process_telegram_messages():
    prepare_polling()

    offset = load_offset()
    updates = get_telegram_updates(offset)

    logging.info(
        "Telegram updates received: %s",
        len(updates)
    )

    for update in updates:
        update_id = update.get("update_id", 0)

        try:
            success = handle_manual_message(update)

            if success:
                offset = update_id + 1
                save_offset(offset)
            else:
                logging.error(
                    "Update will be retried: %s",
                    update_id
                )
                break

        except Exception:
            logging.exception("Manual update failed")
            break


# ---------------- RSS ----------------

def get_entries(address):
    response = requests.get(
        address,
        headers=HEADERS,
        timeout=25
    )

    response.raise_for_status()

    feed = feedparser.parse(response.content)

    if feed.bozo and not feed.entries:
        logging.warning(
            "RSS parsing issue: %s",
            feed.bozo_exception
        )

    return list(feed.entries[:MAX_NEWS_PER_SOURCE])


def process_entry(item, history):
    title = remove_sources(item.get("title", ""))

    summary = remove_sources(
        item.get("summary", "")
        or item.get("description", "")
    )

    link = item.get("link", "").strip()

    if not title or not link:
        return False

    if not is_economic(title, summary):
        return False

    if is_duplicate(title, summary, link, history):
        logging.info("Duplicate skipped: %s", title)
        return False

    image_url = get_image(item)

    # قالب و ایموجی فقط برای اخبار خودکار
    message = prepare_news(title, summary)

    if not send_news(
        message,
        CHAT_ID,
        image_url=image_url
    ):
        logging.error("RSS sending failed: %s", title)
        return False

    history.append({
        "id": make_id(link),
        "title": title,
        "summary": summary[:1000],
        "link": link,
        "sent_at": int(time.time())
    })

    save_history(history)

    logging.info("RSS published: %s", title)

    time.sleep(DELAY_BETWEEN_POSTS)

    return True


def process_rss():
    history = load_history()
    collected = []

    for source, address in SOURCES.items():
        try:
            entries = get_entries(address)

            logging.info(
                "RSS checked: %s | Entries: %s",
                source,
                len(entries)
            )

            collected.extend(entries)

        except Exception as error:
            logging.error(
                "RSS source failed: %s | %s",
                source,
                error
            )

    new_count = 0

    for item in collected:
        try:
            if process_entry(item, history):
                new_count += 1
        except Exception:
            logging.exception(
                "RSS entry processing failed"
            )

    logging.info(
        "New RSS news published: %s",
        new_count
    )


# ---------------- MAIN ----------------

def main():
    if not BOT_TOKEN:
        raise RuntimeError(
            "BOT_TOKEN is not configured"
        )

    process_telegram_messages()
    process_rss()

    logging.info("Bot run completed")


if __name__ == "__main__":
    main()
