import os
import requests

# Telegram Test
BOT = os.environ.get("TELEGRAM_BOT_TOKEN")
CHAT = os.environ.get("TELEGRAM_CHAT_ID")

print("Telegram Test Start...")

url = f"https://api.telegram.org/bot{BOT}/sendMessage"
data = {"chat_id": CHAT, "text": "Hello Best Friend! V2 Test 1 - Telegram is Working ✅"}

r = requests.get(url, params=data)
print(r.text)

if r.status_code == 200:
    print("SUCCESS: Telegram OK")
else:
    print("FAILED: Telegram Problem")

