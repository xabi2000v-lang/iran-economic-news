import os
import requests

BOT_TOKEN = os.getenv("BOT_TOKEN")
CHAT_ID = "-1005807864266"

def send_message(text):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

    response = requests.post(url, data={
        "chat_id": CHAT_ID,
        "text": text
    })

    print(response.json())

if __name__ == "__main__":
    send_message("ربات خبری با موفقیت راه‌اندازی شد! ✅")
