"""
Telegram Commands Handler for Trading Bot
Handles interactive commands from Telegram users
"""

import logging
import re
from datetime import datetime, timezone
from typing import Optional, Dict, Any
import requests

try:
    import MetaTrader5 as mt5
    MT5_AVAILABLE = True
except ImportError:
    MT5_AVAILABLE = False


class TelegramCommandHandler:
    """Handles interactive Telegram commands for the trading bot."""
    
    def __init__(
        self,
        bot_token: str,
        chat_id: str,
        trading_bot_instance: Optional[Any] = None
    ):
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.bot = trading_bot_instance
        self.logger = logging.getLogger("TelegramCommands")
        self.api_url = f"https://api.telegram.org/bot{bot_token}"
        self._trading_paused = False
        self._last_update_id = 0
        
    def set_bot_instance(self, bot_instance: Any) -> None:
        """Set the trading bot instance for command execution."""
        self.bot = bot_instance
    
    def pause_trading(self) -> bool:
        """Pause trading."""
        self._trading_paused = True
        self.logger.info("Trading paused via Telegram command")
        return True
    
    def resume_trading(self) -> bool:
        """Resume trading."""
        self._trading_paused = False
        self.logger.info("Trading resumed via Telegram command")
        return True
    
    def is_trading_paused(self) -> bool:
        """Check if trading is paused."""
        return self._trading_paused
    
    def get_stats(self) -> str:
        """Get current trading statistics."""
        if not self.bot:
            return "❌ Bot instance not available"
        
        account = mt5.account_info() if MT5_AVAILABLE else None
        positions = mt5.positions_get(symbol=self.bot.config.symbol) if MT5_AVAILABLE else []
        
        stats = (
            f"📊 <b>TRADING STATISTICS</b>\n\n"
            f"<b>Account Status</b>\n"
            f"Balance: <code>${account.balance:.2f}</code>\n" if account else ""
            f"Equity: <code>${account.equity:.2f}</code>\n" if account else ""
            f"Margin: <code>${account.margin:.2f}</code>\n" if account else ""
            f"Free Margin: <code>${account.margin_free:.2f}</code>\n" if account else ""
            f"Margin Level: <code>{account.margin_level:.2f}%</code>\n\n" if account else ""
            f"<b>Performance</b>\n"
            f"Total Trades: <code>{self.bot._total_trades}</code>\n"
            f"Winning: <code>{self.bot._winning_trades}</code>\n"
            f"Losing: <code>{self.bot._losing_trades}</code>\n"
            f"Win Rate: <code>{(self.bot._winning_trades / self.bot._total_trades * 100) if self.bot._total_trades > 0 else 0:.2f}%</code>\n"
            f"Net Profit: <code>${self.bot._total_profit - self.bot._total_loss:.2f}</code>\n\n"
            f"<b>Open Positions</b>\n"
            f"Count: <code>{len(positions) if positions else 0}</code>\n"
        )
        
        if positions:
            for pos in positions:
                direction = "🟢 BUY" if pos.type == mt5.ORDER_TYPE_BUY else "🔴 SELL"
                stats += (
                    f"\n{direction} | Ticket: <code>{pos.ticket}</code>\n"
                    f"Entry: <code>{pos.price_open:.5f}</code> | "
                    f"P&L: <code>${pos.profit:.2f}</code>\n"
                )
        else:
            stats += "\n<i>No open positions</i>"
        
        stats += f"\n\n<b>Trading Status:</b> {'⏸️ PAUSED' if self._trading_paused else '▶️ ACTIVE'}"
        
        return stats
    
    def force_close_all(self) -> str:
        """Force close all open positions."""
        if not self.bot:
            return "❌ Bot instance not available"
        
        if not MT5_AVAILABLE:
            return "❌ MT5 not available"
        
        positions = mt5.positions_get(symbol=self.bot.config.symbol) or []
        if not positions:
            return "ℹ️ No open positions to close"
        
        closed_count = 0
        results = []
        
        for pos in positions:
            try:
                tick = mt5.symbol_info_tick(self.bot.config.symbol)
                if not tick:
                    results.append(f"❌ Failed to get tick for position {pos.ticket}")
                    continue
                
                price = tick.bid if pos.type == mt5.ORDER_TYPE_BUY else tick.ask
                order_type = mt5.ORDER_TYPE_SELL if pos.type == mt5.ORDER_TYPE_BUY else mt5.ORDER_TYPE_BUY
                
                request = {
                    "action": mt5.TRADE_ACTION_DEAL,
                    "symbol": self.bot.config.symbol,
                    "volume": pos.volume,
                    "type": order_type,
                    "position": pos.ticket,
                    "price": price,
                    "deviation": self.bot.config.deviation_points,
                    "magic": self.bot.config.magic_number,
                    "comment": "FORCE_CLOSE_TELEGRAM",
                    "type_filling": mt5.ORDER_FILLING_FOK,
                }
                
                result = mt5.order_send(request)
                if result and result.retcode == mt5.TRADE_RETCODE_DONE:
                    closed_count += 1
                    results.append(f"✅ Closed position {pos.ticket} | P&L: ${pos.profit:.2f}")
                else:
                    results.append(f"❌ Failed to close position {pos.ticket}: {result.comment if result else 'Unknown error'}")
            except Exception as e:
                results.append(f"❌ Error closing position {pos.ticket}: {str(e)}")
        
        summary = (
            f"🔒 <b>FORCE CLOSE RESULTS</b>\n\n"
            f"Closed: <code>{closed_count}/{len(positions)}</code> positions\n\n"
        )
        summary += "\n".join(results)
        
        return summary
    
    def get_config(self) -> str:
        """Get current bot configuration."""
        if not self.bot:
            return "❌ Bot instance not available"
        
        config = self.bot.config
        config_text = (
            f"⚙️ <b>BOT CONFIGURATION</b>\n\n"
            f"<b>Symbol:</b> <code>{config.symbol}</code>\n"
            f"<b>Risk per Trade:</b> <code>{config.risk_per_trade*100:.1f}%</code>\n"
            f"<b>Max Positions:</b> <code>{config.max_positions}</code>\n"
            f"<b>Order Type:</b> <code>{config.order_type}</code>\n"
            f"<b>ATR Multiplier SL:</b> <code>{config.atr_multiplier_sl}</code>\n"
            f"<b>ATR Multiplier TP:</b> <code>{config.atr_multiplier_tp}</code>\n"
            f"<b>Max Spread:</b> <code>{config.max_spread_points}</code> points\n"
            f"<b>Daily Loss Limit:</b> <code>{config.daily_loss_limit_percent}%</code>\n"
            f"<b>Max Drawdown:</b> <code>{config.max_drawdown_percent}%</code>\n"
            f"<b>Multi-Strategy:</b> {'✅' if config.enable_multi_strategy else '❌'}\n"
            f"<b>News Filter:</b> {'✅' if config.enable_news_filter else '❌'}\n"
            f"<b>Trading Paused:</b> {'⏸️ YES' if self._trading_paused else '▶️ NO'}\n"
        )
        
        return config_text
    
    def update_config(self, param: str, value: str) -> str:
        """Update bot configuration parameter."""
        if not self.bot:
            return "❌ Bot instance not available"
        
        config = self.bot.config
        
        try:
            # Parse value based on expected type
            if param.lower() in ['risk_per_trade', 'atr_multiplier_sl', 'atr_multiplier_tp', 
                                 'max_spread_points', 'daily_loss_limit_percent', 'max_drawdown_percent']:
                float_value = float(value)
                if param.lower() == 'risk_per_trade':
                    if 0 < float_value <= 10:
                        config.risk_per_trade = float_value / 100
                        return f"✅ Updated risk_per_trade to {float_value}%"
                    else:
                        return "❌ Risk per trade must be between 0.1% and 10%"
                elif param.lower() == 'atr_multiplier_sl':
                    config.atr_multiplier_sl = float_value
                    return f"✅ Updated atr_multiplier_sl to {float_value}"
                elif param.lower() == 'atr_multiplier_tp':
                    config.atr_multiplier_tp = float_value
                    return f"✅ Updated atr_multiplier_tp to {float_value}"
                elif param.lower() == 'max_spread_points':
                    config.max_spread_points = float_value
                    return f"✅ Updated max_spread_points to {float_value}"
                elif param.lower() == 'daily_loss_limit_percent':
                    config.daily_loss_limit_percent = float_value
                    return f"✅ Updated daily_loss_limit_percent to {float_value}%"
                elif param.lower() == 'max_drawdown_percent':
                    config.max_drawdown_percent = float_value
                    return f"✅ Updated max_drawdown_percent to {float_value}%"
            
            elif param.lower() == 'order_type':
                if value.lower() in ['market', 'limit', 'stop']:
                    config.order_type = value.lower()
                    return f"✅ Updated order_type to {value.lower()}"
                else:
                    return "❌ Order type must be: market, limit, or stop"
            
            elif param.lower() == 'max_positions':
                int_value = int(value)
                if 1 <= int_value <= 10:
                    config.max_positions = int_value
                    return f"✅ Updated max_positions to {int_value}"
                else:
                    return "❌ Max positions must be between 1 and 10"
            
            elif param.lower() in ['enable_multi_strategy', 'enable_news_filter']:
                bool_value = value.lower() in ['true', '1', 'yes', 'on']
                if param.lower() == 'enable_multi_strategy':
                    config.enable_multi_strategy = bool_value
                    return f"✅ Updated enable_multi_strategy to {bool_value}"
                elif param.lower() == 'enable_news_filter':
                    config.enable_news_filter = bool_value
                    return f"✅ Updated enable_news_filter to {bool_value}"
            
            else:
                return f"❌ Unknown parameter: {param}"
        
        except ValueError:
            return f"❌ Invalid value format for {param}"
        except Exception as e:
            return f"❌ Error updating config: {str(e)}"
    
    def process_command(self, command: str, args: list = None) -> str:
        """Process a Telegram command and return response."""
        if args is None:
            args = []
        
        command = command.lower().strip()
        
        if command in ['/start', '/help']:
            return (
                "🤖 <b>TRADING BOT COMMANDS</b>\n\n"
                "<b>Available Commands:</b>\n"
                "/stats - Get trading statistics\n"
                "/config - Get current configuration\n"
                "/pause - Pause trading\n"
                "/resume - Resume trading\n"
                "/closeall - Force close all positions\n"
                "/set &lt;param&gt; &lt;value&gt; - Update configuration\n"
                "\n<b>Examples:</b>\n"
                "/set risk_per_trade 2\n"
                "/set max_positions 2\n"
                "/set order_type limit\n"
            )
        
        elif command == '/stats':
            return self.get_stats()
        
        elif command == '/config':
            return self.get_config()
        
        elif command == '/pause':
            self.pause_trading()
            return "⏸️ Trading paused"
        
        elif command == '/resume':
            self.resume_trading()
            return "▶️ Trading resumed"
        
        elif command == '/closeall':
            return self.force_close_all()
        
        elif command == '/set':
            if len(args) < 2:
                return "❌ Usage: /set &lt;parameter&gt; &lt;value&gt;\nExample: /set risk_per_trade 2"
            return self.update_config(args[0], args[1])
        
        else:
            return f"❌ Unknown command: {command}\nUse /help for available commands"
    
    def get_updates(self) -> list:
        """Get updates from Telegram (for polling mode)."""
        try:
            url = f"{self.api_url}/getUpdates"
            params = {
                "offset": self._last_update_id + 1,
                "timeout": 30,  # Increased timeout
                "allowed_updates": ["message"]
            }
            response = requests.get(url, params=params, timeout=30)  # Increased timeout
            response.raise_for_status()
            data = response.json()
            
            if not data.get("ok"):
                return []
            
            updates = data.get("result", [])
            processed = []
            
            for update in updates:
                self._last_update_id = max(self._last_update_id, update.get("update_id", 0))
                message = update.get("message", {})
                chat_id = str(message.get("chat", {}).get("id", ""))
                
                # Only process messages from authorized chat
                if chat_id != str(self.chat_id):
                    continue
                
                text = message.get("text", "").strip()
                if not text or not text.startswith("/"):
                    continue
                
                # Parse command
                parts = text.split()
                command = parts[0] if parts else ""
                args = parts[1:] if len(parts) > 1 else []
                
                # Process command
                response_text = self.process_command(command, args)
                
                # Send response
                self.send_message(response_text)
                processed.append(update)
            
            return processed
        
        except Exception as e:
            self.logger.warning(f"Error getting Telegram updates: {e}")
            return []
    
    def send_message(self, text: str) -> bool:
        """Send a message to Telegram."""
        try:
            url = f"{self.api_url}/sendMessage"
            payload = {
                "chat_id": str(self.chat_id),
                "text": text,
                "parse_mode": "HTML",
                "disable_web_page_preview": True
            }
            response = requests.post(url, json=payload, timeout=30)  # Increased timeout
            response.raise_for_status()
            return response.json().get("ok", False)
        except Exception as e:
            self.logger.warning(f"Error sending Telegram message: {e}")
            return False

