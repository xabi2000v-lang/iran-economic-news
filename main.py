
import os
import re
import json
import time
import html
import hashlib
import logging
import mimetypes
from urllib.parse import urlparse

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

API = f"https://api.telegram.org/bot{BOT_TOKEN}"

MAX_TEXT = 4000
MAX_CAPTION = 1000
MAX_IMAGE_SIZE = 8 * 1024 * 1024
TIMEOUT = 25

DEFAULT_RSS_FEEDS = [
    "https://www.tasnimnews.com/fa/rss/feed/0/8/0/اقتصادی",
    "https://www.irna.ir/rss/tp/1",
    "https://www.isna.ir/rss/tp/5",
    "https://www.mehrnews.com/rss/tp/1",
]

try:
    RSS_FEEDS = json.loads(
        os.getenv("RSS_FEEDS", "")
    ) or DEFAULT_RSS_FEEDS
except Exception:
    RSS_FEEDS = DEFAULT_RSS_FEEDS


# ==================================================
# LOGGING
# ==================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

log = logging.getLogger("news-bot")


# ==================================================
# HTTP SESSION
# ==================================================

http = requests.Session()

http.headers.update({
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120 Safari/537.36"
    )
})


# ==================================================
# JSON STORAGE
# ==================================================

def read_json(path, default):

    try:
        with open(path, "r", encoding="utf-8") as file:
            return json.load(file)

    except (OSError, ValueError):
        return default


def write_json(path, data):

    temp = path + ".tmp"

    with open(temp, "w", encoding="utf-8") as file:
        json.dump(
            data,
            file,
            ensure_ascii=False,
            indent=2
        )

    os.replace(temp, path)


def load_sent_keys():

    raw = read_json(SENT_FILE, [])

    result = set()

    if isinstance(raw, list):

        for item in raw:

            if isinstance(item, str):
                result.add(item)

            elif isinstance(item, dict):

                value = (
                    item.get("key")
                    or item.get("hash")
                    or item.get("id")
                )

                if value:
                    result.add(str(value))

    elif isinstance(raw, dict):

        for name in ("sent", "items", "keys"):

            values = raw.get(name)

            if not isinstance(values, list):
                continue

            for item in values:

                if isinstance(item, str):
                    result.add(item)

                elif isinstance(item, dict):

                    value = (
                        item.get("key")
                        or item.get("hash")
                        or item.get("id")
                    )

                    if value:
                        result.add(str(value))

    return result


# ==================================================
# TELEGRAM
# ==================================================

def telegram(method, data=None, files=None):

    if not BOT_TOKEN:
        raise RuntimeError(
            "BOT_TOKEN در GitHub Secrets تنظیم نشده است."
        )

    response = http.post(
        API + "/" + method,
        data=data or {},
        files=files,
        timeout=TIMEOUT
    )

    response.raise_for_status()

    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(
            f"Telegram error: {result}"
        )

    return result["result"]


def send_text(chat_id, text):

    remaining = text

    while remaining:

        if len(remaining) <= MAX_TEXT:

            chunk = remaining
            remaining = ""

        else:

            cut = remaining.rfind(
                "\n",
                0,
                MAX_TEXT
            )

            if cut <= 0:
                cut = MAX_TEXT
            else:
                cut += 1

            chunk = remaining[:cut]
            remaining = remaining[cut:]

        telegram(
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": chunk,
                "disable_web_page_preview": True
            }
        )


def send_photo(chat_id, photo, caption=None, parse_mode=None):

    image, filename, mime = photo

    data = {
        "chat_id": chat_id
    }

    if caption is not None:
        data["caption"] = caption

    if parse_mode:
        data["parse_mode"] = parse_mode

    telegram(
        "sendPhoto",
        data,
        {
            "photo": (
                filename,
                image,
                mime
            )
        }
    )


# ==================================================
# MANUAL NEWS
# ==================================================

def publish_manual(text, photo=None):

    # متن خبر دستی نباید بازنویسی یا دستکاری شود.

    if photo:

        if len(text) <= MAX_CAPTION:

            try:
                send_photo(
                    CHAT_ID,
                    photo,
                    caption=text
                )

                log.info(
                    "خبر دستی همراه عکس منتشر شد."
                )

                return

            except Exception:
                log.exception(
                    "ارسال عکس و کپشن ناموفق بود."
                )

        else:

            try:
                send_photo(
                    CHAT_ID,
                    photo
                )

                log.info(
                    "عکس خبر بلند منتشر شد."
                )

            except Exception:
                log.exception(
                    "ارسال عکس خبر بلند ناموفق بود."
                )

    send_text(CHAT_ID, text)

    log.info(
        "متن خبر دستی منتشر شد."
    )


