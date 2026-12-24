
import os
import re
import json
import time
import html
import hashlib
import logging
import mimetypes

import requests
import feedparser
from bs4 import BeautifulSoup

# ==================================================
# تنظیمات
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
TIMEOUT = 25

DEFAULT_RSS_FEEDS = [
    "https://www.tasnimnews.com/fa/rss/feed/0/8/0/اقتصادی",
    "https://www.irna.ir/rss/tp/1",
    "https://www.isna.ir/rss/tp/5",
    "https://www.mehrnews.com/rss/tp/1",
]

try:
    RSS_FEEDS = json.loads(os.getenv("RSS_FEEDS", "")) or DEFAULT_RSS_FEEDS
except Exception:
    RSS_FEEDS = DEFAULT_RSS_FEEDS

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

log = logging.getLogger("news-bot")

http = requests.Session()
http.headers.update({
    "User-Agent": "Mozilla/5.0 EconomicNewsBot/2.0"
})


# ==================================================
# ذخیره اطلاعات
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
        json.dump(data, file, ensure_ascii=False, indent=2)

    os.replace(temp, path)


# ==================================================
# ارتباط با تلگرام
# ==================================================

def telegram(method, data=None, files=None):
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN در GitHub Secrets تنظیم نشده است.")

    response = http.post(
        API + "/" + method,
        data=data or {},
        files=files,
        timeout=TIMEOUT
    )

    response.raise_for_status()

    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(f"Telegram error: {result}")

    return result["result"]


def send_text(chat_id, text):
    """
    ارسال متن بدون تغییر محتوا.
    اگر متن طولانی باشد، فقط در محل شکست خطوط تقسیم می‌شود.
    """

    remaining = text

    while remaining:
        if len(remaining) <= MAX_TEXT:
            chunk = remaining
            remaining = ""
        else:
            cut = remaining.rfind("\n", 0, MAX_TEXT)

            if cut <= 0:
                cut = MAX_TEXT
            else:
                cut += 1

            chunk = remaining[:cut]
            remaining = remaining[cut:]

        telegram("sendMessage", {
            "chat_id": chat_id,
            "text": chunk,
            "disable_web_page_preview": True
        })


# ==================================================
# انتشار خبر دستی
# ==================================================

def publish_manual(text, photo=None):

    # متن دستی بدون بازنویسی و بدون parse_mode ارسال می‌شود.

    if photo:
        image, filename, mime = photo

        if len(text) <= MAX_CAPTION:

            telegram(
                "sendPhoto",
                {
                    "chat_id": CHAT_ID,
                    "caption": text
                },
                {
                    "photo": (filename, image, mime)
                }
            )

            return

        # متن بلندتر از محدودیت کپشن:
        # ابتدا عکس، سپس تمام متن اصلی

        telegram(
            "sendPhoto",
            {
                "chat_id": CHAT_ID
            },
            {
                "photo": (filename, image, mime)
            }
        )

    send_text(CHAT_ID, text)


# ==================================================
# تقسیم چند خبر دستی
# ==================================================

def split_manual_posts(raw_text):

    # هر خط مستقل امضای کانال، پایان یک خبر است.
    # خود خط امضا هم در متن خبر قبلی حفظ می‌شود.

    pattern = (
        r"(?m)(^[ \t]*"
        + re.escape(SIGNATURE)
        + r"[ \t]*(?:\r?\n|$))"
    )

    parts = re.split(pattern, raw_text)

    posts = []
    current = ""

    for part in parts:

        if not part:
            continue

        current += part

        if re.fullmatch(pattern, part):
            if current.strip():
                posts.append(current)
            current = ""

    if current.strip():
        posts.append(current)

    return posts


def extract_manual_text(message):

    text = message.get("text")

    if text is None:
        text = message.get("caption")

    if not isinstance(text, str) or not text:
        return None

    chat_type = message.get("chat", {}).get("type")

    # در کانال و گروه فقط پیام‌های دارای #خبر پردازش می‌شوند.
    # این کار مانع پردازش دوباره پست‌های خود ربات می‌شود.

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
# جست‌وجو و دانلود عکس
# ==================================================

def download_image(url):

    try:
        response = http.get(
            url,
            timeout=20,
            stream=True,
            allow_redirects=True
        )

        response.raise_for_status()

        mime = response.headers.get(
            "Content-Type", ""
        ).split(";")[0].lower()

        if not mime.startswith("image/"):
            return None

        chunks = []
        size = 0

        for chunk in response.iter_content(65536):

            if not chunk:
                continue

            size += len(chunk)

            if size > 8 * 1024 * 1024:
                return None

            chunks.append(chunk)

        image = b"".join(chunks)

        if len(image) < 1200:
            return None

        extension = mimetypes.guess_extension(mime) or ".jpg"

        if extension == ".jpe":
            extension = ".jpg"

        return image, "news" + extension, mime

    except Exception as error:

        log.warning("دانلود عکس ناموفق بود: %s", error)

        return None


def make_image_query(text):

    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"@\w+", " ", text)
    text = re.sub(r"[#*_`]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()

    # استفاده از تیتر یا ابتدای خبر برای جست‌وجوی عکس
    text = re.split(r"[\n.!؟]", text, maxsplit=1)[0].strip()

    return text[:180]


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
                "gsrlimit": 8,
                "prop": "imageinfo",
                "iiprop": "url|mime",
                "iiurlwidth": 1000
            },
            timeout=18
        )

        response.raise_for_status()

        pages = response.json().get(
            "query", {}
        ).get("pages", {})

        for page in pages.values():

            info = (page.get("imageinfo") or [{}])[0]

            url = info.get("thumburl") or info.get("url")

            if url:

                photo = download_image(url)

                if photo:
                    return photo

    except Exception as error:

        log.warning("جست‌وجوی ویکی‌مدیا ناموفق بود: %s", error)

    return None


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
            timeout=18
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
            timeout=18
        )

        result.raise_for_status()

        images = result.json().get("results", [])

        for item in images[:8]:

            url = item.get("image")

            if url:

                photo = download_image(url)

                if photo:
                    return photo

    except Exception as error:

        log.warning("جست‌وجوی DuckDuckGo ناموفق بود: %s", error)

    return None


