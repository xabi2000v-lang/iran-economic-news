
import os
import re
import time
import hashlib
import requests
import feedparser
from bs4 import BeautifulSoup

BOT_TOKEN = os.getenv("BOT_TOKEN")
CHAT_ID = "-1005807864266"

SOURCES = {
    "تجارت‌نیوز": "https://tejaratnews.com/feed",
    "ایرنا": "https://www.irna.ir/rss/tp/20",
    "ایسنا": "https://www.isna.ir/rss/tp/34",
    "پول‌نیوز": "https://poollnews.ir/feed/",
}

KEYWORDS = [
    "اقتصاد", "بازار", "دلار", "طلا", "سکه", "بورس",
    "بانک", "تورم", "قیمت", "ارز", "نفت", "مسکن",
    "خودرو", "تجارت", "صادرات", "واردات", "سهام",
    "حقوق", "دستمزد", "یارانه", "انرژی", "بیت کوین",
    "کریپتو", "سرمایه", "تولید", "صنعت", "مالیات"
]

def clean(text):
    soup = BeautifulSoup(text or "", "html.parser")
    return re.sub(r"\s+", " ", soup.get_text(" ", strip=True))

def get_image(item):
    for key in ["media_content", "media_thumbnail"]:
        media = item.get(key, [])
        if media and media[0].get("url"):
            return media[0]["url"]

    for enclosure in item.get("enclosures", []):
        if enclosure.get("type", "").startswith("image"):
            return enclosure.get("href") or enclosure.get("url")

    html = item.get("summary", "")
    soup = BeautifulSoup(html, "html.parser")
    img = soup.find("img")
    if img:
        return img.get("src")

    return None

def is_economic(title, summary):
    text = (title + " " + summary).lower()
    return any(word in text for word in KEYWORDS)

def make_news(title, summary, source):
    icons = ["📊", "💰", "📉", "🏦", "🪙", "📈", "🌍"]
    digest = hashlib.md5(title.encode()).hexdigest()
    icon = icons[int(digest[:4], 16) % len(icons)]

    summary = clean(summary)
    if not summary:
        summary = "برای جزئیات بیشتر، خبر اصلی را از منبع دنبال کنید."

    summary = summary[:650]

    return (
        f"{icon} **{title}**\n\n"
        f"📰 {summary}\n\n"
        f"🔎 منبع: {source}\n\n"
        f"@eco_mohammad1"
    )

def send_news(text, image_url=None):
    if image_url:
        try:
            response = requests.post(
                f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
                data={
                    "chat_id": CHAT_ID,
                    "photo": image_url,
                    "caption": text[:1000]
                },
                timeout=30
            )
            if response.ok and response.json().get("ok"):
                return
        except Exception as error:
            print("Photo error:", error)

    response = requests.post(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
        data={
            "chat_id": CHAT_ID,
            "text": text.replace("**", ""),
            "disable_web_page_preview": True
        },
        timeout=30
    )
    print(response.status_code)

def main():
    seen_file = "sent_news.txt"

    if os.path.exists(seen_file):
        with open(seen_file, "r") as f:
            sent = set(f.read().splitlines())
    else:
        sent = set()

    new_ids = []

    for source, url in SOURCES.items():
        try:
            feed = feedparser.parse(url)

            for item in reversed(feed.entries[-10:]):
                title = clean(item.get("title", ""))
                link = item.get("link", "")
                summary = clean(item.get("summary", ""))

                if not title or not link:
                    continue

                news_id = hashlib.md5(link.encode()).hexdigest()

                if news_id in sent:
                    continue

                if not is_economic(title, summary):
                    continue

                text = make_news(title, summary, source)
                image = get_image(item)

                send_news(text, image)

                sent.add(news_id)
                new_ids.append(news_id)
                time.sleep(3)

        except Exception as error:
            print(source, error)

    with open(seen_file, "w") as f:
        f.write("\n".join(sent))

    print("News check finished:", len(new_ids))

if __name__ == "__main__":
    main()
