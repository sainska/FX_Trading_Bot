"""
Quick script to delete Telegram webhook so the bot can receive updates via getUpdates.
Run this once to clear any existing webhook.
"""
import os
import requests
from dotenv import load_dotenv

load_dotenv()

bot_token = os.getenv("TELEGRAM_BOT_TOKEN") or "6965731200:AAEPLsCbIxnPeYagtmR6Iaz3hTjzDTxR7U4"

if not bot_token:
    print("Error: TELEGRAM_BOT_TOKEN not found in .env file")
    exit(1)

url = f"https://api.telegram.org/bot{bot_token}/deleteWebhook"

# Delete webhook with drop_pending_updates=True to clear any pending updates
response = requests.post(url, json={"drop_pending_updates": True})

if response.status_code == 200:
    result = response.json()
    if result.get("ok"):
        print("✅ Webhook deleted successfully!")
        print(f"Result: {result.get('result', 'Webhook removed')}")
    else:
        print(f"❌ Error: {result.get('description', 'Unknown error')}")
else:
    print(f"❌ HTTP Error {response.status_code}: {response.text}")

