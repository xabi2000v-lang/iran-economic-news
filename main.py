
import os
import re
import time
import random
import hashlib
import requests
import feedparser

from bs4 import BeautifulSoup
from urllib.parse import urljoin
from html import escape

# ================= CONFIG =================

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
CHAT_ID = "-1005807864266"

SIGNATURE = "@eco_mohammad1"

SOURCES = {
    "تجارت نیوز": "https://tejaratnews.com/feed",
    "ایرنا": "https://www.irna.ir/rss/tp/20",
    "ایسنا": "https://www.isna.ir/rss/tp/34",
    "پول نیوز": "https://poollnews.ir/feed/",
}

# نام رسانه‌ها برای حذف از متن خبر
SOURCE_NAMES = [
    "تجارت نیوز",
    "تجارت‌نیوز",
    "ایرنا",
    "ایسنا",
    "پول نیوز",
    "پول‌نیوز",
    "تسنیم",
    "مهر",
    "خبرگزاری مهر",
    "خبرگزاری فارس",
    "فارس",
    "ایلنا",
    "خبرآنلاین",
    "اقتصادنیوز",
    "دنیای اقتصاد",
    "تابناک",
    "انتخاب",
    "باشگاه خبرنگاران",
    "صدا و سیما",
    "ایبنا",
    "اکوایران",
    "Reuters",
    "Bloomberg",
    "CNBC",
    "BBC",
    "AP News",
    "AFP",
]

