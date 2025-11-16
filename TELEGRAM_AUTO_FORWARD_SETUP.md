# Telegram Auto-Forward Setup Guide

## Overview

The Telegram auto-forward feature automatically forwards all messages received by your bot to registered groups and channels. It auto-discovers groups/channels when the bot is added to them.

## ✅ Features

- **Auto-Discovery**: Automatically detects and registers groups/channels when bot is added
- **Auto-Forward**: Forwards all messages received by the bot to all registered targets
- **Persistent Storage**: Saves target chat IDs in `telegram_targets.json`
- **Manual Management**: Can manually add/remove target chats
- **Background Service**: Runs in a separate thread, doesn't block main bot

## 📋 Prerequisites

1. **Install python-telegram-bot**:
   ```bash
   pip install python-telegram-bot
   ```

2. **Disable Bot Privacy Mode** (Important!):
   - Go to [@BotFather](https://t.me/BotFather) on Telegram
   - Send `/setprivacy`
   - Select your bot
   - Choose **Disable** (Turn OFF)
   
   This allows the bot to read messages in groups.

## 🚀 Setup Steps

### Step 1: Enable Auto-Forward in Config

In your bot configuration or `.env` file:

```python
config.enable_telegram_auto_forward = True
```

Or via environment variable:
```bash
TELEGRAM_AUTO_FORWARD_ENABLED=true
```

### Step 2: Add Bot to Groups/Channels

1. **For Groups**:
   - Create or open a Telegram group
   - Add your bot (by @username)
   - Make it **Admin** with permission: **Send messages**

2. **For Channels**:
   - Open your channel
   - Add your bot as **Admin**
   - Give permission: **Post messages**

### Step 3: Bot Auto-Discovery

When you add the bot to a group or channel:
- The bot automatically detects it
- Saves the chat ID to `telegram_targets.json`
- Logs: `✅ Registered group/channel: [name] ([chat_id])`

### Step 4: Verify It Works

1. Send a message directly to your bot
2. Check your group → message should appear
3. Check your channel → message should appear

## 📝 Manual Chat ID Management

### Get Chat IDs

Use [@RawDataBot](https://t.me/RawDataBot):
1. Add @RawDataBot to your group/channel
2. Send any message
3. You'll see: `chat_id: -1001234567890`
4. Save this ID

### Manually Add Target

You can programmatically add targets:

```python
# In your bot code
if bot._telegram_auto_forward:
    bot._telegram_auto_forward.add_target(-1001234567890)  # Your chat ID
```

### Remove Target

```python
if bot._telegram_auto_forward:
    bot._telegram_auto_forward.remove_target(-1001234567890)
```

### List All Targets

```python
if bot._telegram_auto_forward:
    targets = bot._telegram_auto_forward.get_targets()
    print(f"Registered targets: {targets}")
```

## 🔧 Configuration Options

In `StrategyConfig`:

```python
# Enable/disable auto-forwarding
enable_telegram_auto_forward: bool = False

# File to store target chat IDs
telegram_auto_forward_db: str = "telegram_targets.json"
```

## 📊 How It Works

1. **Message Received**: Bot receives any message (direct chat, group, etc.)
2. **Filter**: Skips bot messages and commands (handled separately)
3. **Forward**: Copies message to all registered groups/channels
4. **Log**: Logs success/failure for each forward

## ⚠️ Important Notes

- **Privacy Mode**: Must be **OFF** for bot to read group messages
- **Admin Rights**: Bot needs admin rights in groups/channels to forward
- **Commands**: Command messages (starting with `/`) are NOT forwarded (handled by command handler)
- **Bot Messages**: Messages from other bots are NOT forwarded
- **Old Messages**: Bot can only forward new messages it receives, not old ones

## 🐛 Troubleshooting

### Bot Not Forwarding

1. **Check Privacy Mode**:
   - Go to @BotFather → `/setprivacy` → Disable

2. **Check Bot Permissions**:
   - Ensure bot is admin in groups/channels
   - Has "Send messages" permission

3. **Check Logs**:
   - Look for: `✅ Registered group/channel: ...`
   - Look for: `📤 Forwarded message to X chat(s)`

4. **Check Targets File**:
   - Open `telegram_targets.json`
   - Verify chat IDs are listed

### Bot Not Detecting Groups

- Ensure privacy mode is OFF
- Re-add bot to group/channel
- Check bot logs for registration messages

### Forwarding Fails

- Verify bot is still admin in target chats
- Check if chat IDs are correct (can be negative for groups)
- Ensure bot has send/post permissions

## 📁 File Structure

```
telegram_targets.json  # Stores registered chat IDs
{
  "targets": [
    -1001234567890,  # Channel ID
    -987654321       # Group ID
  ]
}
```

## 🔄 Integration with Trading Bot

The auto-forward service:
- Runs in background thread
- Doesn't interfere with trading operations
- Automatically starts when bot initializes
- Automatically stops when bot shuts down
- Can forward bot notifications to all groups/channels

## 💡 Advanced Usage

### Forward Bot Notifications

You can manually forward bot notifications:

```python
if bot._telegram_auto_forward:
    message = "<b>Trading Alert</b>\n\nNew trade executed!"
    count = bot._telegram_auto_forward.forward_message_to_all(message)
    print(f"Forwarded to {count} chats")
```

### Check Service Status

```python
if bot._telegram_auto_forward:
    is_running = bot._telegram_auto_forward.is_running()
    print(f"Auto-forward service: {'Running' if is_running else 'Stopped'}")
```

## ✅ Testing Checklist

- [ ] Installed `python-telegram-bot`
- [ ] Disabled bot privacy mode
- [ ] Added bot to group as admin
- [ ] Added bot to channel as admin
- [ ] Enabled `enable_telegram_auto_forward = True`
- [ ] Started bot and verified auto-discovery
- [ ] Sent test message to bot
- [ ] Verified message appears in group
- [ ] Verified message appears in channel

## 🎯 Example Usage

```python
from src.python_mt5_bot import MT5TradingBot, StrategyConfig

config = StrategyConfig(
    symbol="EURUSD",
    telegram_enabled=True,
    telegram_bot_token="YOUR_BOT_TOKEN",
    telegram_chat_id="YOUR_CHAT_ID",
    enable_telegram_auto_forward=True,  # Enable auto-forward
    telegram_auto_forward_db="telegram_targets.json"
)

bot = MT5TradingBot(config)
bot.run()  # Auto-forward service starts automatically
```

That's it! Your bot will now automatically forward all messages to registered groups and channels.

