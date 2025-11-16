"""
Helper script to get your Telegram chat ID or channel ID.
Make sure you've sent at least one message to the bot first.
"""
import os
import requests
from dotenv import load_dotenv

load_dotenv()

bot_token = os.getenv("TELEGRAM_BOT_TOKEN") or "6965731200:AAEPLsCbIxnPeYagtmR6Iaz3hTjzDTxR7U4"

if not bot_token:
    print("Error: TELEGRAM_BOT_TOKEN not found in .env file")
    exit(1)

url = f"https://api.telegram.org/bot{bot_token}/getUpdates"

print("Fetching updates...")
print("(Make sure you've sent at least one message to @sainska_bot first)\n")

response = requests.get(url, timeout=10)

if response.status_code == 200:
    result = response.json()
    if result.get("ok"):
        updates = result.get("result", [])
        if not updates:
            print("⚠️  No updates found.")
            print("\nTo get your chat ID:")
            print("1. Open Telegram and send a message to @sainska_bot")
            print("2. Run this script again")
        else:
            print("✅ Found chat IDs:\n")
            seen_chats = set()
            for update in updates:
                if "message" in update:
                    chat = update["message"]["chat"]
                    chat_id = chat["id"]
                    chat_type = chat.get("type", "unknown")
                    chat_title = chat.get("title") or chat.get("first_name", "Unknown")
                    
                    if chat_id not in seen_chats:
                        seen_chats.add(chat_id)
                        print(f"Chat Type: {chat_type}")
                        print(f"Chat Name: {chat_title}")
                        print(f"Chat ID: {chat_id}")
                        print("-" * 40)
            if seen_chats:
                print("\n💡 Add one of these Chat IDs to your .env file:")
                print("   TELEGRAM_CHAT_ID=<chat_id_from_above>")
    else:
        print(f"❌ API Error: {result.get('description', 'Unknown error')}")
else:
    print(f"❌ HTTP Error {response.status_code}: {response.text}")