def find_image(text):

    query = make_image_query(text)

    if not query:
        return None

    log.info("جست‌وجوی عکس برای: %s", query)

    photo = search_wikimedia(query)

    if photo:
        log.info("عکس از ویکی‌مدیا پیدا شد.")
        return photo

    photo = search_duckduckgo(query)

    if photo:
        log.info("عکس از DuckDuckGo پیدا شد.")
        return photo

    log.warning("عکس مناسبی پیدا نشد؛ خبر بدون عکس منتشر می‌شود.")

    return None


# ==================================================
# پردازش خبرهای دستی
# ==================================================

def process_manual_message(message):

    raw_text = extract_manual_text(message)

    if raw_text is None:
        return

    posts = split_manual_posts(raw_text)

    for number, post in enumerate(posts, start=1):

        log.info(
            "پردازش خبر دستی %s از %s",
            number,
            len(posts)
        )

        photo = find_image(post)

        try:

            publish_manual(post, photo)

        except Exception as error:

            log.exception(
                "انتشار عکس ناموفق بود؛ ارسال متن اصلی: %s",
                error
            )

            # متن خبر در هر صورت ارسال می‌شود.
            send_text(CHAT_ID, post)

        time.sleep(1)


# ==================================================
# پردازش خبرهای RSS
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
        (("بیت‌کوین", "بیت کوین", "bitcoin",
          "اتریوم", "ethereum", "کریپتو", "ارز دیجیتال"), "₿"),

        (("دلار", "ارز", "تتر"), "💵"),
        (("طلا", "سکه", "اونس"), "🥇"),
        (("نفت", "گاز", "بنزین", "انرژی"), "🛢️"),
        (("بورس", "سهام", "شاخص"), "📈"),
        (("تورم", "قیمت", "گرانی"), "📊"),
        (("بانک", "نرخ بهره", "وام"), "🏦"),
        (("خودرو", "ماشین"), "🚗"),
        (("مسکن", "اجاره"), "🏠")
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
        body = body[len(title):].strip(" ،:؛.-")

    headline = rss_emoji(title) + " " + title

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

        if link.get("type", "").startswith("image/"):
            return link.get("href")

    for field in ("media_content", "media_thumbnail"):

        items = entry.get(field) or []

        if items and items[0].get("url"):
            return items[0]["url"]

    summary = entry.get("summary", "") or ""

    soup = BeautifulSoup(summary, "html.parser")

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


def publish_rss(post, photo=None):

    if photo:

        image, filename, mime = photo

        if len(post) <= MAX_CAPTION:

            try:

                telegram(
                    "sendPhoto",
                    {
                        "chat_id": CHAT_ID,
                        "caption": post,
                        "parse_mode": "HTML"
                    },
                    {
                        "photo": (filename, image, mime)
                    }
                )

                return

            except Exception as error:

                log.warning(
                    "ارسال عکس RSS ناموفق بود: %s",
                    error
                )

        else:

            try:

                telegram(
                    "sendPhoto",
                    {"chat_id": CHAT_ID},
                    {"photo": (filename, image, mime)}
                )

            except Exception as error:

                log.warning(
                    "ارسال عکس RSS ناموفق بود: %s",
                    error
                )

    telegram("sendMessage", {
        "chat_id": CHAT_ID,
        "text": post,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    })


def process_rss():

    sent = read_json(SENT_FILE, [])

    sent = set(
        sent if isinstance(sent, list) else []
    )

    for feed_url in RSS_FEEDS:

        try:

            log.info("خواندن RSS: %s", feed_url)

            feed = feedparser.parse(feed_url)

            for entry in feed.entries[:20]:

                key = rss_key(entry)

                if key in sent:
                    continue

                title = entry.get("title", "")

                summary = (
                    entry.get("summary", "")
                    or entry.get("description", "")
                )

                post = format_rss(title, summary)

                if not post:
                    sent.add(key)
                    continue

                image_url = get_rss_image(entry)

                photo = (
                    download_image(image_url)
                    if image_url else None
                )

                publish_rss(post, photo)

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
# دریافت پیام‌های ربات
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

    offset = int(state.get("offset", 0))

    updates = get_updates(offset)

    for update in updates:

        update_id = int(update["update_id"])

        message = (
            update.get("message")
            or update.get("channel_post")
        )

        try:

            if message:
                process_manual_message(message)

        except Exception:

            log.exception(
                "پردازش پیام ناموفق بود؛ برای اجرای بعدی نگه داشته شد."
            )

            # در صورت خطا، offset جلو نمی‌رود تا پیام گم نشود.
            break

        offset = update_id + 1

        write_json(
            OFFSET_FILE,
            {"offset": offset}
        )


# ==================================================
# اجرای اصلی
# ==================================================

def main():

    if not BOT_TOKEN:
        raise RuntimeError(
            "BOT_TOKEN در GitHub Secrets تنظیم نشده است."
        )

    log.info("ربات شروع به کار کرد.")

    # ابتدا پیام‌های دستی
    process_updates()

    # سپس خبرهای RSS
    process_rss()

    log.info("اجرای ربات تمام شد.")


if __name__ == "__main__":
    main()