def split_manual_posts(raw_text):

    # هر خط مستقل امضای کانال پایان یک خبر است.
    # متن و فاصله‌های خبرها دستکاری نمی‌شوند.

    pattern = re.compile(
        r"(?m)^[ \t]*"
        + re.escape(SIGNATURE)
        + r"[ \t]*(?:\r?\n|$)"
    )

    posts = []
    start = 0

    for match in pattern.finditer(raw_text):

        end = match.end()

        post = raw_text[start:end]

        if post.strip():
            posts.append(post)

        start = end

    remaining = raw_text[start:]

    if remaining.strip():
        posts.append(remaining)

    if not posts and raw_text.strip():
        posts.append(raw_text)

    return posts


def extract_manual_text(message):

    text = message.get("text")

    if text is None:
        text = message.get("caption")

    if not isinstance(text, str) or not text:
        return None

    chat_type = message.get(
        "chat", {}
    ).get("type")

    # پیام کانال یا گروه فقط با #خبر پردازش شود.

    if chat_type in ("channel", "supergroup"):

        if not text.startswith("#خبر"):
            return None

        text = text[len("#خبر"):]

        if text.startswith("\r\n"):
            text = text[2:]

        elif text.startswith("\n"):
            text = text[1:]

        elif text.startswith(" "):
            text = text[1:]

    return text if text else None


# ==================================================
# IMAGE QUERY
# ==================================================

def make_image_query(text):

    text = re.sub(
        r"https?://\S+",
        " ",
        text
    )

    text = re.sub(
        r"@\w+",
        " ",
        text
    )

    text = re.sub(
        r"[#*_`]",
        " ",
        text
    )

    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip()
        and SIGNATURE not in line
    ]

    if not lines:
        return ""

    query = lines[0]

    query = re.sub(
        r"\s+",
        " ",
        query
    ).strip()

    return query[:150]


# ==================================================
# IMAGE DOWNLOAD
# ==================================================

def download_image(url):

    if not url or not url.startswith("http"):
        return None

    try:

        response = http.get(
            url,
            timeout=20,
            stream=True,
            allow_redirects=True
        )

        response.raise_for_status()

        mime = response.headers.get(
            "Content-Type",
            ""
        ).split(";")[0].lower()

        if not mime.startswith("image/"):

            log.warning(
                "نشانی دریافت‌شده فایل تصویری نبود: %s",
                url[:150]
            )

            return None

        chunks = []
        size = 0

        for chunk in response.iter_content(65536):

            if not chunk:
                continue

            size += len(chunk)

            if size > MAX_IMAGE_SIZE:

                log.warning(
                    "حجم عکس بیشتر از حد مجاز است."
                )

                return None

            chunks.append(chunk)

        image = b"".join(chunks)

        if len(image) < 1200:
            return None

        extension = mimetypes.guess_extension(mime) or ".jpg"

        if extension == ".jpe":
            extension = ".jpg"

        log.info(
            "عکس دانلود شد؛ حجم: %s بایت",
            len(image)
        )

        return (
            image,
            "news" + extension,
            mime
        )

    except Exception as error:

        log.warning(
            "دانلود عکس ناموفق بود: %s",
            error
        )

        return None


# ==================================================
# WIKIMEDIA IMAGE SEARCH
# ==================================================

def search_wikimedia(query):

    if not query:
        return None

    try:

        response = http.get(
            "https://commons.wikimedia.org/w/api.php",
            params={
                "action": "query",
                "format": "json",
                "generator": "search",
                "gsrsearch": query,
                "gsrnamespace": 6,
                "gsrlimit": 10,
                "prop": "imageinfo",
                "iiprop": "url|mime",
                "iiurlwidth": 1000
            },
            timeout=20
        )

        response.raise_for_status()

        pages = response.json().get(
            "query", {}
        ).get("pages", {})

        for page in pages.values():

            info = (
                page.get("imageinfo") or [{}]
            )[0]

            url = (
                info.get("thumburl")
                or info.get("url")
            )

            if url:

                photo = download_image(url)

                if photo:
                    return photo

    except Exception as error:

        log.warning(
            "Wikimedia search error: %s",
            error
        )

    return None


# ==================================================
# BING IMAGE SEARCH
# ==================================================