KEYWORDS = [
    "اقتصاد", "بازار", "دلار", "طلا", "سکه", "بورس",
    "بانک", "تورم", "قیمت", "ارز", "نفت", "مسکن",
    "خودرو", "تجارت", "صادرات", "واردات", "سهام",
    "حقوق", "دستمزد", "یارانه", "انرژی", "بیت کوین",
    "کریپتو", "سرمایه", "تولید", "صنعت", "مالیات",
    "اقتصادی", "صنایع", "جهانی", "نرخ بهره", "بازار کار"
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

used_emojis = set()


# ================= TEXT CLEANING =================

def remove_sources(text):
    if not text:
        return ""

    text = str(text)

    # حذف لینک‌ها
    text = re.sub(
        r"https?://\S+|www\.\S+",
        "",
        text,
        flags=re.IGNORECASE
    )

    # حذف آیدی کانال‌ها
    text = re.sub(r"@\w+", "", text)

    # حذف عبارت‌های معرفی منبع
    patterns = [
        r"به\s*گزارش\s+[^،؛\n.!؟]+",
        r"به\s*نقل\s*از\s+[^،؛\n.!؟]+",
        r"گزارش\s+[^،؛\n.!؟]+\s+حاکی\s+است",
        r"منبع\s*[:：]\s*[^،؛\n.!؟]+",
        r"منابع\s*[:：]\s*[^،؛\n.!؟]+",
        r"بر\s*اساس\s*گزارش\s+[^،؛\n.!؟]+",
        r"طبق\s*گزارش\s+[^،؛\n.!؟]+",
        r"این\s*خبرگزاری\s+[^،؛\n.!؟]+",
    ]

    for pattern in patterns:
        text = re.sub(
            pattern,
            "",
            text,
            flags=re.IGNORECASE
        )

    # حذف نام رسانه‌ها
    for name in SOURCE_NAMES:
        text = re.sub(
            re.escape(name),
            "",
            text,
            flags=re.IGNORECASE
        )

    # حذف پرانتزهای خالی
    text = re.sub(r"\(\s*\)", "", text)
    text = re.sub(r"（\s*）", "", text)

    # اصلاح فاصله و علائم اضافی
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([،؛.!؟])", r"\1", text)
    text = re.sub(r"([،؛])\s*[،؛]+", r"\1", text)

    return text.strip(" -|،؛: ")


def clean(text):
    soup = BeautifulSoup(text or "", "html.parser")
    text = soup.get_text(" ", strip=True)
    return remove_sources(text)


# ================= ECONOMIC FILTER =================

def is_economic(title, summary):
    text = (title + " " + summary).lower()
    return any(word in text for word in KEYWORDS)


# ================= IMAGE =================

def get_image(item):

    for field in ["media_content", "media_thumbnail"]:
        media = item.get(field, [])

        for image in media:
            url = image.get("url")
            if url:
                return url

    for enclosure in item.get("enclosures", []):
        url = enclosure.get("href") or enclosure.get("url")

        if url and "image" in enclosure.get("type", ""):
            return url

    soup = BeautifulSoup(
        item.get("summary", ""),
        "html.parser"
    )

    img = soup.find("img")

    if img and img.get("src"):
        return img.get("src")

    link = item.get("link")

    if link:
        try:
            response = requests.get(
                link,
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=15
            )

            page = BeautifulSoup(
                response.text,
                "html.parser"
            )

            meta = page.find(
                "meta",
                property="og:image"
            )

            if meta and meta.get("content"):
                return urljoin(link, meta["content"])

        except Exception as error:
            print("Image error:", error)

    return None


# ================= EMOJI =================

def choose_emoji(options, forbidden=None):

    global used_emojis

    forbidden = forbidden or set()

    available = [
        emoji for emoji in options
        if emoji not in used_emojis
        and emoji not in forbidden
    ]

    if not available:
        used_emojis.clear()

        available = [
            emoji for emoji in options
            if emoji not in forbidden
        ]

    if not available:
        available = options

    selected = random.choice(available)
    used_emojis.add(selected)

    return selected


# ================= NEWS FORMAT =================

def make_news(title, summary):

    title = clean(title)
    summary = clean(summary)

    title_emoji = choose_emoji(TITLE_EMOJIS)

    if not summary:
        summary = "جزئیات بیشتری برای این خبر در متن منتشرشده ارائه نشده است."

    sentences = re.split(
        r'(?<=[.!؟])\s+',
        summary
    )

    sentences = [
        sentence.strip()
        for sentence in sentences
        if sentence.strip()
    ]

    paragraphs = []
    used_for_this_news = {title_emoji}

    for sentence in sentences[:3]:

        emoji = choose_emoji(
            BODY_EMOJIS,
            used_for_this_news
        )

        used_for_this_news.add(emoji)

        paragraphs.append(
            f"{emoji} {escape(sentence)}"
        )

    if not paragraphs:
        paragraphs = [
            "📰 " + escape(summary)
        ]

    return (
        f"{title_emoji} <b>{escape(title)}</b>\n\n"
        + "\n\n".join(paragraphs)
        + "\n\n"
        + SIGNATURE
    )


# ================= TELEGRAM SENDER =================

def send_news(text, image_url=None):

    if not BOT_TOKEN:
        print("BOT_TOKEN is missing")
        return False

    if image_url:
        try:
            response = requests.post(
                f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
                data={
                    "chat_id": CHAT_ID,
                    "photo": image_url,
                    "caption": text[:1000],
                    "parse_mode": "HTML"
                },
                timeout=30
            )

            if response.ok and response.json().get("ok"):
                return True

            print("Photo failed:", response.text)

        except Exception as error:
            print("Photo error:", error)

    try:
        response = requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
            data={
                "chat_id": CHAT_ID,
                "text": text,
                "parse_mode": "HTML",
                "disable_web_page_preview": True
            },
            timeout=30
        )

        print(response.json())

        return (
            response.ok
            and response.json().get("ok", False)
        )

    except Exception as error:
        print("Message error:", error)
        return False


# ================= MAIN =================

def main():

    sent_file = "sent_news.txt"

    if os.path.exists(sent_file):

        with open(
            sent_file,
            "r",
            encoding="utf-8"
        ) as file:
            sent = set(file.read().splitlines())

    else:
        sent = set()

    new_count = 0

    for source, address in SOURCES.items():

        try:
            feed = feedparser.parse(address)

            entries = list(feed.entries[:5])

            for item in reversed(entries):

                title = clean(
                    item.get("title", "")
                )

                link = item.get("link", "")

                summary = clean(
                    item.get("summary", "")
                    or item.get("description", "")
                )

                if not title or not link:
                    continue

                news_id = hashlib.md5(
                    link.encode("utf-8")
                ).hexdigest()

                if news_id in sent:
                    continue

                if not is_economic(title, summary):
                    continue

                image_url = get_image(item)

                message = make_news(
                    title,
                    summary
                )

                success = send_news(
                    message,
                    image_url
                )

                if success:

                    sent.add(news_id)
                    new_count += 1

                    time.sleep(3)

        except Exception as error:
            print("Source error:", source, error)

    with open(
        sent_file,
        "w",
        encoding="utf-8"
    ) as file:

        file.write(
            "\n".join(sorted(sent))
        )

    print("New news sent:", new_count)


if __name__ == "__main__":
    main()
