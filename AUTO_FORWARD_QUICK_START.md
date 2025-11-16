# Quick Start: Telegram Auto-Forward

## ✅ What It Does

**All messages sent directly to your bot will automatically be forwarded to all groups and channels where the bot is an admin.**

## 🚀 Setup (3 Steps)

### Step 1: Disable Bot Privacy Mode
1. Go to [@BotFather](https://t.me/BotFather)
2. Send `/setprivacy`
3. Select your bot
4. Choose **Disable** (Turn OFF)

### Step 2: Add Bot to Groups/Channels
1. **For Groups:**
   - Add your bot to the group
   - Make it **Admin** with "Send messages" permission

2. **For Channels:**
   - Add your bot to the channel
   - Make it **Admin** with "Post messages" permission

### Step 3: Start Your Bot
The auto-forward is **enabled by default**. Just start your bot:

```bash
python src/python_mt5_bot.py
```

When you add the bot to a group/channel, you'll see:
```
✅ Registered group: My Trading Group (-987654321)
```

## 📤 How It Works

1. **User sends message to bot** → Bot receives it
2. **Bot automatically forwards** → Message appears in all registered groups/channels
3. **Bot notifications** → Trading alerts, status updates, etc. are also forwarded

## 🧪 Test It

1. Send a message directly to your bot (private chat)
2. Check your group → Message should appear
3. Check your channel → Message should appear

## 📝 Configuration

Auto-forward is **enabled by default**. To disable:

```python
config.enable_telegram_auto_forward = False
```

Or in `.env`:
```
TELEGRAM_AUTO_FORWARD_ENABLED=false
```

## 📁 Target Storage

Registered groups/channels are saved in `telegram_targets.json`:
```json
{
  "targets": [
    -1001234567890,
    -987654321
  ]
}
```

## ⚠️ Important Notes

- **Privacy Mode MUST be OFF** for bot to read group messages
- Bot needs **Admin rights** in groups/channels
- Messages are **copied** (not forwarded) to avoid "forwarded from" tags
- Bot's own notifications are also forwarded to groups/channels

## 🎯 That's It!

Once set up, all messages sent to your bot will automatically appear in your groups and channels!