def search_bing(query):

    if not query:
        return None

    try:

        log.info(
            "جست‌وجوی عکس در Bing: %s",
            query
        )

        response = http.get(
            "https://www.bing.com/images/search",
            params={
                "q": query,
                "form": "HDRSC2"
            },
            timeout=20
        )

        response.raise_for_status()

        page = html.unescape(
            response.text
        )

        urls = re.findall(
            r'"murl"\s*:\s*"(https?://[^"]+)"',
            page
        )

        if not urls:

            urls = re.findall(
                r'murl&quot;:&quot;(https?://[^&"]+)',
                response.text
            )

        checked = set()

        for url in urls[:12]:

            url = (
                url.replace("\\/", "/")
                .replace("&amp;", "&")
            )

            if url in checked:
                continue

            checked.add(url)

            photo = download_image(url)

            if photo:

                log.info(
                    "عکس از Bing پیدا شد."
                )

                return photo

    except Exception as error:

        log.warning(
            "Bing image search error: %s",
            error
        )

    return None


# ==================================================
# DUCKDUCKGO IMAGE SEARCH
# ==================================================

def search_duckduckgo(query):

    if not query:
        return None

    try:

        response = http.get(
            "https://duckduckgo.com/",
            params={
                "q": query,
                "iax": "images",
                "ia": "images"
            },
            timeout=20
        )

        response.raise_for_status()

        match = re.search(
            r"vqd=([^&\"]+)",
            response.text
        )

        if not match:
            return None

        result = http.get(
            "https://duckduckgo.com/i.js",
            params={
                "q": query,
                "o": "json",
                "vqd": match.group(1),
                "f": ",,,,,",
                "p": "1"
            },
            timeout=20
        )

        result.raise_for_status()

        images = result.json().get(
            "results",
            []
        )

        for item in images[:10]:

            url = item.get("image")

            if url:

                photo = download_image(url)

                if photo:

                    log.info(
                        "عکس از DuckDuckGo پیدا شد."
                    )

                    return photo

    except Exception as error:

        log.warning(
            "DuckDuckGo image search error: %s",
            error
        )

    return None


# ==================================================
# FIND IMAGE
# ==================================================

def find_image(text):

    query = make_image_query(text)

    if not query:

        log.warning(
            "عبارت جست‌وجوی عکس خالی است."
        )

        return None

    log.info(
        "جست‌وجوی عکس برای: %s",
        query
    )

    # مرحله اول: Wikimedia

    photo = search_wikimedia(query)

    if photo:
        return photo

    # مرحله دوم: Bing

    photo = search_bing(query)

    if photo:
        return photo

    # مرحله سوم: DuckDuckGo

    photo = search_duckduckgo(query)

    if photo:
        return photo

    log.warning(
        "هیچ عکس قابل دانلودی پیدا نشد؛ خبر بدون عکس منتشر می‌شود."
    )

    return None


# ==================================================
# PROCESS MANUAL MESSAGE
# ==================================================

def process_manual_message(message):

    raw_text = extract_manual_text(message)

    if raw_text is None:
        return

    posts = split_manual_posts(raw_text)

    log.info(
        "تعداد خبرهای دستی: %s",
        len(posts)
    )

    for number, post in enumerate(posts, start=1):

        log.info(
            "پردازش خبر دستی %s از %s",
            number,
            len(posts)
        )

        photo = find_image(post)

        try:

            publish_manual(
                post,
                photo
            )

        except Exception:

            log.exception(
                "انتشار خبر دستی ناموفق بود."
            )

            # اگر عکس مشکل داشت، متن اصلی را ارسال کن.

            send_text(
                CHAT_ID,
                post
            )

        time.sleep(1)


# ==================================================
# RSS HELPERS
# ==================================================

def plain_text(value):

    soup = BeautifulSoup(
        value or "",
        "html.parser"
    )

    return html.unescape(
        soup.get_text(" ", strip=True)
    )


def rss_emoji(title):

    title = title.lower()

    groups = [
        (
            (
                "بیت‌کوین",
                "بیت کوین",
                "bitcoin",
                "اتریوم",
                "ethereum",
                "کریپتو",
                "ارز دیجیتال"
            ),
            "₿"
        ),
        (
            ("دلار", "ارز", "تتر"),
            "💵"
        ),
        (
            ("طلا", "سکه", "اونس"),
            "🥇"
        ),
        (
            ("نفت", "گاز", "بنزین", "انرژی"),
            "🛢️"
        ),
        (
            ("بورس", "سهام", "شاخص"),
            "📈"
        ),
        (
            ("تورم", "قیمت", "گرانی"),
            "📊"
        ),
        (
            ("بانک", "نرخ بهره", "وام"),
            "🏦"
        ),
        (
            ("خودرو", "ماشین"),
            "🚗"
        ),
        (
            ("مسکن", "اجاره"),
            "🏠"
        )
    ]

    for words, emoji in groups:

        if any(word in title for word in words):
            return emoji

    return "📰"


