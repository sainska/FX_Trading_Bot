"""
Telegram Auto-Forward Module
Automatically forwards all messages received by the bot to registered groups and channels.
Auto-discovers groups/channels when bot is added.
"""

import json
import logging
import threading
from pathlib import Path
from typing import Optional, List, Set
import requests

try:
    from telegram import Update, Chat
    from telegram.ext import (
        ApplicationBuilder,
        MessageHandler,
        ChatMemberHandler,
        filters,
        ContextTypes,
    )
    TELEGRAM_BOT_AVAILABLE = True
except ImportError:
    TELEGRAM_BOT_AVAILABLE = False


class TelegramAutoForward:
    """Automatically forwards all messages to registered groups and channels."""
    
    def __init__(
        self,
        bot_token: str,
        db_file: str = "telegram_targets.json",
        enabled: bool = True
    ):
        """
        Initialize auto-forward service.
        
        Args:
            bot_token: Telegram bot token
            db_file: Path to JSON file storing target chat IDs
            enabled: Whether auto-forwarding is enabled
        """
        self.bot_token = bot_token
        self.db_file = Path(db_file)
        self.enabled = enabled
        self.logger = logging.getLogger("TelegramAutoForward")
        self._targets: Set[int] = set()
        self._app = None
        self._thread: Optional[threading.Thread] = None
        self._running = False
        
        # Load existing targets
        self._load_targets()
        
        if not TELEGRAM_BOT_AVAILABLE:
            self.logger.warning(
                "python-telegram-bot not installed. Auto-forwarding disabled. "
                "Install with: pip install python-telegram-bot"
            )
            self.enabled = False
    
    def _load_targets(self) -> None:
        """Load target chat IDs from file."""
        if not self.db_file.exists():
            self._targets = set()
            return
        
        try:
            with open(self.db_file, "r") as f:
                data = json.load(f)
                self._targets = set(data.get("targets", []))
                self.logger.info(f"Loaded {len(self._targets)} target chats from {self.db_file}")
        except Exception as e:
            self.logger.warning(f"Error loading targets: {e}")
            self._targets = set()
    
    def _save_targets(self) -> None:
        """Save target chat IDs to file."""
        try:
            data = {"targets": list(self._targets)}
            with open(self.db_file, "w") as f:
                json.dump(data, f, indent=2)
            self.logger.debug(f"Saved {len(self._targets)} target chats to {self.db_file}")
        except Exception as e:
            self.logger.error(f"Error saving targets: {e}")
    
    def _register_chat(self, chat: Chat) -> None:
        """Register a group or channel when bot is added."""
        if chat.id not in self._targets:
            chat_type = chat.type
            if chat_type in ("supergroup", "channel", "group"):
                self._targets.add(chat.id)
                self._save_targets()
                chat_name = getattr(chat, 'title', f'Chat {chat.id}')
                self.logger.info(f"✅ Registered {chat_type}: {chat_name} ({chat.id})")
    
    async def _on_chat_member(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Detect when bot is added to a group/channel."""
        if not update.chat_member:
            return
        
        member = update.chat_member.new_chat_member
        if member and member.user and member.user.id == context.bot.id:
            await self._register_chat(update.chat_member.chat)
    
    async def _auto_forward(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Forward every message the bot receives to ALL registered groups/channels."""
        if not self.enabled:
            return
        
        message = update.message
        if not message:
            return
        
        # Forward messages sent directly to the bot (private messages)
        # Also forward messages from groups where bot is admin (if privacy mode is off)
        is_private_chat = message.chat.type == "private"
        is_group_message = message.chat.type in ("group", "supergroup")
        
        # Only forward:
        # 1. Private messages sent to the bot
        # 2. Group messages (if privacy mode is off and bot can read them)
        if not (is_private_chat or is_group_message):
            return
        
        # Don't forward bot's own messages (to avoid loops)
        if message.from_user and message.from_user.is_bot and message.from_user.id == context.bot.id:
            return
        
        # Forward command messages too (they'll be handled by command handler AND forwarded)
        # This allows groups to see what commands users are sending
        # If you want to skip commands, uncomment the next line:
        # if message.text and message.text.startswith('/') and is_private_chat:
        #     return
        
        if not self._targets:
            self.logger.debug("No target chats registered. Skipping forward.")
            return
        
        forwarded_count = 0
        failed_count = 0
        
        for chat_id in self._targets:
            try:
                # Use copy_message instead of forward_message to avoid "forwarded from" tag
                # This makes it look like the bot is posting directly
                await context.bot.copy_message(
                    chat_id=chat_id,
                    from_chat_id=message.chat_id,
                    message_id=message.message_id
                )
                forwarded_count += 1
            except Exception as e:
                failed_count += 1
                error_msg = str(e).lower()
                # Don't log common errors (bot not in chat, etc.)
                if "chat not found" not in error_msg and "not enough rights" not in error_msg:
                    self.logger.warning(f"⚠️ Could not forward to {chat_id}: {e}")
        
        if forwarded_count > 0:
            source = "private chat" if is_private_chat else f"group '{message.chat.title}'"
            self.logger.info(f"📤 Forwarded message from {source} to {forwarded_count} chat(s)")
    
    def add_target(self, chat_id: int) -> bool:
        """
        Manually add a target chat ID.
        
        Args:
            chat_id: Telegram chat ID (can be negative for groups/channels)
            
        Returns:
            True if added, False if already exists
        """
        if chat_id not in self._targets:
            self._targets.add(chat_id)
            self._save_targets()
            self.logger.info(f"✅ Added target chat: {chat_id}")
            return True
        return False
    
    def remove_target(self, chat_id: int) -> bool:
        """
        Remove a target chat ID.
        
        Args:
            chat_id: Telegram chat ID to remove
            
        Returns:
            True if removed, False if not found
        """
        if chat_id in self._targets:
            self._targets.remove(chat_id)
            self._save_targets()
            self.logger.info(f"❌ Removed target chat: {chat_id}")
            return True
        return False
    
    def get_targets(self) -> List[int]:
        """Get list of all target chat IDs."""
        return list(self._targets)
    
    def start(self) -> None:
        """Start the auto-forward service in a background thread."""
        if not self.enabled or not TELEGRAM_BOT_AVAILABLE:
            self.logger.warning("Auto-forwarding not available (disabled or library not installed)")
            return
        
        if self._running:
            self.logger.warning("Auto-forward service already running")
            return
        
        self._running = True
        self._thread = threading.Thread(target=self._run_service, daemon=True)
        self._thread.start()
        self.logger.info("🚀 Telegram auto-forward service started")
    
    def stop(self) -> None:
        """Stop the auto-forward service."""
        self._running = False
        if self._app:
            try:
                # Stop the application
                import asyncio
                loop = self._app._loop
                if loop and loop.is_running():
                    loop.call_soon_threadsafe(self._app.stop)
            except Exception as e:
                self.logger.warning(f"Error stopping service: {e}")
        
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=5)
        
        self.logger.info("🛑 Telegram auto-forward service stopped")
    
    def _run_service(self) -> None:
        """Run the Telegram bot service in background thread."""
        try:
            self._app = ApplicationBuilder().token(self.bot_token).build()
            
            # Detect when bot is added to groups/channels
            self._app.add_handler(
                ChatMemberHandler(self._on_chat_member, ChatMemberHandler.MY_CHAT_MEMBER)
            )
            
            # Forward everything the bot receives
            self._app.add_handler(MessageHandler(filters.ALL, self._auto_forward))
            
            # Start polling
            self.logger.info(f"📡 Listening for messages (registered {len(self._targets)} targets)")
            self._app.run_polling(drop_pending_updates=True)
        except Exception as e:
            self.logger.error(f"Error in auto-forward service: {e}", exc_info=True)
            self._running = False
    
    def is_running(self) -> bool:
        """Check if the service is running."""
        return self._running and self._thread and self._thread.is_alive()
    
    def forward_message_to_all(self, text: str, parse_mode: str = "HTML") -> int:
        """
        Manually forward a text message to all registered targets.
        Useful for forwarding bot notifications.
        
        Args:
            text: Message text to forward
            parse_mode: Parse mode (HTML, Markdown, etc.)
            
        Returns:
            Number of successful forwards
        """
        if not self._targets:
            return 0
        
        api_url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        success_count = 0
        
        for chat_id in self._targets:
            try:
                payload = {
                    "chat_id": str(chat_id),
                    "text": text,
                    "parse_mode": parse_mode,
                    "disable_web_page_preview": True
                }
                response = requests.post(api_url, json=payload, timeout=30)  # Increased timeout
                response.raise_for_status()
                if response.json().get("ok"):
                    success_count += 1
            except Exception as e:
                self.logger.debug(f"Failed to forward to {chat_id}: {e}")
        
        return success_count

