
import os
import time
import requests
import feedparser

BOT_TOKEN = os.getenv("BOT_TOKEN")
CHAT_ID = "-1005807864266"

SOURCES = {
    "تجارت‌نیوز": "https://tejaratnews.com/feed",
}

sent = set()

def send_message(text):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    requests.post(url, data={
        "chat_id": CHAT_ID,
        "text": text[:4000],
        "disable_web_page_preview": True
    }, timeout=30)

def check_news():
    for source, address in SOURCES.items():
        try:
            feed = feedparser.parse(address)

            for item in reversed(feed.entries):
                link = item.get("link", "")
                title = item.get("title", "")

                if not link or not title or link in sent:
                    continue

                message = (
                    f"📰 {title}\n\n"
                    f"🔗 {link}\n\n"
                    f"منبع: {source}"
                )

                send_message(message)
                sent.add(link)
                time.sleep(2)

        except Exception as error:
            print(error)

if __name__ == "__main__":
    print("Economic News Bot Started")
    while True:
        check_news()
        time.sleep(300)