def format_rss(title, summary):

    title = re.sub(
        r"\s+",
        " ",
        plain_text(title)
    ).strip()

    body = re.sub(
        r"\s+",
        " ",
        plain_text(summary)
    ).strip()

    if not title:
        return ""

    if body.lower().startswith(title.lower()):

        body = body[len(title):].strip(
            " ،:؛.-"
        )

    headline = (
        rss_emoji(title)
        + " "
        + title
    )

    if body:

        return (
            f"<b>{html.escape(headline)}</b>\n\n"
            f"🔹 {html.escape(body)}\n\n"
            f"{SIGNATURE}"
        )

    return (
        f"<b>{html.escape(headline)}</b>\n\n"
        f"{SIGNATURE}"
    )


def get_rss_image(entry):

    for link in entry.get("links", []) or []:

        if link.get(
            "type",
            ""
        ).startswith("image/"):

            return link.get("href")

    for field in (
        "media_content",
        "media_thumbnail"
    ):

        items = entry.get(field) or []

        for item in items:

            if item.get("url"):
                return item["url"]

    summary = (
        entry.get("summary", "")
        or entry.get("description", "")
    )

    soup = BeautifulSoup(
        summary,
        "html.parser"
    )

    image = soup.find("img")

    if image:
        return image.get("src")

    return None


def rss_key(entry):

    identity = (
        entry.get("id")
        or entry.get("link")
        or entry.get("title", "")
    )

    return hashlib.sha256(
        str(identity).encode("utf-8")
    ).hexdigest()


# ==================================================
# PUBLISH RSS
# ==================================================

def publish_rss(post, photo=None):

    if photo:

        if len(post) <= MAX_CAPTION:

            try:

                send_photo(
                    CHAT_ID,
                    photo,
                    caption=post,
                    parse_mode="HTML"
                )

                log.info(
                    "خبر RSS همراه عکس منتشر شد."
                )

                return

            except Exception:

                log.exception(
                    "ارسال عکس RSS ناموفق بود."
                )

        else:

            try:

                send_photo(
                    CHAT_ID,
                    photo
                )

            except Exception:

                log.exception(
                    "ارسال عکس RSS ناموفق بود."
                )

    telegram(
        "sendMessage",
        {
            "chat_id": CHAT_ID,
            "text": post,
            "parse_mode": "HTML",
            "disable_web_page_preview": True
        }
    )


# ==================================================
# PROCESS RSS
# ==================================================

def process_rss():

    sent = load_sent_keys()

    for feed_url in RSS_FEEDS:

        try:

            log.info(
                "خواندن RSS: %s",
                feed_url
            )

            feed = feedparser.parse(
                feed_url
            )

            for entry in feed.entries[:20]:

                key = rss_key(entry)

                if key in sent:
                    continue

                title = entry.get(
                    "title",
                    ""
                )

                summary = (
                    entry.get("summary", "")
                    or entry.get("description", "")
                )

                post = format_rss(
                    title,
                    summary
                )

                if not post:

                    sent.add(key)

                    write_json(
                        SENT_FILE,
                        list(sent)[-10000:]
                    )

                    continue

                image_url = get_rss_image(
                    entry
                )

                photo = (
                    download_image(image_url)
                    if image_url
                    else None
                )

                publish_rss(
                    post,
                    photo
                )

                sent.add(key)

                write_json(
                    SENT_FILE,
                    list(sent)[-10000:]
                )

                time.sleep(1)

        except Exception:

            log.exception(
                "خطا در خواندن RSS: %s",
                feed_url
            )


# ==================================================
# TELEGRAM UPDATES
# ==================================================

def get_updates(offset):

    return telegram(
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


def process_updates():

    state = read_json(
        OFFSET_FILE,
        {"offset": 0}
    )

    if not isinstance(state, dict):
        state = {"offset": 0}

    offset = int(
        state.get("offset", 0)
    )

    updates = get_updates(offset)

    for update in updates:

        update_id = int(
            update["update_id"]
        )

        message = (
            update.get("message")
            or update.get("channel_post")
        )

        try:

            if message:
                process_manual_message(message)

        except Exception:

            log.exception(
                "پردازش پیام ناموفق بود؛ offset جلو نمی‌رود."
            )

            break

        offset = update_id + 1

        write_json(
            OFFSET_FILE,
            {"offset": offset}
        )


# ==================================================
# MAIN
# ==================================================

def main():

    if not BOT_TOKEN:

        raise RuntimeError(
            "BOT_TOKEN در GitHub Secrets تنظیم نشده است."
        )

    log.info(
        "ربات شروع به کار کرد."
    )

    # ابتدا پیام‌های دستی

    process_updates()

    # سپس خبرهای RSS

    process_rss()

    log.info(
        "اجرای ربات تمام شد."
    )


if __name__ == "__main__":
    main()
