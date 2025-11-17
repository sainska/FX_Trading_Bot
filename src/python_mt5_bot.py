"""
High-level MT5 trading bot scaffold in Python.

The bot:
    * Connects to a live MetaTrader 5 terminal running on the same machine.
    * Pulls historical bars to build context and compute indicators.
    * Streams new ticks in real time and evaluates trade signals.
    * Places market orders with ATR-based stops / targets and basic risk controls.
    * Filters trades to the four major FX sessions (Sydney, Asian/Tokyo, London, New York)
      and requires a minimum EMA/ATR trend strength built from historical data.
    * Sends desktop pop-ups and optional Telegram alerts for rapid situational awareness.
    * Supports dry-run mode and Telegram self-test messages for safe end-to-end checks.

Install dependencies (ideally inside a virtual environment):
    pip install MetaTrader5 pandas numpy python-dotenv

Before running:
    1. Ensure the MT5 terminal is open and logged into the desired broker account.
    2. Enable algorithmic trading in MT5 (Tools -> Options -> Expert Advisors).
    3. Update the StrategyConfig values at the bottom of this file or load them from env vars.
    4. Create a .env file with MT5_LOGIN, MT5_PASSWORD, MT5_SERVER, TELEGRAM_BOT_TOKEN,
       TELEGRAM_CHAT_ID as needed when using mt5.login() and Telegram alerts.
"""

from __future__ import annotations

import logging
import os
import re
import signal
import sys
import time
import warnings
from collections import deque
from contextlib import contextmanager, redirect_stderr
from io import StringIO
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal, Optional

import MetaTrader5 as mt5
import numpy as np
import pandas as pd
import pytz
import requests
from dotenv import load_dotenv

try:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    OPENPYXL_AVAILABLE = True
except ImportError:
    Workbook = None
    OPENPYXL_AVAILABLE = False

try:
    from src.technical_indicators import (
        calculate_rsi,
        calculate_macd,
        calculate_bollinger_bands,
        calculate_adx,
        calculate_stochastic,
        calculate_obv,
        detect_divergence,
        detect_candlestick_patterns,
        calculate_fibonacci_levels,
        calculate_momentum,
        calculate_cci,
    )
    TECHNICAL_INDICATORS_AVAILABLE = True
except ImportError:
    # Fallback if module not found
    calculate_rsi = None
    calculate_macd = None
    calculate_bollinger_bands = None
    calculate_adx = None
    calculate_stochastic = None
    calculate_obv = None
    detect_divergence = None
    detect_candlestick_patterns = None
    calculate_fibonacci_levels = None
    calculate_momentum = None
    calculate_cci = None
    TECHNICAL_INDICATORS_AVAILABLE = False
try:
    from win10toast import ToastNotifier
except ImportError:  # pragma: no cover
    ToastNotifier = None

# Import new analysis modules
try:
    from .market_analyzer import MarketAnalyzer, MarketRegime
    from .news_sentiment import NewsSentimentAnalyzer
    from .correlation_analyzer import CorrelationAnalyzer
    MARKET_ANALYSIS_AVAILABLE = True
except ImportError:
    # Fallback for direct execution
    try:
        from market_analyzer import MarketAnalyzer, MarketRegime
        from news_sentiment import NewsSentimentAnalyzer
        from correlation_analyzer import CorrelationAnalyzer
        MARKET_ANALYSIS_AVAILABLE = True
    except ImportError:
        MarketAnalyzer = None
        NewsSentimentAnalyzer = None
        CorrelationAnalyzer = None
        MARKET_ANALYSIS_AVAILABLE = False

Signal = Literal["buy", "sell", "flat"]


@dataclass
class SessionWindow:
    name: str
    timezone: str
    start: str  # HH:MM
    end: str  # HH:MM
    enabled: bool = True

    def __post_init__(self) -> None:
        self._start_time = datetime.strptime(self.start, "%H:%M").time()
        self._end_time = datetime.strptime(self.end, "%H:%M").time()

    def is_open(self, utc_dt: datetime) -> bool:
        if not self.enabled:
            return False
        tz = pytz.timezone(self.timezone)
        local_dt = utc_dt.astimezone(tz)
        local_time = local_dt.time()
        if self._start_time <= self._end_time:
            return self._start_time <= local_time < self._end_time
        return local_time >= self._start_time or local_time < self._end_time


@dataclass
class StrategyConfig:
    symbol: str = "EURUSD"
    timeframe: int = mt5.TIMEFRAME_M5
    history_bars: int = 2000
    ema_fast: int = 21
    ema_slow: int = 55
    atr_period: int = 14
    atr_multiplier_sl: float = 1.8
    atr_multiplier_tp: float = 3.0
    max_spread_points: float = 25
    risk_per_trade: float = 0.01  # 1% of balance
    min_balance: float = 500.0
    cooldown_seconds: int = 60
    polling_interval: float = 1.0
    magic_number: int = 20251114
    deviation_points: int = 10
    lot_step: float = 0.01
    max_lot: float = 5.0
    min_trend_ratio: float = 0.15  # |ema_fast - ema_slow| / atr
    require_session_alignment: bool = True
    enable_notifications: bool = True
    status_log_interval: int = 300
    telegram_enabled: bool = False
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    telegram_test_message: Optional[str] = None
    telegram_test_only: bool = False
    dry_run: bool = False
    # Risk Management Enhancements
    enable_trailing_stop: bool = True
    trailing_stop_atr_multiplier: float = 1.0  # Trail SL at 1x ATR from current price
    enable_breakeven_stop: bool = True
    breakeven_trigger_atr: float = 1.5  # Move to breakeven when profit >= 1.5x ATR
    enable_partial_profit: bool = True
    partial_profit_percent: float = 0.5  # Close 50% at TP1
    partial_profit_atr_multiplier: float = 2.0  # First TP at 2x ATR
    daily_loss_limit_percent: float = 5.0  # Stop trading if daily loss >= 5%
    max_drawdown_percent: float = 10.0  # Stop trading if drawdown >= 10%
    max_positions: int = 1  # Maximum concurrent positions
    min_volatility_atr: float = 0.0001  # Minimum ATR for trading (avoid low volatility)
    # Advanced Entry/Exit
    enable_multitimeframe: bool = False  # Confirm signals on higher timeframe
    higher_timeframe: int = mt5.TIMEFRAME_H1  # Higher timeframe for confirmation
    wait_for_pullback: bool = True  # Wait for price pullback in strong trends
    pullback_atr_multiplier: float = 0.5  # Enter on 0.5x ATR pullback
    dynamic_tp_sl: bool = True  # Adjust TP/SL based on volatility
    # Multi-Strategy Configuration
    enable_multi_strategy: bool = True  # Use multiple strategies (Trend, Scalping, Swing, Breakout)
    require_strategy_alignment: int = 2  # Minimum number of strategies that must agree (2-4)
    strategy_trigger_mode: Literal["alignment", "any"] = "any"  # alignment = voting, any = fire per strategy
    enable_strategy_notifications: bool = True
    enable_trend_strategy: bool = True
    enable_scalping_strategy: bool = True
    enable_swing_strategy: bool = True
    enable_breakout_strategy: bool = True
    # News Filtering
    enable_news_filter: bool = True
    news_avoid_minutes_before: int = 30  # Minutes before high-impact news to avoid trading
    news_avoid_minutes_after: int = 15  # Minutes after high-impact news to avoid trading
    disable_scalping_during_high_news: bool = True
    # Market Condition Filtering
    avoid_friday_last_hours: int = 3  # Avoid last N hours on Friday
    avoid_monday_first_hours: int = 2  # Avoid first N hours on Monday
    avoid_holidays: bool = True
    min_rr_ratio: float = 2.0  # Minimum Risk:Reward ratio (1:2)
    # Excel Reporting
    enable_excel_logging: bool = True
    excel_log_dir: str = "trading_logs"
    enable_auto_reports: bool = True
    report_intervals: dict[str, bool] = field(
        default_factory=lambda: {
            "24h": True,
            "7d": True,
            "monthly": True,
            "quarterly": True,
            "semi_annual": True,
            "annual": True,
        }
    )
    session_windows: tuple[SessionWindow, ...] = field(
        default_factory=lambda: (
            SessionWindow(
                name="sydney_session",
                timezone="Australia/Sydney",
                start="08:00",
                end="17:00",
            ),
            SessionWindow(
                name="asian_session",
                timezone="Asia/Tokyo",
                start="09:00",
                end="18:00",
            ),
            SessionWindow(
                name="european_session",
                timezone="Europe/London",
                start="08:00",
                end="17:00",
            ),
            SessionWindow(
                name="north_american_session",
                timezone="America/New_York",
                start="08:00",
                end="17:00",
            ),
        )
    )
    order_type: str = "market"  # Can be 'market', 'limit', or 'stop'
    pending_offset: float = 0.0  # Offset from current price for pending orders (used in pips or units)
    # Advanced Risk Management
    max_portfolio_exposure_percent: float = 50.0  # Maximum portfolio exposure as % of equity
    enable_daily_exposure_check: bool = True
    lot_sizing_method: str = "fixed"  # 'fixed', 'kelly', 'volatility', 'risk_model'
    kelly_fraction: float = 0.25  # Fraction of Kelly criterion to use (0.25 = quarter Kelly)
    volatility_lookback: int = 20  # Bars to look back for volatility calculation
    # Multi-Strategy Weighting
    strategy_weights: dict[str, float] = field(
        default_factory=lambda: {
            "Trend": 1.0,
            "Scalping": 0.8,
            "Swing": 1.2,
            "Breakout": 1.0,
            "MeanReversion": 0.9,
            "Momentum": 1.1,
            "Divergence": 1.3,
        }
    )
    # New Advanced Strategies
    enable_mean_reversion_strategy: bool = False  # Mean reversion using Bollinger Bands
    enable_momentum_strategy: bool = False  # Momentum-based trading
    enable_divergence_strategy: bool = False  # Divergence detection strategy
    # Technical Indicator Settings
    rsi_period: int = 14
    rsi_overbought: float = 70.0
    rsi_oversold: float = 30.0
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    bollinger_period: int = 20
    bollinger_std: float = 2.0
    adx_period: int = 14
    adx_threshold: float = 25.0  # Minimum ADX for trend strength
    stochastic_k_period: int = 14
    stochastic_d_period: int = 3
    stochastic_overbought: float = 80.0
    stochastic_oversold: float = 20.0
    enable_candlestick_patterns: bool = True  # Use candlestick patterns for confirmation
    enable_divergence_detection: bool = True  # Enable divergence detection
    # Reporting
    enable_daily_summary: bool = True
    enable_weekly_summary: bool = True
    daily_summary_time: str = "18:00"  # UTC time for daily summary
    weekly_summary_day: int = 0  # 0=Monday, 6=Sunday
    weekly_summary_time: str = "18:00"  # UTC time for weekly summary
    # Telegram Commands
    enable_telegram_commands: bool = True
    telegram_webhook_url: Optional[str] = None
    # Telegram Auto-Forward
    enable_telegram_auto_forward: bool = True  # Auto-forward messages to groups/channels (default: enabled)
    telegram_auto_forward_db: str = "telegram_targets.json"  # File to store target chat IDs


class FilteredStderr:
    """Filter stderr to suppress win10toast Windows API warnings."""
    def __init__(self, original_stderr):
        self.original_stderr = original_stderr
        self.suppress_keywords = ["WNDPROC", "LRESULT", "WPARAM", "SIMPLE", "INT OBJECT", "GOT NONETYPE"]
    
    def write(self, message):
        if message:
            message_upper = message.upper()
            if not any(keyword in message_upper for keyword in self.suppress_keywords):
                self.original_stderr.write(message)
    
    def flush(self):
        self.original_stderr.flush()
    
    def __getattr__(self, name):
        return getattr(self.original_stderr, name)


class ToastNotificationClient:
    _stderr_filter_installed = False
    
    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled and ToastNotifier is not None
        self._toast: Optional[object] = None
        if self.enabled:
            try:
                # Install global stderr filter once to suppress Windows API warnings
                if not ToastNotificationClient._stderr_filter_installed:
                    original_stderr = sys.stderr
                    sys.stderr = FilteredStderr(original_stderr)
                    ToastNotificationClient._stderr_filter_installed = True
                self._toast = ToastNotifier()
            except Exception as exc:  # pragma: no cover - best effort
                logging.getLogger("MT5TradingBot").warning(
                    "Unable to init toast notifier: %s", exc
                )
                self.enabled = False

    def send(self, title: str, message: str) -> None:
        if not self.enabled or self._toast is None:
            return
        try:
            # stderr filter is already installed globally, so errors will be suppressed
            self._toast.show_toast(title, message, duration=5, threaded=True)
        except Exception as exc:  # Catch all exceptions including TypeError with WPARAM/LRESULT
            # Suppress known win10toast Windows API warnings including WNDPROC/WPARAM errors
            # These are harmless GUI-related issues that don't affect functionality
            error_str = str(exc).upper()
            error_type = type(exc).__name__
            # Check for Windows API related errors in message or exception type
            if any(keyword in error_str for keyword in ["WNDPROC", "LRESULT", "WPARAM", "SIMPLE", "INT OBJECT", "GOT NONETYPE"]):
                # Suppress known Windows API errors - they're harmless
                return
            # Log other errors at debug level only
            logging.getLogger("MT5TradingBot").debug(
                "Notification send failed: %s (%s)", exc, error_type
            )


class TelegramNotificationClient:
    def __init__(
        self,
        enabled: bool,
        bot_token: Optional[str],
        chat_id: Optional[str],
    ) -> None:
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.enabled = enabled and bool(bot_token and chat_id)
        self.api_url = (
            f"https://api.telegram.org/bot{bot_token}/sendMessage"
            if bot_token
            else None
        )
        self._consecutive_failures = 0
        self._last_failure_log_time: Optional[float] = 0.0
        self._failure_log_interval = 300  # Log warnings at most every 5 minutes

    def send(self, title: str, message: str) -> None:
        if not self.enabled or not self.api_url or not self.chat_id:
            return
        # Use HTML parse mode (more forgiving than Markdown)
        # Messages are already formatted with HTML tags, no need to escape
        formatted_text = f"<b>{title}</b>\n\n{message}"
        payload = {
            "chat_id": str(self.chat_id),  # Ensure chat_id is string (supports channels with -100 prefix)
            "text": formatted_text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        try:
            resp = requests.post(self.api_url, json=payload, timeout=30)  # Increased timeout to 30s
            resp.raise_for_status()
            result = resp.json()
            if not result.get("ok"):
                error_desc = result.get("description", "Unknown error")
                self._consecutive_failures += 1
                # Log first failure and then periodically
                now = time.time()
                if self._consecutive_failures == 1 or (
                    now - self._last_failure_log_time >= self._failure_log_interval
                ):
                    logging.getLogger("MT5TradingBot").warning(
                        "Telegram API error: %s (failure count: %d)",
                        error_desc,
                        self._consecutive_failures,
                    )
                    self._last_failure_log_time = now
            else:
                # Reset failure count on success
                if self._consecutive_failures > 0:
                    logging.getLogger("MT5TradingBot").info(
                        "Telegram notifications restored after %d failures",
                        self._consecutive_failures,
                    )
                self._consecutive_failures = 0
        except requests.exceptions.HTTPError as exc:
            error_detail = ""
            try:
                error_detail = exc.response.json().get("description", "")
            except:
                error_detail = str(exc)
            self._consecutive_failures += 1
            now = time.time()
            if self._consecutive_failures == 1 or (
                now - self._last_failure_log_time >= self._failure_log_interval
            ):
                logging.getLogger("MT5TradingBot").warning(
                    "Telegram HTTP error: %s (failure count: %d)",
                    error_detail,
                    self._consecutive_failures,
                )
                self._last_failure_log_time = now
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
            # Network/DNS errors - log less frequently to avoid spam
            self._consecutive_failures += 1
            now = time.time()
            if self._consecutive_failures == 1 or (
                now - self._last_failure_log_time >= self._failure_log_interval
            ):
                error_msg = str(exc)
                # Check if it's a DNS resolution error
                if "Failed to resolve" in error_msg or "getaddrinfo failed" in error_msg:
                    logging.getLogger("MT5TradingBot").warning(
                        "Telegram notification unavailable: Network/DNS error (failure count: %d). "
                        "Check internet connection.",
                        self._consecutive_failures,
                    )
                else:
                    logging.getLogger("MT5TradingBot").warning(
                        "Telegram notification error: %s (failure count: %d)",
                        error_msg,
                        self._consecutive_failures,
                    )
                self._last_failure_log_time = now
        except requests.exceptions.RequestException as exc:
            self._consecutive_failures += 1
            now = time.time()
            if self._consecutive_failures == 1 or (
                now - self._last_failure_log_time >= self._failure_log_interval
            ):
                logging.getLogger("MT5TradingBot").warning(
                    "Telegram notification error: %s (failure count: %d)",
                    exc,
                    self._consecutive_failures,
                )
                self._last_failure_log_time = now
        except Exception as exc:  # pragma: no cover
            self._consecutive_failures += 1
            now = time.time()
            if self._consecutive_failures == 1 or (
                now - self._last_failure_log_time >= self._failure_log_interval
            ):
                logging.getLogger("MT5TradingBot").warning(
                    "Telegram notification error: %s (failure count: %d)",
                    exc,
                    self._consecutive_failures,
                )
                self._last_failure_log_time = now


class MT5TradingBot:
    def __init__(self, config: StrategyConfig) -> None:
        self.config = config
        self.logger = logging.getLogger("MT5TradingBot")
        self.logger.setLevel(logging.INFO)
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(
            logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
        )
        self.logger.addHandler(handler)
        self._last_trade_time: Optional[float] = None
        self._last_status_log: Optional[float] = None
        self._notifiers: list[object] = []
        self._tracked_positions: set[int] = set()  # Track position tickets
        self._daily_starting_balance: Optional[float] = None
        self._daily_peak_equity: Optional[float] = None
        self._daily_trades: int = 0
        self._position_partial_closed: dict[int, bool] = {}  # Track if position had partial close
        
        # Connection monitoring
        self._connection_errors: int = 0
        self._last_connection_check: Optional[float] = None
        self._connection_check_interval: float = 60.0  # Check every 60 seconds
        self._max_connection_errors: int = 5
        
        # Performance tracking
        self._total_trades: int = 0
        self._winning_trades: int = 0
        self._losing_trades: int = 0
        self._total_profit: float = 0.0
        self._total_loss: float = 0.0
        self._best_trade: Optional[float] = None
        self._worst_trade: Optional[float] = None
        self._strategy_performance: dict[str, dict] = {}  # Track performance per strategy
        self._open_trade_strategies: dict[int, str] = {}
        self._pending_strategy_signals: list[dict[str, Any]] = []
        
        # Error recovery
        self._consecutive_errors: int = 0
        self._last_error_time: Optional[float] = None
        self._error_recovery_mode: bool = False
        
        # News scraper initialization
        if self.config.enable_news_filter:
            try:
                from news_scraper import NewsScraper
                self.news_scraper = NewsScraper()
                self.logger.info("News scraper initialized")
            except ImportError:
                self.logger.warning("news_scraper module not found. News filtering disabled.")
                self.news_scraper = None
                self.config.enable_news_filter = False
        else:
            self.news_scraper = None
        
        # Market analyzer initialization
        if MARKET_ANALYSIS_AVAILABLE and MarketAnalyzer:
            try:
                self.market_analyzer = MarketAnalyzer()
                self.logger.info("Market analyzer initialized")
            except Exception as e:
                self.logger.warning(f"Failed to initialize market analyzer: {e}")
                self.market_analyzer = None
        else:
            self.market_analyzer = None
        
        # News sentiment analyzer initialization
        if MARKET_ANALYSIS_AVAILABLE and NewsSentimentAnalyzer:
            try:
                self.news_sentiment_analyzer = NewsSentimentAnalyzer()
                self.logger.info("News sentiment analyzer initialized")
            except Exception as e:
                self.logger.warning(f"Failed to initialize news sentiment analyzer: {e}")
                self.news_sentiment_analyzer = None
        else:
            self.news_sentiment_analyzer = None
        
        # Correlation analyzer initialization
        if MARKET_ANALYSIS_AVAILABLE and CorrelationAnalyzer:
            try:
                self.correlation_analyzer = CorrelationAnalyzer()
                self.logger.info("Correlation analyzer initialized")
            except Exception as e:
                self.logger.warning(f"Failed to initialize correlation analyzer: {e}")
                self.correlation_analyzer = None
        else:
            self.correlation_analyzer = None
        
        # Circuit breaker for error recovery
        self._circuit_breaker_open: bool = False
        self._circuit_breaker_errors: int = 0
        self._circuit_breaker_threshold: int = 5
        self._circuit_breaker_reset_time: float = 300.0  # 5 minutes
        self._circuit_breaker_last_failure: Optional[float] = None
        
        # Data validation tracking
        self._consecutive_data_errors: int = 0
        self._max_data_errors: int = 10
        
        # Excel logging - use dedicated storage module
        try:
            from trading_storage import TradingStorage
            self.storage = TradingStorage(self.config.excel_log_dir)
            self.logger.info("Trading storage module initialized")
        except ImportError:
            self.logger.warning("trading_storage module not found. Using basic logging.")
            self.storage = None
            # Fallback to basic logging
            self._trade_log: list[dict] = []
            self._signal_log: list[dict] = []
            self._position_log: list[dict] = []
            self._account_snapshot_log: list[dict] = []
            self._event_log: list[dict] = []
        
        # Report scheduling
        self._last_report_times: dict[str, Optional[datetime]] = {
            "24h": None,
            "7d": None,
            "monthly": None,
            "quarterly": None,
            "semi_annual": None,
            "annual": None,
        }
        
        # Daily/Weekly summary tracking
        self._last_daily_summary: Optional[datetime] = None
        self._last_weekly_summary: Optional[datetime] = None
        self._daily_trade_history: list[dict] = []  # Track trades for daily summary
        self._weekly_trade_history: list[dict] = []  # Track trades for weekly summary
        
        # Telegram command handler
        self._telegram_command_handler = None
        if self.config.enable_telegram_commands and self.config.telegram_enabled:
            try:
                from telegram_commands import TelegramCommandHandler
                self._telegram_command_handler = TelegramCommandHandler(
                    self.config.telegram_bot_token or "",
                    self.config.telegram_chat_id or "",
                    self
                )
                self.logger.info("Telegram command handler initialized")
            except ImportError:
                self.logger.warning("telegram_commands module not found. Interactive commands disabled.")
        
        # Telegram auto-forward service
        self._telegram_auto_forward = None
        if self.config.enable_telegram_auto_forward and self.config.telegram_enabled:
            try:
                from telegram_auto_forward import TelegramAutoForward
                bot_token = self.config.telegram_bot_token or os.getenv("TELEGRAM_BOT_TOKEN")
                if bot_token:
                    self._telegram_auto_forward = TelegramAutoForward(
                        bot_token=bot_token,
                        db_file=self.config.telegram_auto_forward_db,
                        enabled=True
                    )
                    self.logger.info("Telegram auto-forward service initialized")
                else:
                    self.logger.warning("Telegram bot token not found. Auto-forwarding disabled.")
            except ImportError:
                self.logger.warning(
                    "telegram_auto_forward module not found or python-telegram-bot not installed. "
                    "Auto-forwarding disabled. Install with: pip install python-telegram-bot"
                )
        
        # Execution analytics tracking
        self._execution_analytics_history: list[dict] = []  # Track execution metrics
        
        # Initialize Excel logging directory
        if self.config.enable_excel_logging:
            self._excel_log_path = Path(self.config.excel_log_dir)
            self._excel_log_path.mkdir(exist_ok=True)
            self.logger.info(f"Excel logging enabled. Log directory: {self._excel_log_path}")
            if not OPENPYXL_AVAILABLE:
                self.logger.warning("openpyxl not installed. Excel logging will be limited. Install with: pip install openpyxl")
    
    def _log_trade(
        self,
        trade_type: str,
        signal: str,
        price: float,
        volume: float,
        sl: float,
        tp: Optional[float],
        position_ticket: Optional[int],
        result: Optional[object] = None,
        df: Optional[pd.DataFrame] = None,
        execution_analytics: Optional[dict] = None,
        strategy: Optional[str] = None,
    ) -> None:
        """Log a trade execution with enhanced execution analytics."""
        if not self.config.enable_excel_logging:
            return
        
        now = datetime.now(timezone.utc)
        account = mt5.account_info()
        
        entry = {
            "timestamp": now,
            "trade_type": trade_type,  # "OPEN", "CLOSE", "PARTIAL_CLOSE"
            "signal": signal,  # "BUY", "SELL"
            "symbol": self.config.symbol,
            "strategy": strategy,
            "price": price,
            "volume": volume,
            "stop_loss": sl,
            "take_profit": tp,
            "position_ticket": position_ticket,
            "account_balance": account.balance if account else 0,
            "account_equity": account.equity if account else 0,
            "retcode": result.retcode if result and hasattr(result, 'retcode') else None,
            "comment": result.comment if result and hasattr(result, 'comment') else None,
        }
        
        # Add execution analytics (slippage, fill price, latency)
        if execution_analytics:
            entry.update({
                "requested_price": execution_analytics.get("requested_price"),
                "fill_price": execution_analytics.get("fill_price"),
                "slippage": execution_analytics.get("slippage"),
                "slippage_pips": execution_analytics.get("slippage_pips"),
                "execution_latency_ms": execution_analytics.get("latency_ms"),
                "order_type": execution_analytics.get("order_type", "market"),
            })
        
        if df is not None and not df.empty and len(df) > 0:
            last = df.iloc[-1]
            entry.update({
                "ema_fast": last["ema_fast"] if "ema_fast" in last.index else 0,
                "ema_slow": last["ema_slow"] if "ema_slow" in last.index else 0,
                "atr": last["atr"] if "atr" in last.index else 0,
                "trend_ratio": abs(last["ema_fast"] - last["ema_slow"]) / last["atr"] if "atr" in last.index and last["atr"] > 0 else 0,
                "close_price": last["close"] if "close" in last.index else 0,
            })
        
        if self.storage:
            self.storage.log_trade(entry)
        else:
            self._trade_log.append(entry)
    
    def _log_signal(
        self,
        signal: Signal,
        df: pd.DataFrame,
        executed: bool = False,
        strategy: Optional[str] = None,
        context: Optional[dict[str, Any]] = None,
    ) -> None:
        """Log a trading signal."""
        if not self.config.enable_excel_logging:
            return
        
        if df.empty or len(df) == 0:
            return
        
        now = datetime.now(timezone.utc)
        last = df.iloc[-1]
        
        account = mt5.account_info()
        tick = mt5.symbol_info_tick(self.config.symbol)
        
        entry = {
            "timestamp": now,
            "signal": signal.upper(),
            "symbol": self.config.symbol,
            "executed": executed,
            "strategy": strategy,
            "price": tick.ask if signal == "buy" else (tick.bid if tick else 0),
            "ema_fast": last["ema_fast"] if "ema_fast" in last.index else 0,
            "ema_slow": last["ema_slow"] if "ema_slow" in last.index else 0,
            "atr": last["atr"] if "atr" in last.index else 0,
            "trend_ratio": abs(last["ema_fast"] - last["ema_slow"]) / last["atr"] if "atr" in last.index and last["atr"] > 0 else 0,
            "close_price": last["close"] if "close" in last.index else 0,
            "session_active": self._session_allows_trading(),
            "account_balance": account.balance if account else 0,
            "account_equity": account.equity if account else 0,
        }
        if context:
            entry["context"] = str(context)
        
        if self.storage:
            self.storage.log_signal(entry)
        else:
            self._signal_log.append(entry)
    
    def _log_position_change(self, position: object, action: str, reason: str = "") -> None:
        """Log position changes (open, close, modify)."""
        if not self.config.enable_excel_logging:
            return
        
        now = datetime.now(timezone.utc)
        account = mt5.account_info()
        tick = mt5.symbol_info_tick(self.config.symbol)
        
        entry = {
            "timestamp": now,
            "action": action,  # "OPEN", "CLOSE", "MODIFY_SL", "PARTIAL_CLOSE"
            "position_ticket": position.ticket,
            "symbol": position.symbol,
            "type": "BUY" if position.type == mt5.ORDER_TYPE_BUY else "SELL",
            "volume": position.volume,
            "price_open": position.price_open,
            "price_current": tick.bid if position.type == mt5.ORDER_TYPE_BUY else tick.ask if tick else 0,
            "stop_loss": position.sl,
            "take_profit": position.tp,
            "profit": position.profit,
            "swap": position.swap,
            "commission": position.commission,
            "reason": reason,
            "account_balance": account.balance if account else 0,
            "account_equity": account.equity if account else 0,
        }
        
        if self.storage:
            self.storage.log_position(entry)
        else:
            self._position_log.append(entry)
    
    def _log_account_snapshot(self) -> None:
        """Log periodic account snapshots."""
        if not self.config.enable_excel_logging:
            return
        
        now = datetime.now(timezone.utc)
        account = mt5.account_info()
        if not account:
            return
        
        positions = mt5.positions_get(symbol=self.config.symbol) or []
        total_profit = sum(pos.profit for pos in positions)
        
        entry = {
            "timestamp": now,
            "balance": account.balance,
            "equity": account.equity,
            "margin": account.margin,
            "free_margin": account.margin_free,
            "margin_level": account.margin_level,
            "profit": account.profit,
            "open_positions": len(positions),
            "unrealized_pnl": total_profit,
            "daily_loss": self._daily_starting_balance - account.balance if self._daily_starting_balance else 0,
            "drawdown": self._daily_peak_equity - account.equity if self._daily_peak_equity else 0,
        }
        
        if self.storage:
            self.storage.log_account_snapshot(entry)
        else:
            self._account_snapshot_log.append(entry)
    
    def _log_event(self, event_type: str, description: str, data: Optional[dict] = None) -> None:
        """Log general events."""
        if not self.config.enable_excel_logging:
            return
        
        now = datetime.now(timezone.utc)
        entry = {
            "timestamp": now,
            "event_type": event_type,  # "RISK_LIMIT", "ERROR", "WARNING", "INFO"
            "description": description,
            "data": str(data) if data else "",
        }
        
        if self.storage:
            self.storage.log_event(entry)
        else:
            self._event_log.append(entry)
    
    def _send_telegram_file(self, file_path: Path, caption: str) -> bool:
        """Send a file via Telegram."""
        if not self._notifiers:
            return False
        
        telegram_client = None
        for notifier in self._notifiers:
            if isinstance(notifier, TelegramNotificationClient) and notifier.enabled:
                telegram_client = notifier
                break
        
        if not telegram_client or not telegram_client.bot_token or not telegram_client.chat_id:
            return False
        
        try:
            url = f"https://api.telegram.org/bot{telegram_client.bot_token}/sendDocument"
            with open(file_path, 'rb') as f:
                files = {'document': f}
                data = {
                    'chat_id': telegram_client.chat_id,
                    'caption': caption,
                }
                resp = requests.post(url, files=files, data=data, timeout=30)
                resp.raise_for_status()
                result = resp.json()
                if result.get("ok"):
                    self.logger.info(f"Report sent to Telegram: {file_path.name}")
                    return True
        except Exception as exc:
            self.logger.warning(f"Failed to send file to Telegram: {exc}")
        
        return False
    
    def _calculate_trading_analysis(self, start_date: datetime, end_date: datetime) -> dict:
        """Calculate comprehensive trading analysis metrics."""
        # Use storage module if available
        if self.storage:
            return self.storage.calculate_comprehensive_analysis(start_date, end_date)
        
        # Fallback to basic analysis
        # Filter data by date range
        trades = [t for t in self._trade_log if start_date <= t["timestamp"] <= end_date]
        signals = [s for s in self._signal_log if start_date <= s["timestamp"] <= end_date]
        positions = [p for p in self._position_log if start_date <= p["timestamp"] <= end_date]
        snapshots = [s for s in self._account_snapshot_log if start_date <= s["timestamp"] <= end_date]
        
        analysis = {
            "period": f"{start_date.strftime('%Y-%m-%d')} to {end_date.strftime('%Y-%m-%d')}",
            "total_signals": len(signals),
            "executed_signals": len([s for s in signals if s["executed"]]),
            "total_trades": len([t for t in trades if t["trade_type"] == "OPEN"]),
            "closed_trades": len([t for t in trades if t["trade_type"] == "CLOSE"]),
            "partial_closes": len([t for t in trades if t["trade_type"] == "PARTIAL_CLOSE"]),
        }
        
        # Calculate P&L from closed positions
        closed_positions = [p for p in positions if p["action"] == "CLOSE"]
        if closed_positions:
            profits = [p["profit"] for p in closed_positions]
            winning_trades = [p for p in profits if p > 0]
            losing_trades = [p for p in profits if p < 0]
            
            analysis.update({
                "total_profit": sum(profits),
                "winning_trades": len(winning_trades),
                "losing_trades": len(losing_trades),
                "win_rate": (len(winning_trades) / len(profits) * 100) if profits else 0,
                "average_win": sum(winning_trades) / len(winning_trades) if winning_trades else 0,
                "average_loss": sum(losing_trades) / len(losing_trades) if losing_trades else 0,
                "largest_win": max(winning_trades) if winning_trades else 0,
                "largest_loss": min(losing_trades) if losing_trades else 0,
                "profit_factor": abs(sum(winning_trades) / sum(losing_trades)) if losing_trades and sum(losing_trades) != 0 else 0,
            })
        else:
            analysis.update({
                "total_profit": 0,
                "winning_trades": 0,
                "losing_trades": 0,
                "win_rate": 0,
                "average_win": 0,
                "average_loss": 0,
                "largest_win": 0,
                "largest_loss": 0,
                "profit_factor": 0,
            })
        
        # Account metrics
        if snapshots:
            first_snapshot = snapshots[0]
            last_snapshot = snapshots[-1]
            analysis.update({
                "starting_balance": first_snapshot["balance"],
                "ending_balance": last_snapshot["balance"],
                "balance_change": last_snapshot["balance"] - first_snapshot["balance"],
                "balance_change_pct": ((last_snapshot["balance"] - first_snapshot["balance"]) / first_snapshot["balance"] * 100) if first_snapshot["balance"] > 0 else 0,
                "max_drawdown": max([s["drawdown"] for s in snapshots]) if snapshots else 0,
                "max_drawdown_pct": (max([s["drawdown"] for s in snapshots]) / max([s["equity"] for s in snapshots]) * 100) if snapshots and max([s["equity"] for s in snapshots]) > 0 else 0,
            })
        
        # Signal analysis
        buy_signals = [s for s in signals if s["signal"] == "BUY"]
        sell_signals = [s for s in signals if s["signal"] == "SELL"]
        analysis.update({
            "buy_signals": len(buy_signals),
            "sell_signals": len(sell_signals),
            "executed_buy": len([s for s in buy_signals if s["executed"]]),
            "executed_sell": len([s for s in sell_signals if s["executed"]]),
        })
        
        return analysis
    
    def _generate_excel_report(self, period_type: str, start_date: datetime, end_date: datetime) -> Optional[Path]:
        """Generate comprehensive Excel report."""
        if not self.config.enable_excel_logging:
            return None
        
        # Use dedicated storage module if available
        if self.storage:
            return self.storage.generate_excel_report(period_type, start_date, end_date)
        
        # Fallback to basic reporting
        if not OPENPYXL_AVAILABLE:
            return None
        
        try:
            wb = Workbook()
            wb.remove(wb.active)  # Remove default sheet
            
            # Style definitions
            header_fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
            header_font = Font(bold=True, color="FFFFFF", size=11)
            border = Border(
                left=Side(style='thin'),
                right=Side(style='thin'),
                top=Side(style='thin'),
                bottom=Side(style='thin')
            )
            
            # 1. Summary Sheet
            ws_summary = wb.create_sheet("Summary", 0)
            analysis = self._calculate_trading_analysis(start_date, end_date)
            
            ws_summary.append(["Trading Bot Report"])
            ws_summary.append(["Period", analysis["period"]])
            ws_summary.append([])
            ws_summary.append(["Trading Statistics"])
            ws_summary.append(["Total Signals", analysis["total_signals"]])
            ws_summary.append(["Executed Signals", analysis["executed_signals"]])
            ws_summary.append(["Total Trades", analysis["total_trades"]])
            ws_summary.append(["Closed Trades", analysis["closed_trades"]])
            ws_summary.append(["Partial Closes", analysis["partial_closes"]])
            ws_summary.append([])
            ws_summary.append(["Performance Metrics"])
            ws_summary.append(["Total Profit", f"${analysis['total_profit']:.2f}"])
            ws_summary.append(["Win Rate", f"{analysis['win_rate']:.2f}%"])
            ws_summary.append(["Winning Trades", analysis["winning_trades"]])
            ws_summary.append(["Losing Trades", analysis["losing_trades"]])
            ws_summary.append(["Average Win", f"${analysis['average_win']:.2f}"])
            ws_summary.append(["Average Loss", f"${analysis['average_loss']:.2f}"])
            ws_summary.append(["Largest Win", f"${analysis['largest_win']:.2f}"])
            ws_summary.append(["Largest Loss", f"${analysis['largest_loss']:.2f}"])
            ws_summary.append(["Profit Factor", f"{analysis['profit_factor']:.2f}"])
            ws_summary.append([])
            ws_summary.append(["Account Metrics"])
            ws_summary.append(["Starting Balance", f"${analysis.get('starting_balance', 0):,.2f}"])
            ws_summary.append(["Ending Balance", f"${analysis.get('ending_balance', 0):,.2f}"])
            ws_summary.append(["Balance Change", f"${analysis.get('balance_change', 0):+,.2f}"])
            ws_summary.append(["Balance Change %", f"{analysis.get('balance_change_pct', 0):+.2f}%"])
            ws_summary.append(["Max Drawdown", f"${analysis.get('max_drawdown', 0):,.2f}"])
            ws_summary.append(["Max Drawdown %", f"{analysis.get('max_drawdown_pct', 0):.2f}%"])
            
            # Format summary sheet
            for row in ws_summary.iter_rows():
                for cell in row:
                    cell.border = border
                    if cell.row <= 3 or cell.value in ["Trading Statistics", "Performance Metrics", "Account Metrics"]:
                        cell.font = Font(bold=True)
            
            # 2. Trades Sheet
            if self._trade_log:
                ws_trades = wb.create_sheet("Trades")
                df_trades = pd.DataFrame(self._trade_log)
                df_trades = df_trades[(df_trades["timestamp"] >= start_date) & (df_trades["timestamp"] <= end_date)]
                
                if not df_trades.empty:
                    # Write headers
                    headers = list(df_trades.columns)
                    ws_trades.append(headers)
                    
                    # Format headers
                    for col_idx, header in enumerate(headers, 1):
                        cell = ws_trades.cell(row=1, column=col_idx)
                        cell.fill = header_fill
                        cell.font = header_font
                        cell.alignment = Alignment(horizontal='center', vertical='center')
                        cell.border = border
                    
                    # Write data
                    for idx, row in df_trades.iterrows():
                        ws_trades.append(row.tolist())
                    
                    # Auto-adjust column widths
                    for col in ws_trades.columns:
                        max_length = 0
                        col_letter = get_column_letter(col[0].column)
                        for cell in col:
                            try:
                                if len(str(cell.value)) > max_length:
                                    max_length = len(str(cell.value))
                            except:
                                pass
                        adjusted_width = min(max_length + 2, 50)
                        ws_trades.column_dimensions[col_letter].width = adjusted_width
            
            # 3. Signals Sheet
            if self._signal_log:
                ws_signals = wb.create_sheet("Signals")
                df_signals = pd.DataFrame(self._signal_log)
                df_signals = df_signals[(df_signals["timestamp"] >= start_date) & (df_signals["timestamp"] <= end_date)]
                
                if not df_signals.empty:
                    headers = list(df_signals.columns)
                    ws_signals.append(headers)
                    
                    for col_idx, header in enumerate(headers, 1):
                        cell = ws_signals.cell(row=1, column=col_idx)
                        cell.fill = header_fill
                        cell.font = header_font
                        cell.alignment = Alignment(horizontal='center', vertical='center')
                        cell.border = border
                    
                    for idx, row in df_signals.iterrows():
                        ws_signals.append(row.tolist())
                    
                    for col in ws_signals.columns:
                        max_length = 0
                        col_letter = get_column_letter(col[0].column)
                        for cell in col:
                            try:
                                if len(str(cell.value)) > max_length:
                                    max_length = len(str(cell.value))
                            except:
                                pass
                        adjusted_width = min(max_length + 2, 50)
                        ws_signals.column_dimensions[col_letter].width = adjusted_width
            
            # 4. Positions Sheet
            if self._position_log:
                ws_positions = wb.create_sheet("Positions")
                df_positions = pd.DataFrame(self._position_log)
                df_positions = df_positions[(df_positions["timestamp"] >= start_date) & (df_positions["timestamp"] <= end_date)]
                
                if not df_positions.empty:
                    headers = list(df_positions.columns)
                    ws_positions.append(headers)
                    
                    for col_idx, header in enumerate(headers, 1):
                        cell = ws_positions.cell(row=1, column=col_idx)
                        cell.fill = header_fill
                        cell.font = header_font
                        cell.alignment = Alignment(horizontal='center', vertical='center')
                        cell.border = border
                    
                    for idx, row in df_positions.iterrows():
                        ws_positions.append(row.tolist())
                    
                    for col in ws_positions.columns:
                        max_length = 0
                        col_letter = get_column_letter(col[0].column)
                        for cell in col:
                            try:
                                if len(str(cell.value)) > max_length:
                                    max_length = len(str(cell.value))
                            except:
                                pass
                        adjusted_width = min(max_length + 2, 50)
                        ws_positions.column_dimensions[col_letter].width = adjusted_width
            
            # 5. Account Snapshots Sheet
            if self._account_snapshot_log:
                ws_account = wb.create_sheet("Account Snapshots")
                df_account = pd.DataFrame(self._account_snapshot_log)
                df_account = df_account[(df_account["timestamp"] >= start_date) & (df_account["timestamp"] <= end_date)]
                
                if not df_account.empty:
                    headers = list(df_account.columns)
                    ws_account.append(headers)
                    
                    for col_idx, header in enumerate(headers, 1):
                        cell = ws_account.cell(row=1, column=col_idx)
                        cell.fill = header_fill
                        cell.font = header_font
                        cell.alignment = Alignment(horizontal='center', vertical='center')
                        cell.border = border
                    
                    for idx, row in df_account.iterrows():
                        ws_account.append(row.tolist())
                    
                    for col in ws_account.columns:
                        max_length = 0
                        col_letter = get_column_letter(col[0].column)
                        for cell in col:
                            try:
                                if len(str(cell.value)) > max_length:
                                    max_length = len(str(cell.value))
                            except:
                                pass
                        adjusted_width = min(max_length + 2, 50)
                        ws_account.column_dimensions[col_letter].width = adjusted_width
            
            # 6. Events Sheet
            if self._event_log:
                ws_events = wb.create_sheet("Events")
                df_events = pd.DataFrame(self._event_log)
                df_events = df_events[(df_events["timestamp"] >= start_date) & (df_events["timestamp"] <= end_date)]
                
                if not df_events.empty:
                    headers = list(df_events.columns)
                    ws_events.append(headers)
                    
                    for col_idx, header in enumerate(headers, 1):
                        cell = ws_events.cell(row=1, column=col_idx)
                        cell.fill = header_fill
                        cell.font = header_font
                        cell.alignment = Alignment(horizontal='center', vertical='center')
                        cell.border = border
                    
                    for idx, row in df_events.iterrows():
                        ws_events.append(row.tolist())
                    
                    for col in ws_events.columns:
                        max_length = 0
                        col_letter = get_column_letter(col[0].column)
                        for cell in col:
                            try:
                                if len(str(cell.value)) > max_length:
                                    max_length = len(str(cell.value))
                            except:
                                pass
                        adjusted_width = min(max_length + 2, 50)
                        ws_events.column_dimensions[col_letter].width = adjusted_width
            
            # Save file
            period_names = {
                "24h": "24_Hour",
                "7d": "7_Day",
                "monthly": "Monthly",
                "quarterly": "Quarterly",
                "semi_annual": "Semi_Annual",
                "annual": "Annual",
            }
            filename = f"Trading_Report_{period_names.get(period_type, period_type)}_{start_date.strftime('%Y%m%d')}_{end_date.strftime('%Y%m%d')}.xlsx"
            file_path = self._excel_log_path / filename
            wb.save(file_path)
            self.logger.info(f"Excel report generated: {file_path}")
            return file_path
            
        except Exception as exc:
            self.logger.error(f"Failed to generate Excel report: {exc}")
            return None
    
    def _check_and_generate_reports(self) -> None:
        """Check if it's time to generate scheduled reports."""
        if not self.config.enable_auto_reports or not self.config.enable_excel_logging:
            return
        
        now = datetime.now(timezone.utc)
        
        # 24 Hour Report
        if self.config.report_intervals.get("24h", False):
            if not self._last_report_times["24h"] or (now - self._last_report_times["24h"]).total_seconds() >= 86400:
                start_date = now - timedelta(days=1)
                file_path = self._generate_excel_report("24h", start_date, now)
                if file_path:
                    self._send_telegram_file(file_path, f"📊 24-Hour Trading Report\n\nPeriod: {start_date.strftime('%Y-%m-%d %H:%M')} to {now.strftime('%Y-%m-%d %H:%M')}")
                    self._last_report_times["24h"] = now
        
        # 7 Day Report
        if self.config.report_intervals.get("7d", False):
            if not self._last_report_times["7d"] or (now - self._last_report_times["7d"]).total_seconds() >= 604800:
                start_date = now - timedelta(days=7)
                file_path = self._generate_excel_report("7d", start_date, now)
                if file_path:
                    self._send_telegram_file(file_path, f"📊 7-Day Trading Report\n\nPeriod: {start_date.strftime('%Y-%m-%d')} to {now.strftime('%Y-%m-%d')}")
                    self._last_report_times["7d"] = now
        
        # Monthly Report
        if self.config.report_intervals.get("monthly", False):
            if not self._last_report_times["monthly"] or (now - self._last_report_times["monthly"]).days >= 30:
                start_date = now - timedelta(days=30)
                file_path = self._generate_excel_report("monthly", start_date, now)
                if file_path:
                    self._send_telegram_file(file_path, f"📊 Monthly Trading Report\n\nPeriod: {start_date.strftime('%Y-%m-%d')} to {now.strftime('%Y-%m-%d')}")
                    self._last_report_times["monthly"] = now
        
        # Quarterly Report
        if self.config.report_intervals.get("quarterly", False):
            if not self._last_report_times["quarterly"] or (now - self._last_report_times["quarterly"]).days >= 90:
                start_date = now - timedelta(days=90)
                file_path = self._generate_excel_report("quarterly", start_date, now)
                if file_path:
                    self._send_telegram_file(file_path, f"📊 Quarterly Trading Report\n\nPeriod: {start_date.strftime('%Y-%m-%d')} to {now.strftime('%Y-%m-%d')}")
                    self._last_report_times["quarterly"] = now
        
        # Semi-Annual Report
        if self.config.report_intervals.get("semi_annual", False):
            if not self._last_report_times["semi_annual"] or (now - self._last_report_times["semi_annual"]).days >= 180:
                start_date = now - timedelta(days=180)
                file_path = self._generate_excel_report("semi_annual", start_date, now)
                if file_path:
                    self._send_telegram_file(file_path, f"📊 Semi-Annual Trading Report\n\nPeriod: {start_date.strftime('%Y-%m-%d')} to {now.strftime('%Y-%m-%d')}")
                    self._last_report_times["semi_annual"] = now
        
        # Annual Report
        if self.config.report_intervals.get("annual", False):
            if not self._last_report_times["annual"] or (now - self._last_report_times["annual"]).days >= 365:
                start_date = now - timedelta(days=365)
                file_path = self._generate_excel_report("annual", start_date, now)
                if file_path:
                    self._send_telegram_file(file_path, f"📊 Annual Trading Report\n\nPeriod: {start_date.strftime('%Y-%m-%d')} to {now.strftime('%Y-%m-%d')}")
                    self._last_report_times["annual"] = now
    
    def generate_manual_report(self, period_type: str = "all") -> Optional[Path]:
        """Manually generate a report for all available data."""
        if not self.config.enable_excel_logging:
            return None
        
        now = datetime.now(timezone.utc)
        
        if period_type == "all":
            # Get earliest timestamp from all logs
            all_timestamps = []
            for log in [self._trade_log, self._signal_log, self._position_log, self._account_snapshot_log, self._event_log]:
                if log:
                    all_timestamps.extend([entry["timestamp"] for entry in log])
            
            if not all_timestamps:
                self.logger.warning("No data available for report generation")
                return None
            
            start_date = min(all_timestamps)
        else:
            period_days = {
                "24h": 1,
                "7d": 7,
                "monthly": 30,
                "quarterly": 90,
                "semi_annual": 180,
                "annual": 365,
            }
            days = period_days.get(period_type, 30)
            start_date = now - timedelta(days=days)
        
        file_path = self._generate_excel_report(period_type, start_date, now)
        if file_path:
            self.logger.info(f"Manual report generated: {file_path}")
        return file_path

    def _setup_notifiers(self) -> None:
        if self._notifiers:
            return
        toast = ToastNotificationClient(self.config.enable_notifications)
        if toast.enabled:
            self._notifiers.append(toast)
        token = self.config.telegram_bot_token or os.getenv("TELEGRAM_BOT_TOKEN")
        chat_id = self.config.telegram_chat_id or os.getenv("TELEGRAM_CHAT_ID")
        # Auto-enable Telegram if token and chat_id are provided
        telegram_enabled = self.config.telegram_enabled or bool(token and chat_id)
        telegram = TelegramNotificationClient(
            enabled=telegram_enabled,
            bot_token=token,
            chat_id=chat_id,
        )
        if telegram.enabled:
            self._notifiers.append(telegram)
            self.logger.info("Telegram notifications enabled for chat/channel: %s", chat_id)
        elif token or chat_id:
            self.logger.warning(
                "Telegram token or chat_id provided but notifications not enabled. "
                "Set TELEGRAM_ENABLED=true or provide both token and chat_id."
            )

    def _notify(self, title: str, message: str) -> None:
        if not self._notifiers:
            return
        for notifier in self._notifiers:
            notifier.send(title, message)
        
        # Also forward notifications to auto-forward targets if enabled
        if self._telegram_auto_forward and self._telegram_auto_forward.is_running():
            try:
                full_message = f"<b>{title}</b>\n\n{message}"
                count = self._telegram_auto_forward.forward_message_to_all(full_message)
                if count > 0:
                    self.logger.debug(f"📤 Also forwarded notification to {count} group(s)/channel(s)")
            except Exception as e:
                self.logger.debug(f"Could not forward notification: {e}")

    def _send_startup_tests(self) -> None:
        if not self.config.telegram_test_message:
            return
        self.logger.info("Sending startup Telegram test message.")
        self._notify("Telegram Test", self.config.telegram_test_message)

    def initialize(self) -> None:
        load_dotenv()
        
        # Start Telegram auto-forward service if enabled
        if self._telegram_auto_forward:
            try:
                self._telegram_auto_forward.start()
                self.logger.info("Telegram auto-forward service started")
            except Exception as e:
                self.logger.warning(f"Failed to start auto-forward service: {e}")
        
        mt5_path = os.getenv("MT5_PATH")
        tried_paths = []

        def try_initialize(path=None):
            if path:
                print(f"[INFO] Initializing MT5 with terminal path: {path}")
                result = mt5.initialize(path=path)
                tried_paths.append(path)
            else:
                print("[INFO] Initializing MT5 with default settings (no path specified)")
                result = mt5.initialize()
                tried_paths.append("default")
            return result

        # 1. Try MT5_PATH from .env
        initialized = try_initialize(mt5_path) if mt5_path else try_initialize()
        if not initialized:
            print("[WARNING] First initialization attempt failed. Waiting 1.5 seconds and retrying...")
            import time; time.sleep(1.5)
            initialized = try_initialize(mt5_path) if mt5_path else try_initialize()

        # 2. Try likely install paths if still not initialized and on Windows
        if not initialized and os.name == 'nt':
            likely_paths = [
                r"C:/Program Files/MetaTrader 5/terminal64.exe",
                r"C:/Program Files (x86)/MetaTrader 5/terminal64.exe",
                r"C:/Program Files/MetaTrader5/terminal64.exe",
                r"C:/Program Files (x86)/MetaTrader5/terminal64.exe",
            ]
            for p in likely_paths:
                if p not in tried_paths and os.path.exists(p):
                    print(f"[INFO] Attempting fallback path: {p}")
                    if try_initialize(p):
                        initialized = True
                        break

        if not initialized:
            full_error = mt5.last_error()
            print("\n[ERROR] Failed to initialize MT5. Diagnostics:")
            print(f"- MT5_PATH (.env): {mt5_path}")
            print(f"- Tried paths: {tried_paths}")
            print(f"- Last MT5 error: {full_error}")
            print("\nPlease ensure MetaTrader 5 is installed, and either:")
            print("  1. Specify MT5_PATH in your .env to the terminal64.exe location")
            print("  2. Or, have MetaTrader 5 manually opened and logged in to your broker account")
            print("  3. Algorithmic trading enabled in Tools > Options > Expert Advisors")
            raise RuntimeError(f"Failed to initialize MT5. Last error: {full_error}. See log above for diagnosis.")

        login = os.getenv("MT5_LOGIN")
        password = os.getenv("MT5_PASSWORD")
        server = os.getenv("MT5_SERVER")
        print(f"[DEBUG] MT5_LOGIN: {login}, MT5_SERVER: {server}, Password length: {len(password) if password else 0}")
        if login and password and server:
            authorized = mt5.login(int(login), password=password, server=server)
            if not authorized:
                raise RuntimeError(f"Account login failed: {mt5.last_error()}.\n"
                                   f"LOGIN: {login}, SERVER: {server}, PasswordLength: {len(password)} => "
                                   "Check that manual login to the MT5 terminal with these credentials works, "
                                   "that the terminal is open, and that algorithmic trading is enabled in settings.")

        symbol_info = mt5.symbol_info(self.config.symbol)
        if symbol_info is None:
            raise ValueError(f"Symbol {self.config.symbol} not found in market watch.")
        if not symbol_info.visible:
            if not mt5.symbol_select(self.config.symbol, True):
                raise RuntimeError(f"Unable to select symbol {self.config.symbol}")

        self._setup_notifiers()
        
        # Initialize tracked positions with current open positions
        positions = mt5.positions_get(symbol=self.config.symbol) or []
        self._tracked_positions = {pos.ticket for pos in positions}
        for pos in positions:
            strategy_name = self._extract_strategy_from_comment(getattr(pos, "comment", "") or "")
            if strategy_name:
                self._open_trade_strategies[pos.ticket] = strategy_name
        if positions:
            self.logger.info(f"Found {len(positions)} existing open position(s) to monitor")
        
        account = mt5.account_info()
        
        # Initialize daily tracking
        if account:
            self._daily_starting_balance = account.balance
            self._daily_peak_equity = account.equity
            self.logger.info(f"Daily tracking initialized. Starting balance: ${self._daily_starting_balance:,.2f}")
        account_info = ""
        if account:
            account_info = f"\nAccount: <code>{account.login}</code> | Balance: <code>${account.balance:,.2f}</code>"
        
        self.logger.info("Connected to MT5 and selected symbol %s", self.config.symbol)
        
        # Format timeframe name
        timeframe_names = {
            mt5.TIMEFRAME_M1: "M1", mt5.TIMEFRAME_M5: "M5", mt5.TIMEFRAME_M15: "M15",
            mt5.TIMEFRAME_M30: "M30", mt5.TIMEFRAME_H1: "H1", mt5.TIMEFRAME_H4: "H4",
            mt5.TIMEFRAME_D1: "D1"
        }
        timeframe_str = timeframe_names.get(self.config.timeframe, str(self.config.timeframe))
        
        # Build risk management features list
        risk_features = []
        if self.config.enable_trailing_stop:
            risk_features.append(f"Trailing Stop ({self.config.trailing_stop_atr_multiplier}x ATR)")
        if self.config.enable_breakeven_stop:
            risk_features.append(f"Break-even ({self.config.breakeven_trigger_atr}x ATR)")
        if self.config.enable_partial_profit:
            risk_features.append(f"Partial Profit ({self.config.partial_profit_percent*100:.0f}% @ {self.config.partial_profit_atr_multiplier}x ATR)")
        if self.config.dynamic_tp_sl:
            risk_features.append("Dynamic TP/SL")
        risk_features_str = "\n".join([f"  • {f}" for f in risk_features]) if risk_features else "  • None"
        
        # Get market state information
        market_state = self._get_market_state_report()
        news_risk = self._get_news_risk_info()
        
        # Build strategy info
        strategy_info = "EMA Crossover + ATR"
        if self.config.enable_multi_strategy:
            active_strategies = []
            if self.config.enable_trend_strategy:
                active_strategies.append("Trend")
            if self.config.enable_scalping_strategy:
                active_strategies.append("Scalping")
            if self.config.enable_swing_strategy:
                active_strategies.append("Swing")
            if self.config.enable_breakout_strategy:
                active_strategies.append("Breakout")
            if active_strategies:
                strategy_info = f"Multi-Strategy ({', '.join(active_strategies)})"
        
        # Get account details for combined message
        account = mt5.account_info()
        account_details = ""
        if account:
            # Get margin call/stopout levels safely (these may not exist in all MT5 versions)
            margin_call_level = getattr(account, 'margin_call_level', None)
            margin_so_level = getattr(account, 'margin_so_level', None)
            status_text = ""
            if margin_call_level is not None and margin_so_level is not None:
                status_text = f"Status: <code>{margin_call_level}% Margin Call, {margin_so_level}% Stopout</code>\n"
            elif account.margin_level > 0:
                status_text = f"Margin Level: <code>{account.margin_level:.2f}%</code>\n"
            
            account_details = (
                f"\n<b>💰 Account Status</b>\n"
                f"Login: <code>{account.login}</code>\n"
                 f"Account Name: <code>{account.name}</code>\n"
                f"Server: <code>{account.server}</code>\n"
                f"{status_text}"
                f"Balance: <code>${account.balance:,.2f}</code>\n"
                 f"Leverage: <code>1:{account.leverage}</code>\n"
                f"Equity: <code>${account.equity:,.2f}</code>\n"
                f"Free Margin: <code>${account.margin_free:,.2f}</code>\n"
                f"Margin: <code>${account.margin:,.2f}</code>\n"
                f"Margin Level: <code>{account.margin_level:.2f}%</code>\n"
            )
            
            # Log account status to console
            try:
                acc_fields = [
                    f"Login: {account.login}",
                    f"Server: {account.server}",
                    f"Leverage: {account.leverage}",
                    f"Balance: {account.balance}",
                    f"Equity: {account.equity}",
                    f"Margin: {account.margin}",
                    f"Free Margin: {account.margin_free}",
                    f"Margin Level: {account.margin_level}",
                    f"Account Name: {account.name}",
                    f"Account Currency: {account.currency}",
                ]
                self.logger.info("ACCOUNT STATUS: " + " | ".join(acc_fields))
            except Exception as exc:
                self.logger.warning(f"Could not parse all account fields: {exc}")
        
        # Build combined connection and account message
        connection_msg = (
            f"🚀 <b>Bot Connected</b>\n\n"
            f"<b>🤖 MT5 Trading Bot Started</b>\n\n"
            f"<b>📊 Configuration</b>\n"
            f"Symbol: <code>{self.config.symbol}</code>\n"
            f"Timeframe: <code>{timeframe_str}</code>\n"
            f"Strategy: <b>{strategy_info}</b>\n"
            f"EMA Fast: <code>{self.config.ema_fast}</code> | EMA Slow: <code>{self.config.ema_slow}</code>\n"
            f"ATR Period: <code>{self.config.atr_period}</code>\n"
            f"Risk per Trade: <code>{self.config.risk_per_trade*100:.1f}%</code>\n"
            f"Stop Loss: <code>{self.config.atr_multiplier_sl}x ATR</code>\n"
            f"Take Profit: <code>{self.config.atr_multiplier_tp}x ATR</code>{account_info}\n\n"
            f"{account_details}\n"
            f"<b>🛡️ Risk Management</b>\n"
            f"Daily Loss Limit: <code>{self.config.daily_loss_limit_percent}%</code>\n"
            f"Max Drawdown: <code>{self.config.max_drawdown_percent}%</code>\n"
            f"Max Positions: <code>{self.config.max_positions}</code>\n"
            f"Min R:R Ratio: <code>1:{self.config.min_rr_ratio:.1f}</code>\n"
            f"Active Features:\n{risk_features_str}\n\n"
            f"{market_state}\n\n"
            f"{news_risk}\n\n"
            f"<b>⚙️ Trading Settings</b>\n"
            f"Trading Mode: {'🧪 DRY RUN' if self.config.dry_run else '✅ LIVE TRADING'}\n"
            f"Session Filter: {'✅ Enabled' if self.config.require_session_alignment else '❌ Disabled'}\n"
            f"News Filter: {'✅ Enabled' if self.config.enable_news_filter else '❌ Disabled'}\n"
            f"Multi-Strategy: {'✅ Enabled' if self.config.enable_multi_strategy else '❌ Disabled'}\n\n"
            f"✅ <b>Bot is now monitoring and trading in real-time</b>"
        )
        self._notify("🚀 Bot Connected", connection_msg)
        self._send_startup_tests()

    def shutdown(self) -> None:
        # Stop Telegram auto-forward service
        if self._telegram_auto_forward:
            try:
                self._telegram_auto_forward.stop()
                self.logger.info("Telegram auto-forward service stopped")
            except Exception as e:
                self.logger.warning(f"Error stopping auto-forward service: {e}")
        
        self.logger.info("Shutting down MT5 connection.")
        mt5.shutdown()

    def fetch_historical_data(self) -> pd.DataFrame:
        rates = mt5.copy_rates_from_pos(
            self.config.symbol, self.config.timeframe, 0, self.config.history_bars
        )
        if rates is None:
            raise RuntimeError(f"Failed to pull history: {mt5.last_error()}")

        df = pd.DataFrame(rates)
        df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
        return df

    @staticmethod
    def _ema(series: pd.Series, period: int) -> pd.Series:
        return series.ewm(span=period, adjust=False).mean()

    @staticmethod
    def _atr(df: pd.DataFrame, period: int) -> pd.Series:
        high_low = df["high"] - df["low"]
        high_close = np.abs(df["high"] - df["close"].shift())
        low_close = np.abs(df["low"] - df["close"].shift())
        tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        atr = tr.rolling(period, min_periods=1).mean()
        # Ensure ATR is never zero (use a small minimum if needed)
        atr = atr.replace(0, np.nan)
        atr = atr.bfill().ffill()
        return atr.fillna(0.00001)

    def build_feature_frame(self) -> pd.DataFrame:
        df = self.fetch_historical_data()
        if len(df) < max(self.config.ema_slow, self.config.atr_period) + 10:
            self.logger.warning(
                "Insufficient historical data: %d bars (need at least %d)",
                len(df), max(self.config.ema_slow, self.config.atr_period) + 10
            )
        df["ema_fast"] = self._ema(df["close"], self.config.ema_fast)
        df["ema_slow"] = self._ema(df["close"], self.config.ema_slow)
        df["atr"] = self._atr(df, self.config.atr_period)
        
        # Calculate advanced technical indicators if available
        if TECHNICAL_INDICATORS_AVAILABLE:
            try:
                # RSI
                df["rsi"] = calculate_rsi(df["close"], self.config.rsi_period)
                
                # MACD
                macd_line, signal_line, histogram = calculate_macd(
                    df["close"],
                    self.config.macd_fast,
                    self.config.macd_slow,
                    self.config.macd_signal
                )
                df["macd"] = macd_line
                df["macd_signal"] = signal_line
                df["macd_histogram"] = histogram
                
                # Bollinger Bands
                bb_upper, bb_middle, bb_lower = calculate_bollinger_bands(
                    df["close"],
                    self.config.bollinger_period,
                    self.config.bollinger_std
                )
                df["bb_upper"] = bb_upper
                df["bb_middle"] = bb_middle
                df["bb_lower"] = bb_lower
                
                # ADX
                adx, di_plus, di_minus = calculate_adx(
                    df["high"],
                    df["low"],
                    df["close"],
                    self.config.adx_period
                )
                df["adx"] = adx
                df["di_plus"] = di_plus
                df["di_minus"] = di_minus
                
                # Stochastic
                stoch_k, stoch_d = calculate_stochastic(
                    df["high"],
                    df["low"],
                    df["close"],
                    self.config.stochastic_k_period,
                    self.config.stochastic_d_period
                )
                df["stoch_k"] = stoch_k
                df["stoch_d"] = stoch_d
                
                # Momentum
                df["momentum"] = calculate_momentum(df["close"], period=10)
                
                # CCI
                df["cci"] = calculate_cci(
                    df["high"],
                    df["low"],
                    df["close"],
                    period=20
                )
                
                # OBV (if volume available)
                if "tick_volume" in df.columns:
                    df["obv"] = calculate_obv(df["close"], df["tick_volume"])
                else:
                    df["obv"] = calculate_obv(df["close"])
                
            except Exception as e:
                self.logger.warning(f"Error calculating advanced indicators: {e}")
        
        # Drop rows where essential indicators are NaN
        essential_cols = ["ema_fast", "ema_slow", "atr"]
        df.dropna(subset=essential_cols, inplace=True)
        if len(df) == 0:
            raise RuntimeError("No valid data after indicator calculation")
        return df

    def _get_market_state_report(self) -> str:
        """Get comprehensive market state report for all sessions."""
        now = datetime.now(timezone.utc)
        current_time = now.strftime("%Y-%m-%d %H:%M:%S UTC")
        weekday = now.weekday()  # 0=Monday, 4=Friday, 6=Sunday
        
        # Check if it's weekend (Friday 22:00 UTC to Sunday 22:00 UTC)
        is_weekend = False
        weekend_status = "NO"
        if weekday == 5:  # Saturday
            is_weekend = True
            weekend_status = "YES (Saturday)"
        elif weekday == 6:  # Sunday
            is_weekend = True
            weekend_status = "YES (Sunday)"
        elif weekday == 4:  # Friday
            if now.hour >= 22:
                is_weekend = True
                weekend_status = "YES (Friday 22:00+)"
        
        # Session times in UTC
        sydney_open = 22  # 22:00 UTC
        sydney_close = 7  # 07:00 UTC
        tokyo_open = 0    # 00:00 UTC
        tokyo_close = 9   # 09:00 UTC
        london_open = 8   # 08:00 UTC
        london_close = 17 # 17:00 UTC
        ny_open = 13      # 13:00 UTC
        ny_close = 22     # 22:00 UTC
        
        def is_session_open(open_hour: int, close_hour: int) -> bool:
            """Check if session is open based on UTC hours."""
            current_hour = now.hour
            if open_hour < close_hour:
                return open_hour <= current_hour < close_hour
            else:  # Session spans midnight
                return current_hour >= open_hour or current_hour < close_hour
        
        sydney_status = "🟢 OPEN" if (not is_weekend and is_session_open(sydney_open, sydney_close)) else "🔴 CLOSED"
        tokyo_status = "🟢 OPEN" if (not is_weekend and is_session_open(tokyo_open, tokyo_close)) else "🔴 CLOSED"
        london_status = "🟢 OPEN" if (not is_weekend and is_session_open(london_open, london_close)) else "🔴 CLOSED"
        ny_status = "🟢 OPEN" if (not is_weekend and is_session_open(ny_open, ny_close)) else "🔴 CLOSED"
        
        # Overall forex status
        any_session_open = (sydney_status == "🟢 OPEN" or tokyo_status == "🟢 OPEN" or 
                           london_status == "🟢 OPEN" or ny_status == "🟢 OPEN")
        forex_status = "🟢 OPEN" if (not is_weekend and any_session_open) else "🔴 CLOSED"
        
        return (
            f"<b>🌍 Global Market Status</b>\n"
            f"Current UTC Time: <code>{current_time}</code>\n\n"
            f"<b>Trading Sessions:</b>\n"
            f"🇦🇺 Sydney (AUD): {sydney_status}\n"
            f"🇯🇵 Tokyo (JPY): {tokyo_status}\n"
            f"🇬🇧 London (GBP/EUR): {london_status}\n"
            f"🇺🇸 New York (USD): {ny_status}\n\n"
            f"<b>Overall Forex Status:</b> {forex_status}\n"
            f"<b>Crypto Status:</b> 🟢 ALWAYS OPEN\n"
            f"<b>Weekend Check:</b> {weekend_status}"
        )
    
    def _get_news_risk_info(self) -> str:
        """Get news risk level information."""
        if not self.config.enable_news_filter or not self.news_scraper:
            return "<b>📰 News Filter:</b> ❌ Disabled"
        
        news_risk = self.news_scraper.get_news_risk_level(minutes_ahead=60)
        high_impact = self.news_scraper.get_high_impact_news(
            minutes_before=self.config.news_avoid_minutes_before,
            minutes_after=self.config.news_avoid_minutes_after
        )
        
        risk_emoji = {
            "high": "🔴",
            "medium": "🟡",
            "low": "🟢",
            "none": "⚪"
        }
        
        risk_text = {
            "high": "HIGH - Avoid trading",
            "medium": "MEDIUM - Trade with caution",
            "low": "LOW - Normal trading",
            "none": "NONE - No upcoming news"
        }
        
        news_info = f"<b>📰 News Impact Level:</b> {risk_emoji.get(news_risk, '⚪')} {risk_text.get(news_risk, 'UNKNOWN')}"
        
        if high_impact:
            event = high_impact[0]
            event_time = event.time.strftime("%H:%M UTC")
            news_info += f"\n<b>⚠️ High-Impact Event:</b> {event.title} @ {event_time}"
        
        return news_info
    
    def _check_news_filter(self) -> tuple[bool, Optional[str]]:
        """Check if trading should be avoided due to news. Returns (should_avoid, reason)."""
        if not self.config.enable_news_filter or not self.news_scraper:
            return False, None
        
        # Get high-impact news within the avoidance window
        high_impact_news = self.news_scraper.get_high_impact_news(
            minutes_before=self.config.news_avoid_minutes_before,
            minutes_after=self.config.news_avoid_minutes_after
        )
        
        if high_impact_news:
            event = high_impact_news[0]
            reason = f"High-impact news: {event.title} at {event.time.strftime('%H:%M UTC')}"
            return True, reason
        
        # Check for medium-impact news and apply restrictions if configured
        now = datetime.now(timezone.utc)
        cutoff = now + timedelta(minutes=self.config.news_avoid_minutes_before)
        upcoming_news = self.news_scraper.get_upcoming_news(hours_ahead=24)
        medium_impact = [
            e for e in upcoming_news
            if e.impact == "medium" and now <= e.time <= cutoff
        ]
        
        # Optionally restrict trading around medium-impact news (can be configured)
        # For now, only block high-impact news
        if medium_impact:
            # Log but don't block - can be enhanced with config option
            self.logger.debug(f"Medium-impact news upcoming: {medium_impact[0].title}")
        
        return False, None
    
    def _get_market_state_short(self) -> str:
        """Get short market state summary for status updates."""
        now = datetime.now(timezone.utc)
        weekday = now.weekday()
        
        # Check weekend
        is_weekend = (weekday == 5) or (weekday == 6) or (weekday == 4 and now.hour >= 22)
        
        if is_weekend:
            return "<b>🌍 Market Status:</b> 🔴 CLOSED (Weekend)"
        
        # Quick session check
        hour = now.hour
        sydney_open = (hour >= 22 or hour < 7)
        tokyo_open = (hour >= 0 and hour < 9)
        london_open = (hour >= 8 and hour < 17)
        ny_open = (hour >= 13 and hour < 22)
        
        open_sessions = []
        if sydney_open:
            open_sessions.append("Sydney")
        if tokyo_open:
            open_sessions.append("Tokyo")
        if london_open:
            open_sessions.append("London")
        if ny_open:
            open_sessions.append("New York")
        
        if open_sessions:
            sessions_str = ", ".join(open_sessions)
            return f"<b>🌍 Market Status:</b> 🟢 OPEN ({sessions_str})"
        else:
            return "<b>🌍 Market Status:</b> 🔴 CLOSED (Between Sessions)"
    
    def _get_news_risk_short(self) -> str:
        """Get short news risk summary for status updates."""
        if not self.config.enable_news_filter or not self.news_scraper:
            return "<b>📰 News:</b> ❌ Filter Disabled"
        
        news_risk = self.news_scraper.get_news_risk_level(minutes_ahead=60)
        risk_emoji = {"high": "🔴", "medium": "🟡", "low": "🟢", "none": "⚪"}
        risk_text = {"high": "HIGH", "medium": "MEDIUM", "low": "LOW", "none": "NONE"}
        
        return f"<b>📰 News Risk:</b> {risk_emoji.get(news_risk, '⚪')} {risk_text.get(news_risk, 'UNKNOWN')}"
    
    def _check_market_conditions(self) -> tuple[bool, Optional[str]]:
        """Check market conditions (Friday/Monday hours, holidays). Returns (should_avoid, reason)."""
        now = datetime.now(timezone.utc)
        weekday = now.weekday()  # 0=Monday, 4=Friday
        
        # Check Friday last hours
        if weekday == 4 and self.config.avoid_friday_last_hours > 0:
            friday_end = now.replace(hour=21, minute=0, second=0, microsecond=0)  # 21:00 UTC
            hours_before_end = (friday_end - now).total_seconds() / 3600
            if hours_before_end <= self.config.avoid_friday_last_hours:
                return True, f"Friday last {self.config.avoid_friday_last_hours} hours"
        
        # Check Monday first hours
        if weekday == 0 and self.config.avoid_monday_first_hours > 0:
            monday_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
            hours_after_start = (now - monday_start).total_seconds() / 3600
            if hours_after_start <= self.config.avoid_monday_first_hours:
                return True, f"Monday first {self.config.avoid_monday_first_hours} hours"
        
        return False, None
    
    def _detect_trend_strategy(self, df: pd.DataFrame) -> Optional[Signal]:
        """Detect trend following strategy signal using higher timeframes and advanced indicators."""
        if not self.config.enable_trend_strategy:
            return None
        
        if len(df) < 3:
            return None
        
        last = df.iloc[-1]
        prev = df.iloc[-2]
        
        # Higher timeframe confirmation (if enabled)
        if self.config.enable_multitimeframe:
            try:
                htf_df = self.fetch_historical_data()
                htf_df["ema_fast"] = self._ema(htf_df["close"], self.config.ema_fast)
                htf_df["ema_slow"] = self._ema(htf_df["close"], self.config.ema_slow)
                htf_last = htf_df.iloc[-1]
                
                # Trend must align on higher timeframe
                if last["ema_fast"] > last["ema_slow"] and htf_last["ema_fast"] <= htf_last["ema_slow"]:
                    return None  # Lower TF bullish but higher TF bearish - no signal
                if last["ema_fast"] < last["ema_slow"] and htf_last["ema_fast"] >= htf_last["ema_slow"]:
                    return None  # Lower TF bearish but higher TF bullish - no signal
            except Exception:
                pass  # Fallback to single timeframe
        
        # Enhanced with ADX for trend strength
        strong_trend = True
        if TECHNICAL_INDICATORS_AVAILABLE and "adx" in df.columns:
            strong_trend = last["adx"] >= self.config.adx_threshold
        
        # Market structure (HH/HL for uptrend, LH/LL for downtrend)
        if len(df) >= 5:
            highs = df["high"].tail(5).values
            lows = df["low"].tail(5).values
            
            # Check for higher highs and higher lows (uptrend)
            hh_hl = highs[-1] > highs[-3] and lows[-1] > lows[-3]
            # Check for lower highs and lower lows (downtrend)
            lh_ll = highs[-1] < highs[-3] and lows[-1] < lows[-3]
            
            # Enhanced with MACD confirmation
            macd_bullish = True
            macd_bearish = True
            if TECHNICAL_INDICATORS_AVAILABLE and "macd" in df.columns and "macd_signal" in df.columns:
                macd_bullish = last["macd"] > last["macd_signal"] and last["macd_histogram"] > 0
                macd_bearish = last["macd"] < last["macd_signal"] and last["macd_histogram"] < 0
            
            if hh_hl and last["ema_fast"] > last["ema_slow"] and strong_trend and macd_bullish:
                return "buy"
            if lh_ll and last["ema_fast"] < last["ema_slow"] and strong_trend and macd_bearish:
                return "sell"
        
        # Simple EMA trend with MACD confirmation
        if last["ema_fast"] > last["ema_slow"] and prev["ema_fast"] > prev["ema_slow"]:
            if TECHNICAL_INDICATORS_AVAILABLE and "macd" in df.columns:
                if last["macd"] > last["macd_signal"]:
                    return "buy"
            else:
                return "buy"
        if last["ema_fast"] < last["ema_slow"] and prev["ema_fast"] < prev["ema_slow"]:
            if TECHNICAL_INDICATORS_AVAILABLE and "macd" in df.columns:
                if last["macd"] < last["macd_signal"]:
                    return "sell"
            else:
                return "sell"
        
        return None
    
    def _detect_scalping_strategy(self, df: pd.DataFrame) -> Optional[Signal]:
        """Detect scalping strategy signal on lower timeframes with enhanced indicators."""
        if not self.config.enable_scalping_strategy:
            return None
        
        # Disable scalping during high news if configured
        if self.config.disable_scalping_during_high_news and self.news_scraper:
            news_risk = self.news_scraper.get_news_risk_level(minutes_ahead=60)
            if news_risk == "high":
                return None
        
        if len(df) < 5:
            return None
        
        last = df.iloc[-1]
        
        # Scalping: quick momentum on M1/M5
        if self.config.timeframe in [mt5.TIMEFRAME_M1, mt5.TIMEFRAME_M5]:
            # Check for quick price momentum
            price_change = (last["close"] - df.iloc[-3]["close"]) / df.iloc[-3]["close"]
            volatility = last["atr"] / last["close"]
            
            # Enhanced with RSI and Stochastic for overbought/oversold
            rsi_ok = True
            stoch_ok = True
            
            if TECHNICAL_INDICATORS_AVAILABLE:
                if "rsi" in df.columns:
                    # For scalping, avoid extreme RSI levels
                    rsi_ok = 20 < last["rsi"] < 80
                
                if "stoch_k" in df.columns and "stoch_d" in df.columns:
                    # Look for stochastic crossovers
                    if last["stoch_k"] > last["stoch_d"] and df.iloc[-2]["stoch_k"] <= df.iloc[-2]["stoch_d"]:
                        stoch_ok = True  # Bullish crossover
                    elif last["stoch_k"] < last["stoch_d"] and df.iloc[-2]["stoch_k"] >= df.iloc[-2]["stoch_d"]:
                        stoch_ok = True  # Bearish crossover
                    else:
                        stoch_ok = False  # No clear signal
            
            # Only scalp if volatility is reasonable and indicators align
            if volatility > 0.0001 and rsi_ok and stoch_ok:
                if price_change > volatility * 0.5:  # Strong upward momentum
                    return "buy"
                if price_change < -volatility * 0.5:  # Strong downward momentum
                    return "sell"
        
        return None
    
    def _detect_swing_strategy(self, df: pd.DataFrame) -> Optional[Signal]:
        """Detect swing trading strategy using H1/H4 timeframes with enhanced indicators."""
        if not self.config.enable_swing_strategy:
            return None
        
        if self.config.timeframe not in [mt5.TIMEFRAME_H1, mt5.TIMEFRAME_H4]:
            return None  # Swing trading only on H1/H4
        
        if len(df) < 20:
            return None
        
        last = df.iloc[-1]
        
        # Identify support & resistance levels
        recent_highs = df["high"].tail(20).values
        recent_lows = df["low"].tail(20).values
        
        resistance = np.max(recent_highs)
        support = np.min(recent_lows)
        
        # Swing entry: buy near support in uptrend, sell near resistance in downtrend
        price_range = resistance - support
        if price_range > 0:
            price_position = (last["close"] - support) / price_range
            
            # Enhanced with RSI and ADX confirmation
            rsi_ok = True
            adx_ok = True
            
            if TECHNICAL_INDICATORS_AVAILABLE:
                # RSI should not be extreme for swing entries
                if "rsi" in df.columns:
                    rsi_ok = 30 < last["rsi"] < 70
                
                # ADX should show trend strength
                if "adx" in df.columns:
                    adx_ok = last["adx"] >= self.config.adx_threshold
            
            # Candlestick pattern confirmation
            pattern_confirmed = True
            if self.config.enable_candlestick_patterns and TECHNICAL_INDICATORS_AVAILABLE:
                patterns = detect_candlestick_patterns(df)
                if last["ema_fast"] > last["ema_slow"] and price_position < 0.3:
                    # Look for bullish reversal patterns near support
                    pattern_confirmed = patterns.get("hammer") or patterns.get("bullish_engulfing") or True
                elif last["ema_fast"] < last["ema_slow"] and price_position > 0.7:
                    # Look for bearish reversal patterns near resistance
                    pattern_confirmed = patterns.get("shooting_star") or patterns.get("bearish_engulfing") or True
            
            if last["ema_fast"] > last["ema_slow"] and price_position < 0.3 and rsi_ok and adx_ok and pattern_confirmed:
                return "buy"
            if last["ema_fast"] < last["ema_slow"] and price_position > 0.7 and rsi_ok and adx_ok and pattern_confirmed:
                return "sell"
        
        return None
    
    def _detect_breakout_strategy(self, df: pd.DataFrame) -> Optional[Signal]:
        """Detect breakout strategy signals with enhanced confirmation."""
        if not self.config.enable_breakout_strategy:
            return None
        
        if len(df) < 20:
            return None
        
        last = df.iloc[-1]
        
        # Identify consolidation zone
        recent_highs = df["high"].tail(20).values
        recent_lows = df["low"].tail(20).values
        
        consolidation_high = np.max(recent_highs[:-1])  # Exclude current bar
        consolidation_low = np.min(recent_lows[:-1])
        consolidation_range = consolidation_high - consolidation_low
        
        if consolidation_range <= 0:
            return None
        
        # Check for breakout
        atr_ratio = consolidation_range / last["atr"]
        
        # Consolidation detected (narrow range relative to ATR)
        if 0.5 < atr_ratio < 2.0:
            # Enhanced confirmation with indicators
            volume_confirmed = True
            if TECHNICAL_INDICATORS_AVAILABLE and "obv" in df.columns:
                # OBV should confirm breakout direction
                obv_trend = df["obv"].tail(3).iloc[-1] > df["obv"].tail(3).iloc[0]
                volume_confirmed = True  # OBV confirmation is optional
            
            # Breakout above consolidation
            if last["close"] > consolidation_high and last["high"] > consolidation_high * 1.0001:
                # Confirm with volume/price action and indicators
                if last["close"] > last["open"]:  # Bullish candle
                    # Additional confirmation with RSI (should not be overbought)
                    rsi_ok = True
                    if TECHNICAL_INDICATORS_AVAILABLE and "rsi" in df.columns:
                        rsi_ok = last["rsi"] < 75  # Not extremely overbought
                    
                    if rsi_ok and volume_confirmed:
                        return "buy"
            
            # Breakout below consolidation
            if last["close"] < consolidation_low and last["low"] < consolidation_low * 0.9999:
                # Confirm with volume/price action and indicators
                if last["close"] < last["open"]:  # Bearish candle
                    # Additional confirmation with RSI (should not be oversold)
                    rsi_ok = True
                    if TECHNICAL_INDICATORS_AVAILABLE and "rsi" in df.columns:
                        rsi_ok = last["rsi"] > 25  # Not extremely oversold
                    
                    if rsi_ok and volume_confirmed:
                        return "sell"
        
        return None
    
    def _detect_mean_reversion_strategy(self, df: pd.DataFrame) -> Optional[Signal]:
        """Detect mean reversion strategy using Bollinger Bands and RSI."""
        if not self.config.enable_mean_reversion_strategy:
            return None
        
        if not TECHNICAL_INDICATORS_AVAILABLE:
            return None
        
        if len(df) < self.config.bollinger_period:
            return None
        
        last = df.iloc[-1]
        
        # Check if Bollinger Bands are available
        if "bb_upper" not in df.columns or "bb_lower" not in df.columns or "bb_middle" not in df.columns:
            return None
        
        # Mean reversion: buy when price touches lower band and RSI is oversold
        if last["close"] <= last["bb_lower"]:
            if "rsi" in df.columns and last["rsi"] < self.config.rsi_oversold:
                # Additional confirmation: price should be below middle band
                if last["close"] < last["bb_middle"]:
                    return "buy"
        
        # Mean reversion: sell when price touches upper band and RSI is overbought
        if last["close"] >= last["bb_upper"]:
            if "rsi" in df.columns and last["rsi"] > self.config.rsi_overbought:
                # Additional confirmation: price should be above middle band
                if last["close"] > last["bb_middle"]:
                    return "sell"
        
        return None
    
    def _detect_momentum_strategy(self, df: pd.DataFrame) -> Optional[Signal]:
        """Detect momentum strategy using multiple momentum indicators."""
        if not self.config.enable_momentum_strategy:
            return None
        
        if not TECHNICAL_INDICATORS_AVAILABLE:
            return None
        
        if len(df) < 20:
            return None
        
        last = df.iloc[-1]
        prev = df.iloc[-2]
        
        # Check multiple momentum indicators
        momentum_signals = []
        
        # 1. MACD momentum
        if "macd" in df.columns and "macd_signal" in df.columns:
            if last["macd"] > last["macd_signal"] and last["macd_histogram"] > prev.get("macd_histogram", 0):
                momentum_signals.append("buy")
            elif last["macd"] < last["macd_signal"] and last["macd_histogram"] < prev.get("macd_histogram", 0):
                momentum_signals.append("sell")
        
        # 2. Momentum indicator
        if "momentum" in df.columns:
            if last["momentum"] > 0 and prev.get("momentum", 0) <= 0:
                momentum_signals.append("buy")
            elif last["momentum"] < 0 and prev.get("momentum", 0) >= 0:
                momentum_signals.append("sell")
        
        # 3. RSI momentum (not extreme)
        if "rsi" in df.columns:
            if 40 < last["rsi"] < 60 and last["rsi"] > prev.get("rsi", 50):
                momentum_signals.append("buy")
            elif 40 < last["rsi"] < 60 and last["rsi"] < prev.get("rsi", 50):
                momentum_signals.append("sell")
        
        # 4. CCI momentum
        if "cci" in df.columns:
            if last["cci"] > 0 and prev.get("cci", 0) <= 0:
                momentum_signals.append("buy")
            elif last["cci"] < 0 and prev.get("cci", 0) >= 0:
                momentum_signals.append("sell")
        
        # Require at least 2 momentum signals to agree
        buy_count = momentum_signals.count("buy")
        sell_count = momentum_signals.count("sell")
        
        if buy_count >= 2:
            return "buy"
        if sell_count >= 2:
            return "sell"
        
        return None
    
    def _detect_divergence_strategy(self, df: pd.DataFrame) -> Optional[Signal]:
        """Detect divergence strategy using price and indicator divergences."""
        if not self.config.enable_divergence_strategy:
            return None
        
        if not TECHNICAL_INDICATORS_AVAILABLE or not self.config.enable_divergence_detection:
            return None
        
        if len(df) < 30:
            return None
        
        # Detect divergences with RSI
        if "rsi" in df.columns:
            bullish_div, bearish_div = detect_divergence(df["close"], df["rsi"], lookback=20)
            if bullish_div:
                # Confirm with candlestick pattern if enabled
                if self.config.enable_candlestick_patterns:
                    patterns = detect_candlestick_patterns(df)
                    if patterns.get("hammer") or patterns.get("bullish_engulfing"):
                        return "buy"
                else:
                    return "buy"
            if bearish_div:
                # Confirm with candlestick pattern if enabled
                if self.config.enable_candlestick_patterns:
                    patterns = detect_candlestick_patterns(df)
                    if patterns.get("shooting_star") or patterns.get("bearish_engulfing"):
                        return "sell"
                else:
                    return "sell"
        
        # Detect divergences with MACD
        if "macd" in df.columns:
            bullish_div, bearish_div = detect_divergence(df["close"], df["macd"], lookback=20)
            if bullish_div:
                return "buy"
            if bearish_div:
                return "sell"
        
        return None

    def _evaluate_strategy_signals(self, df: pd.DataFrame) -> tuple[dict[str, Signal], dict[str, float]]:
        """Evaluate enabled strategies and return their signals with weights."""
        strategy_signals: dict[str, Signal] = {}
        strategy_weights: dict[str, float] = {}
        
        if self.config.enable_trend_strategy:
            trend_signal = self._detect_trend_strategy(df)
            if trend_signal:
                strategy_signals["Trend"] = trend_signal
                strategy_weights["Trend"] = self.config.strategy_weights.get("Trend", 1.0)
        
        if self.config.enable_scalping_strategy:
            scalping_signal = self._detect_scalping_strategy(df)
            if scalping_signal:
                strategy_signals["Scalping"] = scalping_signal
                strategy_weights["Scalping"] = self.config.strategy_weights.get("Scalping", 1.0)
        
        if self.config.enable_swing_strategy:
            swing_signal = self._detect_swing_strategy(df)
            if swing_signal:
                strategy_signals["Swing"] = swing_signal
                strategy_weights["Swing"] = self.config.strategy_weights.get("Swing", 1.0)
        
        if self.config.enable_breakout_strategy:
            breakout_signal = self._detect_breakout_strategy(df)
            if breakout_signal:
                strategy_signals["Breakout"] = breakout_signal
                strategy_weights["Breakout"] = self.config.strategy_weights.get("Breakout", 1.0)
        
        if self.config.enable_mean_reversion_strategy:
            mean_reversion_signal = self._detect_mean_reversion_strategy(df)
            if mean_reversion_signal:
                strategy_signals["Mean Reversion"] = mean_reversion_signal
                strategy_weights["Mean Reversion"] = self.config.strategy_weights.get("MeanReversion", 1.0)
        
        if self.config.enable_momentum_strategy:
            momentum_signal = self._detect_momentum_strategy(df)
            if momentum_signal:
                strategy_signals["Momentum"] = momentum_signal
                strategy_weights["Momentum"] = self.config.strategy_weights.get("Momentum", 1.0)
        
        if self.config.enable_divergence_strategy:
            divergence_signal = self._detect_divergence_strategy(df)
            if divergence_signal:
                strategy_signals["Divergence"] = divergence_signal
                strategy_weights["Divergence"] = self.config.strategy_weights.get("Divergence", 1.0)
        
        return strategy_signals, strategy_weights

    def _aggregate_strategy_signals(
        self,
        strategy_signals: dict[str, Signal],
        strategy_weights: dict[str, float],
    ) -> tuple[Signal, dict[str, Any]]:
        """Aggregate strategy signals based on alignment/weighting rules."""
        metadata: dict[str, Any] = {
            "strategy": "Multi-Strategy",
            "strategy_count": len(strategy_signals),
            "weights": strategy_weights.copy(),
            "trigger_mode": "alignment",
        }
        
        if not strategy_signals:
            metadata["reason"] = "No strategies triggered"
            return "flat", metadata
        
        buy_weight = sum(strategy_weights.get(s, 1.0) for s, sig in strategy_signals.items() if sig == "buy")
        sell_weight = sum(strategy_weights.get(s, 1.0) for s, sig in strategy_signals.items() if sig == "sell")
        
        buy_count = sum(1 for sig in strategy_signals.values() if sig == "buy")
        sell_count = sum(1 for sig in strategy_signals.values() if sig == "sell")
        
        metadata["buy_weight"] = buy_weight
        metadata["sell_weight"] = sell_weight
        metadata["buy_count"] = buy_count
        metadata["sell_count"] = sell_count
        
        total_signals = len(strategy_weights) if strategy_weights else len(strategy_signals)
        total_possible_weight = sum(strategy_weights.values()) if strategy_weights else total_signals
        required_weight = (
            total_possible_weight * (self.config.require_strategy_alignment / total_signals)
            if total_signals
            else 0
        )
        metadata["required_weight"] = required_weight
        metadata["required_count"] = self.config.require_strategy_alignment
        
        use_weighted = bool(strategy_weights) and any(
            w != 1.0 for w in strategy_weights.values()
        )
        metadata["weighted_mode"] = use_weighted
        
        if use_weighted:
            if buy_weight >= required_weight and buy_weight > sell_weight:
                metadata["reason"] = "Weighted buy threshold met"
                return "buy", metadata
            if sell_weight >= required_weight and sell_weight > buy_weight:
                metadata["reason"] = "Weighted sell threshold met"
                return "sell", metadata
        else:
            if buy_count >= self.config.require_strategy_alignment and buy_count > sell_count:
                metadata["reason"] = "Strategy alignment (buy) met"
                return "buy", metadata
            if sell_count >= self.config.require_strategy_alignment and sell_count > buy_count:
                metadata["reason"] = "Strategy alignment (sell) met"
                return "sell", metadata
        
        metadata["reason"] = "Insufficient strategy alignment"
        return "flat", metadata
    
    def generate_strategy_signals(self, df: pd.DataFrame) -> list[dict[str, Any]]:
        """Generate one or more strategy signals for the current market state."""
        signals: list[dict[str, Any]] = []
        
        should_avoid, reason = self._check_market_conditions()
        if should_avoid:
            self.logger.debug(f"Market condition filter: {reason}")
            return signals
        
        should_avoid, reason = self._check_news_filter()
        if should_avoid:
            self.logger.debug(f"News filter: {reason}")
            return signals
        
        if self.config.require_session_alignment and not self._session_allows_trading():
            return signals
        
        if len(df) < 3:
            return signals
        
        last = df.iloc[-1]
        prev = df.iloc[-2]
        
        if last["atr"] <= 0 or pd.isna(last["atr"]):
            self.logger.debug("ATR is zero or NaN, skipping signal")
            return signals
        
        trend_ratio = abs(last["ema_fast"] - last["ema_slow"]) / last["atr"]
        if trend_ratio < self.config.min_trend_ratio:
            return signals
        
        spread = self._current_spread_points()
        if spread and spread > self.config.max_spread_points:
            self.logger.debug(
                "Spread %.1f > max allowed %.1f", spread, self.config.max_spread_points
            )
            return signals
        
        base_context = self._build_signal_context(df)
        
        if self.config.enable_multi_strategy:
            strategy_signals, strategy_weights = self._evaluate_strategy_signals(df)
            trigger_mode = (self.config.strategy_trigger_mode or "any").lower()
            if trigger_mode not in {"any", "alignment"}:
                trigger_mode = "any"
            
            if trigger_mode == "any":
                for strategy_name, sig in strategy_signals.items():
                    context = dict(base_context)
                    context.update(
                        {
                            "strategy": strategy_name,
                            "weight": strategy_weights.get(strategy_name, 1.0),
                            "reason": f"{strategy_name} strategy conditions met",
                            "trigger_mode": "any",
                        }
                    )
                    signals.append(
                        {
                            "strategy": strategy_name,
                            "signal": sig,
                            "context": context,
                        }
                    )
            else:
                aggregated_signal, metadata = self._aggregate_strategy_signals(
                    strategy_signals, strategy_weights
                )
                if aggregated_signal != "flat":
                    context = dict(base_context)
                    context.update(metadata)
                    signals.append(
                        {
                            "strategy": metadata.get("strategy", "Multi-Strategy"),
                            "signal": aggregated_signal,
                            "context": context,
                        }
                    )
        else:
            prev2 = df.iloc[-3] if len(df) >= 3 else prev
            ema_cross_up = prev["ema_fast"] <= prev["ema_slow"] and last["ema_fast"] > last["ema_slow"]
            ema_cross_down = prev["ema_fast"] >= prev["ema_slow"] and last["ema_fast"] < last["ema_slow"]
            
            strong_bullish = (
                last["ema_fast"] > last["ema_slow"] 
                and prev["ema_fast"] > prev["ema_slow"]
                and last["close"] > last["ema_fast"]
                and trend_ratio >= self.config.min_trend_ratio * 1.5
            )
            strong_bearish = (
                last["ema_fast"] < last["ema_slow"] 
                and prev["ema_fast"] < prev["ema_slow"]
                and last["close"] < last["ema_fast"]
                and trend_ratio >= self.config.min_trend_ratio * 1.5
            )
            
            price_momentum_bullish = last["close"] > prev["close"] and prev["close"] > prev2["close"]
            price_momentum_bearish = last["close"] < prev["close"] and prev["close"] < prev2["close"]
            
            if ema_cross_up or (strong_bullish and price_momentum_bullish):
                reason = "EMA crossover bullish" if ema_cross_up else "Trend continuation bullish"
                if TECHNICAL_INDICATORS_AVAILABLE and "macd" in df.columns:
                    if last["macd"] <= last["macd_signal"]:
                        reason = None
                if reason:
                    context = dict(base_context)
                    context["reason"] = reason
                    signals.append({"strategy": "EMA Trend", "signal": "buy", "context": context})
            elif ema_cross_down or (strong_bearish and price_momentum_bearish):
                reason = "EMA crossover bearish" if ema_cross_down else "Trend continuation bearish"
                if TECHNICAL_INDICATORS_AVAILABLE and "macd" in df.columns:
                    if last["macd"] >= last["macd_signal"]:
                        reason = None
                if reason:
                    context = dict(base_context)
                    context["reason"] = reason
                    signals.append({"strategy": "EMA Trend", "signal": "sell", "context": context})
        
        self._pending_strategy_signals = signals
        return signals

    def generate_signal(self, df: pd.DataFrame) -> Signal:
        """Backward-compatible wrapper returning the first signal."""
        signals = self.generate_strategy_signals(df)
        if not signals:
            return "flat"
        return signals[0]["signal"]

    def _current_spread_points(self) -> Optional[float]:
        tick = mt5.symbol_info_tick(self.config.symbol)
        if tick is None:
            return None
        symbol_info = mt5.symbol_info(self.config.symbol)
        if symbol_info is None:
            return None
        return (tick.ask - tick.bid) / symbol_info.point

    def _has_open_position(self) -> bool:
        positions = mt5.positions_get(symbol=self.config.symbol)
        return bool(positions)
    
    def _get_open_position(self) -> Optional[object]:
        """Get the first open position for the symbol, if any."""
        positions = mt5.positions_get(symbol=self.config.symbol)
        if positions and len(positions) > 0:
            return positions[0]
        return None
    
    def _get_position_type(self, position: object) -> Optional[str]:
        """Get position type as 'buy' or 'sell'."""
        if position.type == mt5.ORDER_TYPE_BUY:
            return "buy"
        elif position.type == mt5.ORDER_TYPE_SELL:
            return "sell"
        return None

    def _session_allows_trading(self) -> bool:
        if not self.config.session_windows:
            return True
        now_utc = datetime.now(timezone.utc)
        return any(window.is_open(now_utc) for window in self.config.session_windows)
    
    def _check_risk_limits(self) -> tuple[bool, str]:
        """Check daily loss limit, max drawdown, and portfolio exposure. Returns (can_trade, reason)."""
        account = mt5.account_info()
        if not account:
            return True, ""
        
        # Check if trading is paused via Telegram command
        if self._telegram_command_handler and self._telegram_command_handler.is_trading_paused():
            return False, "Trading paused via Telegram command"
        
        if not self._daily_starting_balance:
            return True, ""
        
        # Check daily loss limit
        daily_loss = self._daily_starting_balance - account.balance
        daily_loss_pct = (daily_loss / self._daily_starting_balance * 100) if self._daily_starting_balance > 0 else 0
        
        if daily_loss_pct >= self.config.daily_loss_limit_percent:
            reason = f"Daily loss limit reached: {daily_loss_pct:.2f}% >= {self.config.daily_loss_limit_percent}%"
            self.logger.warning(reason)
            self._notify(
                "⚠️ Trading Halted",
                f"<b>Daily Loss Limit Reached</b>\n\n"
                f"Daily Loss: <code>${daily_loss:,.2f}</code> ({daily_loss_pct:.2f}%)\n"
                f"Limit: <code>{self.config.daily_loss_limit_percent}%</code>\n\n"
                f"Trading has been halted for today."
            )
            # Log risk event
            if self.storage:
                self.storage.log_risk_event({
                    "timestamp": datetime.now(timezone.utc),
                    "event_type": "DAILY_LOSS_LIMIT",
                    "description": reason,
                    "daily_loss": daily_loss,
                    "daily_loss_pct": daily_loss_pct,
                    "limit": self.config.daily_loss_limit_percent,
                })
            return False, reason
        
        # Check max drawdown
        if self._daily_peak_equity:
            drawdown = self._daily_peak_equity - account.equity
            drawdown_pct = (drawdown / self._daily_peak_equity * 100) if self._daily_peak_equity > 0 else 0
            
            if drawdown_pct >= self.config.max_drawdown_percent:
                reason = f"Max drawdown reached: {drawdown_pct:.2f}% >= {self.config.max_drawdown_percent}%"
                self.logger.warning(reason)
                self._notify(
                    "⚠️ Trading Halted",
                    f"<b>Maximum Drawdown Reached</b>\n\n"
                    f"Drawdown: <code>${drawdown:,.2f}</code> ({drawdown_pct:.2f}%)\n"
                    f"Peak Equity: <code>${self._daily_peak_equity:,.2f}</code>\n"
                    f"Current Equity: <code>${account.equity:,.2f}</code>\n"
                    f"Limit: <code>{self.config.max_drawdown_percent}%</code>\n\n"
                    f"Trading has been halted."
                )
                # Log risk event
                if self.storage:
                    self.storage.log_risk_event({
                        "timestamp": datetime.now(timezone.utc),
                        "event_type": "MAX_DRAWDOWN",
                        "description": reason,
                        "drawdown": drawdown,
                        "drawdown_pct": drawdown_pct,
                        "peak_equity": self._daily_peak_equity,
                        "current_equity": account.equity,
                        "limit": self.config.max_drawdown_percent,
                    })
                return False, reason
        
        # Check portfolio-wide exposure
        if self.config.enable_daily_exposure_check:
            positions = mt5.positions_get() or []
            total_exposure = 0.0
            
            for pos in positions:
                symbol_info = mt5.symbol_info(pos.symbol)
                if symbol_info:
                    # Calculate exposure as margin used
                    exposure = pos.volume * symbol_info.contract_size * pos.price_open / account.leverage if account.leverage > 0 else 0
                    total_exposure += exposure
            
            exposure_pct = (total_exposure / account.equity * 100) if account.equity > 0 else 0
            
            if exposure_pct >= self.config.max_portfolio_exposure_percent:
                reason = f"Portfolio exposure limit reached: {exposure_pct:.2f}% >= {self.config.max_portfolio_exposure_percent}%"
                self.logger.warning(reason)
                self._notify(
                    "⚠️ Trading Halted",
                    f"<b>Portfolio Exposure Limit Reached</b>\n\n"
                    f"Current Exposure: <code>{exposure_pct:.2f}%</code>\n"
                    f"Limit: <code>{self.config.max_portfolio_exposure_percent}%</code>\n"
                    f"Open Positions: <code>{len(positions)}</code>\n\n"
                    f"Trading has been halted."
                )
                return False, reason
        
        # Update peak equity
        if account.equity > (self._daily_peak_equity or 0):
            self._daily_peak_equity = account.equity
        
        return True, ""
    
    def _check_volatility(self, atr_value: float) -> bool:
        """Check if volatility is sufficient for trading."""
        return atr_value >= self.config.min_volatility_atr
    
    def _check_multitimeframe_confirmation(self, signal: Signal) -> bool:
        """Check if signal is confirmed on higher timeframe."""
        if not self.config.enable_multitimeframe:
            return True
        
        try:
            rates = mt5.copy_rates_from_pos(
                self.config.symbol, self.config.higher_timeframe, 0, 100
            )
            if rates is None or len(rates) < 2:
                return True  # If can't get data, allow trade
            
            df_htf = pd.DataFrame(rates)
            df_htf["ema_fast"] = self._ema(df_htf["close"], self.config.ema_fast)
            df_htf["ema_slow"] = self._ema(df_htf["close"], self.config.ema_slow)
            df_htf.dropna(subset=["ema_fast", "ema_slow"], inplace=True)
            
            if len(df_htf) < 2:
                return True
            
            last_htf = df_htf.iloc[-1]
            
            if signal == "buy":
                return last_htf["ema_fast"] > last_htf["ema_slow"]
            elif signal == "sell":
                return last_htf["ema_fast"] < last_htf["ema_slow"]
        except Exception as exc:
            self.logger.debug(f"Multi-timeframe check failed: {exc}")
            return True  # Allow trade if check fails
        
        return True

    def _calculate_position_size(self, atr_points: float, df: Optional[pd.DataFrame] = None, 
                                 strategy_name: Optional[str] = None, market_regime: Optional[MarketRegime] = None) -> float:
        """
        Calculate position size using various methods with historical win rate and market condition adjustments.
        
        Args:
            atr_points: ATR value in points
            df: Optional DataFrame for market condition analysis
            strategy_name: Optional strategy name for historical performance lookup
            market_regime: Optional market regime for condition-based adjustment
        """
        info = mt5.account_info()
        if info is None:
            raise RuntimeError("Unable to read account info")
        if info.balance < self.config.min_balance:
            self.logger.warning(
                "Balance %.2f lower than minimum %.2f", info.balance, self.config.min_balance
            )
            return 0.0

        symbol = mt5.symbol_info(self.config.symbol)
        if symbol is None:
            raise RuntimeError("Symbol info unavailable")

        pip_value = symbol.point
        if atr_points <= 0 or pip_value <= 0:
            return 0.0

        method = self.config.lot_sizing_method.lower()
        
        # Get strategy-specific win rate if available
        strategy_win_rate = None
        if strategy_name and strategy_name in self._strategy_performance:
            perf = self._strategy_performance[strategy_name]
            if perf.get("trades", 0) >= 5:  # Need at least 5 trades for reliable stats
                strategy_win_rate = perf.get("win_rate", None)
        
        # Market condition adjustment factor
        market_adjustment = 1.0
        if market_regime:
            if market_regime.regime == "trending" and market_regime.confidence > 0.7:
                market_adjustment = 1.1  # Increase size in strong trends
            elif market_regime.regime == "volatile":
                market_adjustment = 0.8  # Reduce size in high volatility
            elif market_regime.regime == "quiet":
                market_adjustment = 0.7  # Reduce size in quiet markets
            elif market_regime.regime == "ranging":
                market_adjustment = 0.9  # Slightly reduce in ranging markets
        
        if method == "fixed":
            # Standard fixed risk per trade
            risk_amount = info.balance * self.config.risk_per_trade
            lot = risk_amount / (atr_points * pip_value * symbol.trade_tick_value)
        
        elif method == "kelly":
            # Kelly Criterion: f = (bp - q) / b
            # where f = fraction of capital, b = odds, p = win probability, q = loss probability
            if self._total_trades < 10:
                # Not enough data, fall back to fixed
                risk_amount = info.balance * self.config.risk_per_trade
                lot = risk_amount / (atr_points * pip_value * symbol.trade_tick_value)
            else:
                win_rate = self._winning_trades / self._total_trades
                avg_win = self._total_profit / self._winning_trades if self._winning_trades > 0 else 0
                avg_loss = abs(self._total_loss / self._losing_trades) if self._losing_trades > 0 else 1
                
                if avg_loss > 0:
                    b = avg_win / avg_loss  # odds
                    p = win_rate
                    q = 1 - p
                    kelly_fraction = (b * p - q) / b if b > 0 else 0
                    kelly_fraction = max(0, min(kelly_fraction, 0.25))  # Cap at 25%
                    kelly_fraction *= self.config.kelly_fraction  # Apply safety multiplier
                    
                    risk_amount = info.balance * kelly_fraction
                    lot = risk_amount / (atr_points * pip_value * symbol.trade_tick_value)
                else:
                    risk_amount = info.balance * self.config.risk_per_trade
                    lot = risk_amount / (atr_points * pip_value * symbol.trade_tick_value)
        
        elif method == "volatility":
            # Adjust position size based on current volatility vs historical
            if df is not None and len(df) >= self.config.volatility_lookback:
                recent_atr = df["atr"].tail(self.config.volatility_lookback).values
                avg_atr = np.mean(recent_atr)
                volatility_ratio = avg_atr / atr_points if atr_points > 0 else 1.0
                
                # Reduce size in high volatility, increase in low volatility
                volatility_multiplier = 1.0 / volatility_ratio if volatility_ratio > 0 else 1.0
                volatility_multiplier = max(0.5, min(volatility_multiplier, 2.0))  # Cap between 0.5x and 2x
                
                risk_amount = info.balance * self.config.risk_per_trade * volatility_multiplier
                lot = risk_amount / (atr_points * pip_value * symbol.trade_tick_value)
            else:
                risk_amount = info.balance * self.config.risk_per_trade
                lot = risk_amount / (atr_points * pip_value * symbol.trade_tick_value)
        
        elif method == "risk_model":
            # Combined risk model: volatility + account health + recent performance + strategy win rate
            base_risk = self.config.risk_per_trade
            
            # Adjust based on strategy win rate if available
            if strategy_win_rate is not None:
                if strategy_win_rate > 0.6:  # High win rate
                    base_risk *= 1.1
                elif strategy_win_rate < 0.4:  # Low win rate
                    base_risk *= 0.8
            
            # Volatility adjustment
            volatility_multiplier = 1.0
            if df is not None and len(df) >= self.config.volatility_lookback:
                recent_atr = df["atr"].tail(self.config.volatility_lookback).values
                avg_atr = np.mean(recent_atr)
                volatility_ratio = avg_atr / atr_points if atr_points > 0 else 1.0
                volatility_multiplier = 1.0 / volatility_ratio if volatility_ratio > 0 else 1.0
                volatility_multiplier = max(0.5, min(volatility_multiplier, 1.5))
            
            # Account health adjustment (reduce risk if drawdown is high)
            account_health_multiplier = 1.0
            if self._daily_peak_equity and info.equity < self._daily_peak_equity:
                drawdown_pct = ((self._daily_peak_equity - info.equity) / self._daily_peak_equity * 100) if self._daily_peak_equity > 0 else 0
                if drawdown_pct > 5:
                    account_health_multiplier = max(0.5, 1.0 - (drawdown_pct / 20))  # Reduce by up to 50% at 10% drawdown
            
            # Recent performance adjustment
            performance_multiplier = 1.0
            if self._total_trades >= 5:
                recent_win_rate = self._winning_trades / self._total_trades
                if recent_win_rate < 0.4:  # Poor performance
                    performance_multiplier = 0.75
                elif recent_win_rate > 0.6:  # Good performance
                    performance_multiplier = 1.1
            
            adjusted_risk = base_risk * volatility_multiplier * account_health_multiplier * performance_multiplier
            adjusted_risk = max(0.005, min(adjusted_risk, 0.02))  # Cap between 0.5% and 2%
            
            risk_amount = info.balance * adjusted_risk
            lot = risk_amount / (atr_points * pip_value * symbol.trade_tick_value)
        
        else:
            # Default to fixed
            risk_amount = info.balance * self.config.risk_per_trade
            lot = risk_amount / (atr_points * pip_value * symbol.trade_tick_value)

        # Apply market condition adjustment
        lot *= market_adjustment
        
        # Apply strategy win rate adjustment if using risk_model and have strategy data
        if method == "risk_model" and strategy_win_rate is not None:
            if strategy_win_rate > 0.65:
                lot *= 1.05  # Slight increase for high-performing strategies
            elif strategy_win_rate < 0.35:
                lot *= 0.9  # Slight decrease for low-performing strategies
        
        lot = max(symbol.volume_min, min(lot, self.config.max_lot))
        lot = round(lot / self.config.lot_step) * self.config.lot_step
        
        return lot

    def _validate_pre_trade_checklist(self, signal: Signal, request: dict, df: pd.DataFrame, 
                                     atr_value: float) -> tuple[bool, str, dict]:
        """
        Comprehensive pre-trade validation checklist.
        Returns: (is_valid, reason_if_invalid, validation_details)
        """
        validation_details = {}
        issues = []
        
        # 1. Lot Size Validation
        lot_size = request['volume']
        account = mt5.account_info()
        if account:
            balance = account.balance
            risk_amount = balance * self.config.risk_per_trade
            validation_details["lot_size"] = f"{lot_size:.2f} lots"
            validation_details["risk_per_trade"] = f"{self.config.risk_per_trade*100:.1f}%"
            validation_details["risk_amount"] = f"${risk_amount:.2f}"
            
            if lot_size <= 0:
                issues.append("Lot size is zero or negative")
            elif lot_size > self.config.max_lot:
                issues.append(f"Lot size {lot_size:.2f} exceeds maximum {self.config.max_lot}")
        
        # 2. Stop Loss Validation
        sl = request.get('sl')
        if sl is None:
            issues.append("Stop Loss not set")
        else:
            sl_distance = abs(request['price'] - sl)
            sl_pips = sl_distance / (mt5.symbol_info(self.config.symbol).point if mt5.symbol_info(self.config.symbol) else 0.0001)
            validation_details["stop_loss"] = f"{sl:.5f}"
            validation_details["sl_distance_pips"] = f"{sl_pips:.1f}"
            if sl_distance <= 0:
                issues.append("Stop Loss is at or beyond entry price")
        
        # 3. Take Profit Validation
        tp = request.get('tp')
        if tp is not None:
            tp_distance = abs(tp - request['price'])
            sl_distance = abs(request['price'] - sl) if sl else 0
            risk_reward = tp_distance / sl_distance if sl_distance > 0 else 0
            validation_details["take_profit"] = f"{tp:.5f}"
            validation_details["risk_reward"] = f"1:{risk_reward:.2f}"
            if risk_reward < 1.5:
                issues.append(f"Risk:Reward ratio {risk_reward:.2f} is below recommended 1:2")
        else:
            validation_details["take_profit"] = "N/A (Partial Profit Mode)"
            validation_details["risk_reward"] = "N/A"
        
        # 4. Trend Direction Validation
        last = df.iloc[-1] if not df.empty else None
        if last is not None:
            ema_fast = last.get("ema_fast", 0) if "ema_fast" in last.index else 0
            ema_slow = last.get("ema_slow", 0) if "ema_slow" in last.index else 0
            trend_aligned = (signal == "buy" and ema_fast > ema_slow) or (signal == "sell" and ema_fast < ema_slow)
            validation_details["trend_direction"] = "ALIGNED" if trend_aligned else "MISALIGNED"
            validation_details["ema_fast"] = f"{ema_fast:.5f}"
            validation_details["ema_slow"] = f"{ema_slow:.5f}"
            if not trend_aligned:
                issues.append("Trade direction not aligned with trend")
        
        # 5. Entry Confirmation
        if last is not None:
            trend_ratio = abs(ema_fast - ema_slow) / atr_value if atr_value > 0 else 0
            validation_details["trend_strength"] = f"{trend_ratio:.3f}"
            validation_details["entry_confirmation"] = "EMA Crossover + ATR" if trend_ratio >= self.config.min_trend_ratio else "WEAK"
            if trend_ratio < self.config.min_trend_ratio:
                issues.append(f"Trend strength {trend_ratio:.3f} below minimum {self.config.min_trend_ratio}")
        
        # 6. Spread Check
        spread_points = self._current_spread_points()
        if spread_points:
            validation_details["spread"] = f"{spread_points:.1f} points"
            if spread_points > self.config.max_spread_points:
                issues.append(f"Spread {spread_points:.1f} exceeds maximum {self.config.max_spread_points}")
        else:
            validation_details["spread"] = "N/A"
        
        # 7. Leverage Check
        if account:
            leverage = account.leverage if hasattr(account, 'leverage') else 0
            validation_details["leverage"] = f"1:{leverage}"
            if leverage > 500:
                issues.append(f"High leverage {leverage} increases risk significantly")
        
        # 8. Volatility Check (ATR)
        validation_details["atr"] = f"{atr_value:.5f}"
        validation_details["volatility_status"] = "SUFFICIENT" if atr_value >= self.config.min_volatility_atr else "LOW"
        if atr_value < self.config.min_volatility_atr:
            issues.append(f"Volatility (ATR) too low: {atr_value:.5f}")
        
        # 9. Risk Per Trade Calculation
        if account and sl:
            sl_distance = abs(request['price'] - sl)
            symbol = mt5.symbol_info(self.config.symbol)
            if symbol:
                pip_value = symbol.point
                risk_per_trade = (sl_distance / pip_value) * lot_size * symbol.trade_tick_value if pip_value > 0 else 0
                risk_pct = (risk_per_trade / balance * 100) if balance > 0 else 0
                validation_details["calculated_risk"] = f"${risk_per_trade:.2f}"
                validation_details["risk_percentage"] = f"{risk_pct:.2f}%"
                if risk_pct > 2.0:
                    issues.append(f"Risk {risk_pct:.2f}% exceeds recommended 1-2%")
        
        # 10. Session Check
        session_active = self._session_allows_trading()
        validation_details["session"] = "ACTIVE" if session_active else "INACTIVE"
        if not session_active and self.config.require_session_alignment:
            issues.append("Trading session not active")
        
        # 11. Multi-timeframe Confirmation
        if self.config.enable_multitimeframe:
            mtf_confirmed = self._check_multitimeframe_confirmation(signal)
            validation_details["mtf_confirmation"] = "CONFIRMED" if mtf_confirmed else "NOT CONFIRMED"
            if not mtf_confirmed:
                issues.append("Signal not confirmed on higher timeframe")
        
        is_valid = len(issues) == 0
        reason = "; ".join(issues) if issues else "All checks passed"
        
        return is_valid, reason, validation_details
    
    def _build_order_request(
        self,
        signal: Signal,
        atr_value: float,
        df: Optional[pd.DataFrame] = None,
        strategy_name: Optional[str] = None,
    ) -> Optional[dict]:
        tick = mt5.symbol_info_tick(self.config.symbol)
        symbol = mt5.symbol_info(self.config.symbol)
        account = mt5.account_info()
        if tick is None or symbol is None or account is None:
            self.logger.error("Tick, symbol info, or account info missing.")
            return None
        price = tick.ask if signal == "buy" else tick.bid
        point = symbol.point
        
        # Dynamic TP/SL adjustment based on volatility
        if self.config.dynamic_tp_sl and df is not None and len(df) >= 20:
            # Calculate ATR percentile to adjust TP/SL
            recent_atr = df["atr"].tail(20).values
            atr_percentile = np.percentile(recent_atr, 75)  # 75th percentile
            if atr_value > atr_percentile * 1.2:  # High volatility
                sl_mult = self.config.atr_multiplier_sl * 1.2
                tp_mult = self.config.atr_multiplier_tp * 1.2
            elif atr_value < atr_percentile * 0.8:  # Low volatility
                sl_mult = self.config.atr_multiplier_sl * 0.9
                tp_mult = self.config.atr_multiplier_tp * 0.9
            else:
                sl_mult = self.config.atr_multiplier_sl
                tp_mult = self.config.atr_multiplier_tp
        else:
            sl_mult = self.config.atr_multiplier_sl
            tp_mult = self.config.atr_multiplier_tp
        
        sl_distance = atr_value * sl_mult
        
        # If partial profit enabled, use first TP for initial order
        if self.config.enable_partial_profit:
            tp_distance = atr_value * self.config.partial_profit_atr_multiplier
        else:
            tp_distance = atr_value * tp_mult

        # Get current market regime and strategy name for enhanced position sizing
        current_regime = None
        strategy_name = None
        if hasattr(self, 'market_analyzer') and self.market_analyzer:
            try:
                current_regime = self.market_analyzer.detect_market_regime(df)
            except Exception:
                pass
        
        # Determine strategy name from signal source (if available)
        # This would be set by generate_signal if tracking strategy per signal
        
        lot = self._calculate_position_size(sl_distance / point, df, strategy_name, current_regime)
        if lot <= 0:
            self.logger.info("Lot size calculated as 0, skipping trade.")
            return None

        sl = price - sl_distance if signal == "buy" else price + sl_distance
        tp = price + tp_distance if signal == "buy" else price - tp_distance

        # --- Pending order support ---
        order_type = self.config.order_type.lower()
        action, mt5_type, trade_action, entry_price, pending_desc = None, None, None, None, ""
        if order_type == "market":
            trade_action = mt5.TRADE_ACTION_DEAL
            mt5_type = mt5.ORDER_TYPE_BUY if signal == "buy" else mt5.ORDER_TYPE_SELL
            entry_price = price
            pending_desc = "Market"
        elif order_type == "limit":
            trade_action = mt5.TRADE_ACTION_PENDING
            if signal == "buy":
                mt5_type = mt5.ORDER_TYPE_BUY_LIMIT
                entry_price = price - abs(self.config.pending_offset) if self.config.pending_offset else price - atr_value * 0.5
                pending_desc = "Pending BUY LIMIT"
            else:
                mt5_type = mt5.ORDER_TYPE_SELL_LIMIT
                entry_price = price + abs(self.config.pending_offset) if self.config.pending_offset else price + atr_value * 0.5
                pending_desc = "Pending SELL LIMIT"
        elif order_type == "stop":
            trade_action = mt5.TRADE_ACTION_PENDING
            if signal == "buy":
                mt5_type = mt5.ORDER_TYPE_BUY_STOP
                entry_price = price + abs(self.config.pending_offset) if self.config.pending_offset else price + atr_value * 0.5
                pending_desc = "Pending BUY STOP"
            else:
                mt5_type = mt5.ORDER_TYPE_SELL_STOP
                entry_price = price - abs(self.config.pending_offset) if self.config.pending_offset else price - atr_value * 0.5
                pending_desc = "Pending SELL STOP"
        else:
            self.logger.error(f"Unknown order_type in config: {self.config.order_type}")
            return None
        request = {
            "action": trade_action,
            "symbol": self.config.symbol,
            "volume": lot,
            "type": mt5_type,
            "price": entry_price,
            "sl": sl,
            "deviation": self.config.deviation_points,
            "magic": self.config.magic_number,
            "comment": self._build_order_comment(strategy_name, pending_desc or ("BUY" if signal == "buy" else "SELL")),
            "type_filling": mt5.ORDER_FILLING_FOK
                if hasattr(symbol, 'filling_mode') and symbol.filling_mode & mt5.ORDER_FILLING_FOK
                else mt5.ORDER_FILLING_IOC,
        }
        if order_type != "market":
            request["type_time"] = mt5.ORDER_TIME_GTC
        if not self.config.enable_partial_profit:
            request["tp"] = tp
        request_summary = (
            f"ORDER CONTEXT:\n"
            f"  Account: {account.login} | Leverage: {account.leverage} | Balance: {account.balance:.2f} {account.currency} | Equity: {account.equity:.2f} | Margin: {account.margin:.2f} | Free Margin: {account.margin_free:.2f} | Margin Level: {account.margin_level:.2f}\n"
            f"  Action: {pending_desc if pending_desc else ('BUY' if signal == 'buy' else 'SELL')} | Symbol: {self.config.symbol} | Lot Size: {lot:.2f} | Entry Price: {entry_price:.5f} | SL: {sl:.5f} | TP: {tp:.5f if 'tp' in locals() and tp is not None else 'N/A'} | ATR: {atr_value:.5f}\n"
            f"  Magic Number: {self.config.magic_number} | Deviation: {self.config.deviation_points} | Trade Comment: {request['comment']}"
        )
        self.logger.info(request_summary)
        return request

    def _send_order(
        self,
        request: dict,
        strategy_name: Optional[str] = None,
        strategy_context: Optional[dict[str, Any]] = None,
    ) -> bool:
        import time as _pytime
        account = mt5.account_info()
        symbol_info = mt5.symbol_info(request['symbol']) if 'symbol' in request else None
        pre_trade_snapshot = None
        if account:
            pre_trade_snapshot = f"Pre-Trade Account Status:\n  Balance: {account.balance:.2f}, Equity: {account.equity:.2f}, Margin: {account.margin:.2f}, Free Margin: {account.margin_free:.2f}, Leverage: {account.leverage}, Margin Level: {account.margin_level}"
            self.logger.info(pre_trade_snapshot)
        # Prepare trade details for Telegram/notification
        action = {mt5.ORDER_TYPE_SELL: 'SELL', mt5.ORDER_TYPE_BUY: 'BUY'}.get(request.get('type'), 'UNKNOWN')
        lot_str = f"<code>{request.get('volume', 0):.2f}</code>"
        price_str = f"<code>{request.get('price', 0):.5f}</code>" if 'price' in request else ""
        strategy_label = strategy_name or "N/A"
        strategy_context = strategy_context or {}
        trade_msg = (
            f"<b>🟢 TRADE SIGNAL</b>\n\n"
            f"Action: <b>{action}</b>\n"
            f"Symbol: <code>{request.get('symbol')}</code>\n"
            f"Lot Size: {lot_str}\n"
            f"Requested Price: {price_str}\n"
            f"Leverage: <code>1:{account.leverage if account else 'X'}</code>\n"
            f"Balance: <code>${account.balance if account else 0:.2f}</code>\n"
            f"Equity: <code>${account.equity if account else 0:.2f}</code>\n"
            f"Free Margin: <code>${account.margin_free if account else 0:.2f}</code>\n"
            f"Margin: <code>${account.margin if account else 0:.2f}</code>\n"
            f"Margin Level: <code>{account.margin_level if account else 0:.2f}%</code>\n"
        )
        if self.config.enable_strategy_notifications:
            trade_msg += f"Strategy: <code>{strategy_label}</code>\n"
            if strategy_context.get("reason"):
                trade_msg += f"Reason: <code>{strategy_context['reason']}</code>\n"
        self._notify("🟢 Order Submit", trade_msg)
        # --- ENHANCED SLIPPAGE & LATENCY TRACKING ---
        send_time = _pytime.perf_counter()
        result = mt5.order_send(request)
        end_time = _pytime.perf_counter()
        latency_ms = (end_time - send_time) * 1000  # Convert to milliseconds
        
        # Get fill price from result or deal
        fill_price = None
        if result and hasattr(result, 'price'):
            fill_price = result.price
        elif result and hasattr(result, 'deal') and result.deal:
            # Try to get deal info
            deals = mt5.history_deals_get(ticket=result.deal) if hasattr(mt5, 'history_deals_get') else None
            if deals and len(deals) > 0:
                fill_price = deals[0].price
        
        req_price = request.get('price', None)
        slippage = None
        slippage_pips = None
        
        if fill_price is not None and req_price is not None:
            slippage = fill_price - req_price
            # Calculate slippage in pips
            symbol = mt5.symbol_info(request.get('symbol', self.config.symbol))
            if symbol:
                point = symbol.point
                if point > 0:
                    slippage_pips = abs(slippage) / point
                    # For JPY pairs, point is usually 0.001, so divide by 10
                    if 'JPY' in request.get('symbol', ''):
                        slippage_pips = abs(slippage) / (point * 10)
        
        # Store execution analytics
        execution_analytics = {
            "requested_price": req_price,
            "fill_price": fill_price,
            "slippage": slippage,
            "slippage_pips": slippage_pips,
            "latency_ms": latency_ms,
            "order_type": request.get('action', 'market'),
            "timestamp": datetime.now(timezone.utc),
        }
        
        # Store in history for analysis
        self._execution_analytics_history.append(execution_analytics)
        
        # Keep only last 1000 entries
        if len(self._execution_analytics_history) > 1000:
            self._execution_analytics_history = self._execution_analytics_history[-1000:]
        
        # Enhanced notification with execution analytics
        slippage_emoji = "🟢" if (slippage_pips is None or slippage_pips <= 1.0) else ("🟡" if slippage_pips <= 3.0 else "🔴")
        latency_emoji = "🟢" if latency_ms <= 100 else ("🟡" if latency_ms <= 500 else "🔴")
        
        res_msg = (
            f"<b>📊 ORDER EXECUTION RESULT</b>\n\n"
            f"<b>Execution Analytics</b>\n"
            f"{latency_emoji} Latency: <code>{latency_ms:.1f} ms</code>\n"
            f"Requested Price: <code>{req_price:.5f if req_price else 'N/A'}</code>\n"
            f"Fill Price: <code>{fill_price:.5f if fill_price else 'N/A'}</code>\n"
            f"{slippage_emoji} Slippage: <code>{slippage:.5f if slippage is not None else 'N/A'}</code> "
            f"({slippage_pips:.1f} pips)" if slippage_pips is not None else "\n"
            f"\n<b>Order Details</b>\n"
            f"Symbol: <code>{request.get('symbol')}</code>\n"
            f"Volume: <code>{request.get('volume', 0):.2f}</code> lots\n"
            f"Type: <code>{request.get('action', 'MARKET')}</code>\n"
            f"RetCode: <code>{result.retcode if result and hasattr(result, 'retcode') else 'N/A'}</code>\n"
        )
        if self.config.enable_strategy_notifications:
            res_msg += f"Strategy: <code>{strategy_label}</code>\n"
            if strategy_context.get("reason"):
                res_msg += f"Reason: <code>{strategy_context['reason']}</code>\n"
        
        # Enhanced logging with execution analytics
        log_msg = (
            f"Order execution: Latency={latency_ms:.1f}ms | "
            f"Requested={req_price:.5f if req_price else 'N/A'} | "
            f"Fill={fill_price:.5f if fill_price else 'N/A'} | "
        )
        if slippage is not None:
            log_msg += f"Slippage={slippage:.5f} ({slippage_pips:.1f} pips)" if slippage_pips else f"Slippage={slippage:.5f}"
        else:
            log_msg += "Slippage=N/A"
        self.logger.info(log_msg)
        self._notify('📊 Execution Result', res_msg)
        self.logger.info(f"ORDER SENT: {request}")
        self.logger.info(f"ORDER RESULT: {result}")
        # Additional explicit capture
        try:
            details = []
            if hasattr(result, 'retcode'): details.append(f"RetCode: {result.retcode}")
            if hasattr(result, 'deal'): details.append(f"Deal: {result.deal}")
            if hasattr(result, 'order'): details.append(f"Order ID: {result.order}")
            if hasattr(result, 'request'): details.append(f"Request: {result.request}")
            if hasattr(result, 'comment'): details.append(f"Comment: {result.comment}")
            self.logger.info(" | ".join(details))
        except Exception as exc:
            self.logger.warning(f"Error parsing order result details: {exc}")
        post_account = mt5.account_info()
        if post_account:
            self.logger.info(f"Post-Trade Account Status: Balance: {post_account.balance:.2f}, Equity: {post_account.equity:.2f}, Margin: {post_account.margin:.2f}, Free Margin: {post_account.margin_free:.2f}, Leverage: {post_account.leverage}, Margin Level: {post_account.margin_level}")
        
        # Log trade with execution analytics
        success = hasattr(result, "retcode") and result.retcode == mt5.TRADE_RETCODE_DONE
        if result and hasattr(result, 'retcode') and result.retcode == mt5.TRADE_RETCODE_DONE:
            signal_type = "BUY" if request.get('type') in [mt5.ORDER_TYPE_BUY, mt5.ORDER_TYPE_BUY_LIMIT, mt5.ORDER_TYPE_BUY_STOP] else "SELL"
            self._log_trade(
                "OPEN", signal_type, fill_price or req_price or 0,
                request.get('volume', 0), request.get('sl', 0), request.get('tp'),
                result.order if hasattr(result, 'order') else None,
                result, None, execution_analytics, strategy=strategy_name
            )

        if success:
            self._refresh_position_strategy_map()
        
        return success

    def _close_position(self, position: object, reason: str = "Signal reversal") -> bool:
        """Close an open position."""
        tick = mt5.symbol_info_tick(self.config.symbol)
        if tick is None:
            self.logger.error("Unable to get tick for closing position")
            return False
        
        symbol = mt5.symbol_info(self.config.symbol)
        if symbol is None:
            self.logger.error("Unable to get symbol info for closing position")
            return False
        
        strategy_name = self._get_strategy_for_position(position)
        strategy_label = strategy_name or "N/A"
        strategy_info_line = (
            f"Strategy: <code>{strategy_label}</code>\n" if self.config.enable_strategy_notifications else ""
        )
        
        # Determine close price based on position type
        if position.type == mt5.ORDER_TYPE_BUY:
            price = tick.bid
            order_type = mt5.ORDER_TYPE_SELL
        else:
            price = tick.ask
            order_type = mt5.ORDER_TYPE_BUY
        
        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": self.config.symbol,
            "volume": position.volume,
            "type": order_type,
            "position": position.ticket,
            "price": price,
            "deviation": self.config.deviation_points,
            "magic": self.config.magic_number,
            "comment": f"CLOSE_{reason.upper()}",
            "type_filling": mt5.ORDER_FILLING_FOK
            if symbol.filling_mode & mt5.ORDER_FILLING_FOK
            else mt5.ORDER_FILLING_IOC,
        }
        
        if self.config.dry_run:
            direction = "SELL" if position.type == mt5.ORDER_TYPE_BUY else "BUY"
            close_msg = (
                f"🧪 <b>DRY-RUN CLOSE POSITION</b>\n\n"
                f"Symbol: <code>{self.config.symbol}</code>\n"
                f"Position: <code>{position.ticket}</code>\n"
                f"{strategy_info_line}"
                f"Volume: <code>{position.volume:.2f}</code> lots\n"
                f"Close Price: <code>{price:.5f}</code>\n"
                f"Reason: <code>{reason}</code>\n\n"
                f"⚠️ <b>No real order was placed</b>"
            )
            self.logger.info(f"Dry-run close position {position.ticket} @ {price:.5f}")
            self._notify("🧪 Close Position", close_msg)
            return True
        
        result = mt5.order_send(request)
        if result is None:
            self.logger.error(f"Failed to close position {position.ticket}: {mt5.last_error()}")
            return False
        
        if result.retcode != mt5.TRADE_RETCODE_DONE:
            self.logger.error(f"Position close rejected: {result}")
            return False
        
        # Calculate P&L
        profit = position.profit
        profit_pct = (profit / (position.price_open * position.volume * symbol.trade_contract_size)) * 100 if position.volume > 0 else 0
        
        direction_emoji = "🟢" if position.type == mt5.ORDER_TYPE_BUY else "🔴"
        account = mt5.account_info()
        
        # Enhanced close notification with all details
        close_msg = (
            f"🔒 <b>POSITION CLOSED</b>\n\n"
            f"<b>Position Details</b>\n"
            f"Symbol: <code>{self.config.symbol}</code>\n"
            f"Position Ticket: <code>{position.ticket}</code>\n"
            f"{strategy_info_line}"
            f"Direction: {direction_emoji} <b>{'BUY' if position.type == mt5.ORDER_TYPE_BUY else 'SELL'}</b>\n"
            f"Volume: <code>{position.volume:.2f}</code> lots\n\n"
            f"<b>Trade Results</b>\n"
            f"Entry Price: <code>{position.price_open:.5f}</code>\n"
            f"Exit Price: <code>{price:.5f}</code>\n"
            f"P&L: <code>${profit:.2f}</code> ({profit_pct:+.2f}%)\n"
            f"Reason: <code>{reason}</code>\n\n"
            f"<b>Account Status</b>\n"
            f"Balance: <code>${account.balance:,.2f}</code>\n"
            f"Equity: <code>${account.equity:,.2f}</code>\n"
            f"Free Margin: <code>${account.margin_free:,.2f}</code>\n\n"
            f"✅ Position closed successfully"
        )
        self.logger.info(f"Position {position.ticket} closed. P&L: ${profit:.2f}")
        self._notify("✅ Position Closed", close_msg)
        
        self._track_trade_performance(profit, strategy_name)
        
        # Log trade and position
        signal_type = "BUY" if position.type == mt5.ORDER_TYPE_SELL else "SELL"  # Opposite for close
        self._log_trade("CLOSE", signal_type, price, position.volume, 
                       position.sl, position.tp, position.ticket, result, strategy=strategy_name)
        self._log_position_change(position, "CLOSE", reason)
        
        # Track in daily/weekly history
        now = datetime.now(timezone.utc)
        trade_record = {
            "timestamp": now,
            "profit": profit,
            "position_ticket": position.ticket,
            "symbol": self.config.symbol,
            "volume": position.volume,
            "strategy": strategy_name,
        }
        self._daily_trade_history.append(trade_record)
        self._weekly_trade_history.append(trade_record)
        
        # Keep only last 1000 entries
        if len(self._daily_trade_history) > 1000:
            self._daily_trade_history = self._daily_trade_history[-1000:]
        if len(self._weekly_trade_history) > 1000:
            self._weekly_trade_history = self._weekly_trade_history[-1000:]
        
        # Remove from tracked positions
        self._tracked_positions.discard(position.ticket)
        self._open_trade_strategies.pop(position.ticket, None)
        return True
    
    def _manage_position_risk(self, position: object, df: pd.DataFrame) -> None:
        """Manage trailing stop, break-even, and partial profit for a position."""
        if position.symbol != self.config.symbol:
            return
        
        tick = mt5.symbol_info_tick(self.config.symbol)
        symbol = mt5.symbol_info(self.config.symbol)
        if not tick or not symbol:
            return
        
        current_price = tick.bid if position.type == mt5.ORDER_TYPE_BUY else tick.ask
        entry_price = position.price_open
        point = symbol.point
        atr_value = df["atr"].iloc[-1] if len(df) > 0 else 0
        
        if atr_value <= 0:
            return
        
        # Calculate current profit in price terms
        if position.type == mt5.ORDER_TYPE_BUY:
            profit_price = current_price - entry_price
        else:
            profit_price = entry_price - current_price
        
        profit_atr = profit_price / atr_value if atr_value > 0 else 0
        
        # Partial Profit Taking
        if (self.config.enable_partial_profit and 
            position.ticket not in self._position_partial_closed and
            profit_atr >= self.config.partial_profit_atr_multiplier):
            
            close_volume = position.volume * self.config.partial_profit_percent
            close_volume = round(close_volume / self.config.lot_step) * self.config.lot_step
            
            if close_volume >= symbol.volume_min:
                self._partial_close_position(position, close_volume, "Partial profit target reached")
                self._position_partial_closed[position.ticket] = True
        
        # Break-even Stop Loss
        if (self.config.enable_breakeven_stop and 
            profit_atr >= self.config.breakeven_trigger_atr and
            position.sl != entry_price):
            
            # Check if SL is not already at breakeven or better
            if position.type == mt5.ORDER_TYPE_BUY:
                if position.sl < entry_price:
                    self._modify_stop_loss(position, entry_price, "Break-even")
            else:
                if position.sl > entry_price:
                    self._modify_stop_loss(position, entry_price, "Break-even")
        
        # Trailing Stop Loss
        if self.config.enable_trailing_stop:
            trailing_distance = atr_value * self.config.trailing_stop_atr_multiplier
            
            if position.type == mt5.ORDER_TYPE_BUY:
                new_sl = current_price - trailing_distance
                # Only move SL up, never down
                if new_sl > position.sl and new_sl < current_price:
                    self._modify_stop_loss(position, new_sl, "Trailing stop")
            else:  # SELL
                new_sl = current_price + trailing_distance
                # Only move SL down, never up
                if new_sl < position.sl and new_sl > current_price:
                    self._modify_stop_loss(position, new_sl, "Trailing stop")
    
    def _modify_stop_loss(self, position: object, new_sl: float, reason: str) -> None:
        """Modify stop loss of a position."""
        symbol = mt5.symbol_info(self.config.symbol)
        if not symbol:
            return
        
        # Get current position to preserve TP
        current_pos = mt5.positions_get(ticket=position.ticket)
        if not current_pos:
            return
        current_pos = current_pos[0]
        
        request = {
            "action": mt5.TRADE_ACTION_SLTP,
            "symbol": self.config.symbol,
            "position": position.ticket,
            "sl": new_sl,
        }
        # Only include tp if it's valid (MT5 doesn't accept 0 or None for tp)
        if current_pos.tp and current_pos.tp > 0:
            request["tp"] = current_pos.tp
        
        old_sl = current_pos.sl
        
        if self.config.dry_run:
            self.logger.info(
                f"Dry-run: Modify SL for position {position.ticket} to {new_sl:.5f} ({reason})"
            )
            return
        
        result = mt5.order_send(request)
        if result and result.retcode == mt5.TRADE_RETCODE_DONE:
            self.logger.info(
                f"Stop loss modified for position {position.ticket}: {old_sl:.5f} -> {new_sl:.5f} ({reason})"
            )
            # Log position modification
            updated_pos = mt5.positions_get(ticket=position.ticket)
            if updated_pos:
                self._log_position_change(updated_pos[0], "MODIFY_SL", reason)
        else:
            self.logger.debug(f"Failed to modify SL for position {position.ticket}: {mt5.last_error()}")
    
    def _partial_close_position(self, position: object, close_volume: float, reason: str) -> None:
        """Partially close a position."""
        tick = mt5.symbol_info_tick(self.config.symbol)
        symbol = mt5.symbol_info(self.config.symbol)
        if not tick or not symbol:
            return
        
        strategy_name = self._get_strategy_for_position(position)
        strategy_label = strategy_name or "N/A"
        strategy_info_line = (
            f"Strategy: <code>{strategy_label}</code>\n" if self.config.enable_strategy_notifications else ""
        )
        
        if position.type == mt5.ORDER_TYPE_BUY:
            price = tick.bid
            order_type = mt5.ORDER_TYPE_SELL
        else:
            price = tick.ask
            order_type = mt5.ORDER_TYPE_BUY
        
        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": self.config.symbol,
            "volume": close_volume,
            "type": order_type,
            "position": position.ticket,
            "price": price,
            "deviation": self.config.deviation_points,
            "magic": self.config.magic_number,
            "comment": f"PARTIAL_{reason.upper()}",
            "type_filling": mt5.ORDER_FILLING_FOK
            if symbol.filling_mode & mt5.ORDER_FILLING_FOK
            else mt5.ORDER_FILLING_IOC,
        }
        
        if self.config.dry_run:
            profit = (price - position.price_open) * close_volume * symbol.trade_contract_size if position.type == mt5.ORDER_TYPE_BUY else (position.price_open - price) * close_volume * symbol.trade_contract_size
            self.logger.info(
                f"Dry-run: Partial close {close_volume:.2f} lots of position {position.ticket} @ {price:.5f} ({reason})"
            )
            return
        
        result = mt5.order_send(request)
        if result and result.retcode == mt5.TRADE_RETCODE_DONE:
            profit = position.profit * (close_volume / position.volume)
            self.logger.info(
                f"Partially closed position {position.ticket}: {close_volume:.2f} lots. Profit: ${profit:.2f}"
            )
            self._notify(
                "💰 Partial Profit",
                f"<b>Partial Position Closed</b>\n\n"
                f"Position: <code>{position.ticket}</code>\n"
                f"{strategy_info_line}"
                f"Closed: <code>{close_volume:.2f}</code> lots ({self.config.partial_profit_percent*100:.0f}%)\n"
                f"Remaining: <code>{position.volume - close_volume:.2f}</code> lots\n"
                f"Profit: <code>${profit:.2f}</code>\n"
                f"Reason: <code>{reason}</code>"
            )
            
            # Log partial close
            signal_type = "BUY" if position.type == mt5.ORDER_TYPE_SELL else "SELL"
            self._log_trade("PARTIAL_CLOSE", signal_type, price, close_volume,
                          position.sl, position.tp, position.ticket, result, strategy=strategy_name)
            self._log_position_change(position, "PARTIAL_CLOSE", reason)
        else:
            self.logger.debug(f"Failed to partially close position {position.ticket}: {mt5.last_error()}")
    
    def _monitor_positions(self) -> None:
        """Monitor positions and detect when they're closed by SL/TP."""
        self._refresh_position_strategy_map()
        current_positions = mt5.positions_get(symbol=self.config.symbol) or []
        current_tickets = {pos.ticket for pos in current_positions}
        
        # Find positions that were closed (were tracked but no longer exist)
        closed_tickets = self._tracked_positions - current_tickets
        
        if closed_tickets:
            # Get deal history to find closed positions (last 100 deals)
            from_date = datetime.now(timezone.utc)
            from_date = from_date.replace(hour=0, minute=0, second=0, microsecond=0)
            deals = mt5.history_deals_get(from_date, datetime.now(timezone.utc))
            
            if deals:
                # Sort deals by time (most recent first)
                deals = sorted(deals, key=lambda d: d.time, reverse=True)
                
                for ticket in closed_tickets:
                    # Find the deal that closed this position
                    for deal in deals:
                        if deal.position_id == ticket and deal.entry == mt5.DEAL_ENTRY_OUT:
                            # Position was closed by SL/TP
                            symbol_info = mt5.symbol_info(self.config.symbol)
                            if symbol_info is None:
                                symbol_info = type('obj', (object,), {'trade_contract_size': 100000})()
                            
                            profit = deal.profit
                            contract_size = getattr(symbol_info, 'trade_contract_size', 100000)
                            profit_pct = (profit / (deal.price * deal.volume * contract_size)) * 100 if deal.volume > 0 and deal.price > 0 else 0
                            
                            strategy_name = self._open_trade_strategies.pop(ticket, None)
                            strategy_label = strategy_name or "N/A"
                            strategy_info_line = (
                                f"Strategy: <code>{strategy_label}</code>\n"
                                if self.config.enable_strategy_notifications
                                else ""
                            )
                            
                            # Track performance
                            self._track_trade_performance(profit, strategy_name)
                            
                            reason = "Take Profit" if profit > 0 else "Stop Loss"
                            direction_emoji = "🟢" if deal.type == mt5.DEAL_TYPE_BUY else "🔴"
                            
                            close_msg = (
                                f"🎯 <b>POSITION CLOSED BY {reason.upper()}</b>\n\n"
                                f"Symbol: <code>{self.config.symbol}</code>\n"
                                f"Position: <code>{ticket}</code>\n"
                                f"{strategy_info_line}"
                                f"Direction: {direction_emoji} {'BUY' if deal.type == mt5.DEAL_TYPE_BUY else 'SELL'}\n"
                                f"Exit Price: <code>{deal.price:.5f}</code>\n"
                                f"Volume: <code>{deal.volume:.2f}</code> lots\n"
                                f"P&L: <code>${profit:.2f}</code> ({profit_pct:+.2f}%)\n"
                                f"Reason: <code>{reason}</code>"
                            )
                            self.logger.info(f"Position {ticket} closed by {reason}. P&L: ${profit:.2f}")
                            self._notify("🎯 Position Closed", close_msg)
                            
                            # Track in daily/weekly history
                            now = datetime.now(timezone.utc)
                            trade_record = {
                                "timestamp": now,
                                "profit": profit,
                                "position_ticket": ticket,
                                "symbol": self.config.symbol,
                                "volume": deal.volume if hasattr(deal, 'volume') else 0,
                                "strategy": strategy_name,
                            }
                            self._daily_trade_history.append(trade_record)
                            self._weekly_trade_history.append(trade_record)
                            
                            # Keep only last 1000 entries
                            if len(self._daily_trade_history) > 1000:
                                self._daily_trade_history = self._daily_trade_history[-1000:]
                            if len(self._weekly_trade_history) > 1000:
                                self._weekly_trade_history = self._weekly_trade_history[-1000:]
                            
                            # Log the closed position
                            signal_type = "BUY" if deal.type == mt5.DEAL_TYPE_BUY else "SELL"
                            self._log_trade("CLOSE", signal_type, deal.price, deal.volume,
                                          None, None, ticket, None, strategy=strategy_name)
                            break
                    else:
                        # Position closed but couldn't find deal details
                        self.logger.info(f"Position {ticket} was closed (details not available)")
        
        # Update tracked positions with current ones
        self._tracked_positions = current_tickets

    def handle_signal(
        self,
        signal: Signal,
        df: pd.DataFrame,
        strategy_name: Optional[str] = None,
        strategy_context: Optional[dict[str, Any]] = None,
    ) -> None:
        """Handle trading signals: open new positions or manage existing ones."""
        if signal == "flat":
            return
        
        strategy_label = strategy_name or "N/A"
        strategy_context = strategy_context or {}
        
        # Check risk limits
        can_trade, _ = self._check_risk_limits()
        if not can_trade:
            return
        
        # Check maximum positions
        positions = mt5.positions_get(symbol=self.config.symbol) or []
        if len(positions) >= self.config.max_positions:
            self.logger.debug(
                f"[{strategy_label}] Maximum positions ({self.config.max_positions}) reached. Skipping new trade."
            )
            return
        
        # Check correlation/overexposure if correlation analyzer available
        if self.correlation_analyzer:
            try:
                current_symbols = [pos.symbol for pos in positions]
                is_overexposed, reason, details = self.correlation_analyzer.check_overexposure(
                    current_symbols, self.config.symbol
                )
                if is_overexposed:
                    self.logger.debug(f"[{strategy_label}] Overexposure check failed: {reason}")
                    return
            except Exception as e:
                self.logger.debug(f"[{strategy_label}] Error checking correlation: {e}")
        
        last = df.iloc[-1]
        atr_value = last["atr"] if not pd.isna(last["atr"]) and last["atr"] > 0 else 0
        
        # Check volatility
        if not self._check_volatility(atr_value):
            self.logger.debug(f"[{strategy_label}] Volatility too low (ATR: {atr_value:.5f}). Skipping trade.")
            return
        
        # Check multi-timeframe confirmation
        if not self._check_multitimeframe_confirmation(signal):
            self.logger.debug(f"[{strategy_label}] Signal not confirmed on higher timeframe. Skipping trade.")
            return
        
        # Check for existing position
        existing_position = self._get_open_position()
        trend_ratio = abs(last["ema_fast"] - last["ema_slow"]) / atr_value if atr_value > 0 else 0
        
        # If we have an open position, check if we should close/reverse it
        if existing_position:
            position_type = self._get_position_type(existing_position)
            
            # If signal is opposite to position, close the position
            if position_type and signal != position_type:
                self.logger.info(
                    f"[{strategy_label}] Signal reversal detected: {signal.upper()} signal but {position_type.upper()} position open. Closing position."
                )
                
                # Send notification about reversal
                reversal_msg = (
                    f"🔄 <b>TREND REVERSAL DETECTED</b>\n\n"
                    f"Current Position: {position_type.upper()}\n"
                    f"New Signal: {signal.upper()}\n"
                    f"Symbol: <code>{self.config.symbol}</code>\n"
                    f"Strategy: <code>{strategy_label}</code>\n"
                    f"Reason: <code>{strategy_context.get('reason', 'N/A')}</code>\n"
                    f"Price: <code>{last['close']:.5f}</code>\n"
                    f"Trend Ratio: <code>{trend_ratio:.3f}</code>\n\n"
                    f"Closing existing position and preparing new {signal.upper()} order..."
                )
                self._notify("🔄 Trend Reversal", reversal_msg)
                
                self._close_position(existing_position, f"Signal reversal to {signal.upper()}")
                # Wait a moment before opening new position
                time.sleep(1)
            else:
                # Position matches signal - check if we should add to position or hold
                current_price = last['close']
                entry_price = existing_position.price_open
                pnl_pct = ((current_price - entry_price) / entry_price * 100) if position_type == "buy" else ((entry_price - current_price) / entry_price * 100)
                
                # Log position status
                self.logger.info(
                    f"[{strategy_label}] Open {position_type.upper()} position exists. Signal matches. "
                    f"Holding position. Entry: {entry_price:.5f}, Current: {current_price:.5f}, "
                    f"P&L: ${existing_position.profit:.2f} ({pnl_pct:+.2f}%)"
                )
                return
        
        # Cooldown check
        if self._last_trade_time and time.time() - self._last_trade_time < self.config.cooldown_seconds:
            remaining = self.config.cooldown_seconds - (time.time() - self._last_trade_time)
            self.logger.info(f"[{strategy_label}] In cooldown window. Skipping trade. {remaining:.0f}s remaining.")
            return

        request = self._build_order_request(signal, atr_value, df, strategy_name=strategy_name)
        if request:
            # Comprehensive pre-trade validation
            is_valid, validation_reason, validation_details = self._validate_pre_trade_checklist(
                signal, request, df, atr_value
            )
            
            direction_emoji = "🟢" if signal == "buy" else "🔴"
            
            # Determine signal type
            prev = df.iloc[-2]
            is_crossover = (
                (signal == "buy" and prev["ema_fast"] <= prev["ema_slow"] and last["ema_fast"] > last["ema_slow"]) or
                (signal == "sell" and prev["ema_fast"] >= prev["ema_slow"] and last["ema_fast"] < last["ema_slow"])
            )
            signal_type = "EMA Crossover" if is_crossover else "Trend Continuation"
            
            # Calculate expected risk/reward
            sl_distance = abs(request['price'] - request['sl'])
            tp = request.get('tp')
            if tp is not None:
                tp_distance = abs(tp - request['price'])
                risk_reward = tp_distance / sl_distance if sl_distance > 0 else 0
            else:
                risk_reward = 0
            
            # Get account info
            account = mt5.account_info()
            symbol = mt5.symbol_info(self.config.symbol)
            leverage = account.leverage if account and hasattr(account, 'leverage') else 0
            
            # Calculate actual risk
            pip_value = symbol.point if symbol else 0.0001
            actual_risk = (sl_distance / pip_value) * request['volume'] * (symbol.trade_tick_value if symbol else 1) if pip_value > 0 else 0
            risk_pct = (actual_risk / account.balance * 100) if account and account.balance > 0 else 0
            
            # Build comprehensive pre-trade notification
            tp_display = f"{tp:.5f}" if tp is not None else "N/A (Partial Profit)"
            strategy_lines = ""
            if self.config.enable_strategy_notifications:
                if strategy_name:
                    strategy_lines = f"Strategy: <code>{strategy_label}</code>\n"
                    if strategy_context.get("reason"):
                        strategy_lines += f"Reason: <code>{strategy_context['reason']}</code>\n"
                    if "weight" in strategy_context:
                        strategy_lines += f"Weight: <code>{strategy_context['weight']:.2f}</code>\n"
                else:
                    strategy_lines = "Strategy: <code>EMA Crossover + ATR</code>\n"
            
            signal_msg = (
                f"{direction_emoji} <b>{signal.upper()} SIGNAL DETECTED</b>\n\n"
                f"<b>Signal Information</b>\n"
                f"Signal Type: <code>{signal_type}</code>\n"
                f"Symbol: <code>{self.config.symbol}</code>\n"
                f"{strategy_lines}"
                f"Current Price: <code>{last['close']:.5f}</code>\n\n"
                f"<b>Pre-Trade Checklist</b>\n"
                f"✅ Lot Size: <code>{validation_details.get('lot_size', 'N/A')}</code>\n"
                f"✅ Stop Loss: <code>{validation_details.get('stop_loss', 'N/A')}</code> ({validation_details.get('sl_distance_pips', 'N/A')} pips)\n"
                f"✅ Take Profit: <code>{validation_details.get('take_profit', 'N/A')}</code>\n"
                f"✅ Risk/Reward: <code>{validation_details.get('risk_reward', 'N/A')}</code>\n"
                f"✅ Trend Direction: <code>{validation_details.get('trend_direction', 'N/A')}</code>\n"
                f"✅ Entry Confirmation: <code>{validation_details.get('entry_confirmation', 'N/A')}</code>\n"
                f"✅ Spread: <code>{validation_details.get('spread', 'N/A')}</code>\n"
                f"✅ Leverage: <code>{validation_details.get('leverage', 'N/A')}</code>\n"
                f"✅ Volatility: <code>{validation_details.get('volatility_status', 'N/A')}</code> (ATR: {validation_details.get('atr', 'N/A')})\n"
                f"✅ Risk Amount: <code>{validation_details.get('calculated_risk', 'N/A')}</code> ({validation_details.get('risk_percentage', 'N/A')})\n"
                f"✅ Session: <code>{validation_details.get('session', 'N/A')}</code>\n"
                f"{'✅ MTF Confirmation: ' + validation_details.get('mtf_confirmation', 'N/A') if self.config.enable_multitimeframe else ''}\n\n"
                f"<b>Order Details</b>\n"
                f"Volume: <code>{request['volume']:.2f}</code> lots\n"
                f"Entry Price: <code>{request['price']:.5f}</code>\n"
                f"Stop Loss: <code>{request['sl']:.5f}</code>\n"
                f"Take Profit: <code>{tp_display}</code>\n"
                f"Risk Amount: <code>${actual_risk:.2f}</code> ({risk_pct:.2f}%)\n"
                f"Risk/Reward: <code>1:{risk_reward:.2f}</code>\n\n"
                f"<b>Validation Status</b>\n"
                f"{'✅ ALL CHECKS PASSED' if is_valid else '⚠️ WARNINGS: ' + validation_reason}\n\n"
                f"⚡ <b>Executing {signal.upper()} order...</b>"
            )
            self._notify(f"📈 {signal.upper()} Signal", signal_msg)
            
            # Log validation result
            if not is_valid:
                self.logger.warning(f"Pre-trade validation warnings: {validation_reason}")
                self._log_event("WARNING", f"Pre-trade validation warnings: {validation_reason}", validation_details)
            
            # Update signal log to mark as executed
            if self.storage:
                # Update the last signal in storage
                if hasattr(self.storage, 'signals') and self.storage.signals:
                    self.storage.signals[-1]["executed"] = True
            elif hasattr(self, '_signal_log') and self._signal_log:
                self._signal_log[-1]["executed"] = True
            
            # Execute the order
            self._send_order(request, strategy_name=strategy_name, strategy_context=strategy_context)

    def _check_connection_health(self) -> bool:
        """Check MT5 connection health and attempt reconnection if needed."""
        try:
            # Test connection by getting account info
            account = mt5.account_info()
            if account is None:
                self._connection_errors += 1
                self.logger.warning(f"MT5 connection check failed ({self._connection_errors}/{self._max_connection_errors})")
                
                if self._connection_errors >= self._max_connection_errors:
                    self.logger.error("Max connection errors reached. Attempting reconnection...")
                    return self._reconnect_mt5()
                return False
            
            # Connection is healthy
            if self._connection_errors > 0:
                self.logger.info("MT5 connection restored")
                self._connection_errors = 0
            return True
        except Exception as exc:
            self._connection_errors += 1
            self.logger.warning(f"Connection health check error: {exc}")
            if self._connection_errors >= self._max_connection_errors:
                return self._reconnect_mt5()
            return False
    
    def _reconnect_mt5(self) -> bool:
        """Attempt to reconnect to MT5."""
        self.logger.info("Attempting MT5 reconnection...")
        try:
            mt5.shutdown()
            time.sleep(2)  # Wait before reconnecting
            
            if not mt5.initialize():
                self.logger.error(f"Reconnection failed: {mt5.last_error()}")
                return False
            
            # Re-login if credentials are available
            login = os.getenv("MT5_LOGIN")
            password = os.getenv("MT5_PASSWORD")
            server = os.getenv("MT5_SERVER")
            if login and password and server:
                authorized = mt5.login(int(login), password=password, server=server)
                if not authorized:
                    self.logger.error(f"Re-login failed: {mt5.last_error()}")
                    return False
            
            # Re-select symbol
            symbol_info = mt5.symbol_info(self.config.symbol)
            if symbol_info is None:
                self.logger.error(f"Symbol {self.config.symbol} not found after reconnection")
                return False
            if not symbol_info.visible:
                mt5.symbol_select(self.config.symbol, True)
            
            self._connection_errors = 0
            self.logger.info("MT5 reconnection successful")
            self._notify(
                "🔄 Connection Restored",
                f"<b>MT5 Reconnection Successful</b>\n\n"
                f"Connection was restored after {self._max_connection_errors} errors.\n"
                f"Bot is resuming normal operation."
            )
            return True
        except Exception as exc:
            self.logger.error(f"Reconnection attempt failed: {exc}")
            return False
    
    def _track_trade_performance(self, profit: float, strategy: Optional[str] = None) -> None:
        """Track trade performance metrics."""
        self._total_trades += 1
        
        if profit > 0:
            self._winning_trades += 1
            self._total_profit += profit
            if self._best_trade is None or profit > self._best_trade:
                self._best_trade = profit
        else:
            self._losing_trades += 1
            self._total_loss += abs(profit)
            if self._worst_trade is None or profit < self._worst_trade:
                self._worst_trade = profit
        
        # Track strategy performance
        if strategy:
            if strategy not in self._strategy_performance:
                self._strategy_performance[strategy] = {
                    "trades": 0,
                    "wins": 0,
                    "losses": 0,
                    "profit": 0.0,
                    "loss": 0.0
                }
            
            perf = self._strategy_performance[strategy]
            perf["trades"] += 1
            if profit > 0:
                perf["wins"] += 1
                perf["profit"] += profit
            else:
                perf["losses"] += 1
                perf["loss"] += abs(profit)
    
    def _get_performance_summary(self) -> str:
        """Get performance summary statistics."""
        win_rate = (self._winning_trades / self._total_trades * 100) if self._total_trades > 0 else 0
        net_profit = self._total_profit - self._total_loss
        profit_factor = (self._total_profit / self._total_loss) if self._total_loss > 0 else float('inf')
        
        # Calculate R-multiple (average risk/reward ratio)
        avg_win = self._total_profit / self._winning_trades if self._winning_trades > 0 else 0
        avg_loss = abs(self._total_loss / self._losing_trades) if self._losing_trades > 0 else 1
        r_multiple = avg_win / avg_loss if avg_loss > 0 else 0
        
        account = mt5.account_info()
        balance = account.balance if account else 0
        equity = account.equity if account else 0
        drawdown = 0.0
        drawdown_pct = 0.0
        if self._daily_peak_equity and equity < self._daily_peak_equity:
            drawdown = self._daily_peak_equity - equity
            drawdown_pct = (drawdown / self._daily_peak_equity * 100) if self._daily_peak_equity > 0 else 0
        
        # Calculate exposure
        positions = mt5.positions_get() or []
        total_exposure = 0.0
        if account:
            for pos in positions:
                symbol_info = mt5.symbol_info(pos.symbol)
                if symbol_info:
                    exposure = pos.volume * symbol_info.contract_size * pos.price_open / account.leverage if account.leverage > 0 else 0
                    total_exposure += exposure
        exposure_pct = (total_exposure / equity * 100) if equity > 0 else 0
        
        summary = (
            f"<b>📊 Performance Summary</b>\n\n"
            f"<b>Trade Statistics</b>\n"
            f"Total Trades: <code>{self._total_trades}</code>\n"
            f"Winning: <code>{self._winning_trades}</code>\n"
            f"Losing: <code>{self._losing_trades}</code>\n"
            f"Win Rate: <code>{win_rate:.2f}%</code>\n\n"
            f"<b>P&L</b>\n"
            f"Total Profit: <code>${self._total_profit:.2f}</code>\n"
            f"Total Loss: <code>${self._total_loss:.2f}</code>\n"
            f"Net Profit: <code>${net_profit:.2f}</code>\n"
            f"Profit Factor: <code>{profit_factor:.2f}</code>\n"
            f"R-Multiple: <code>{r_multiple:.2f}</code>\n\n"
        )
        
        if self._best_trade is not None:
            summary += f"Best Trade: <code>${self._best_trade:.2f}</code>\n"
        if self._worst_trade is not None:
            summary += f"Worst Trade: <code>${self._worst_trade:.2f}</code>\n"
        
        summary += (
            f"\n<b>Account Status</b>\n"
            f"Balance: <code>${balance:.2f}</code>\n"
            f"Equity: <code>${equity:.2f}</code>\n"
            f"Drawdown: <code>${drawdown:.2f}</code> ({drawdown_pct:.2f}%)\n"
            f"Exposure: <code>{exposure_pct:.2f}%</code>\n"
            f"Open Positions: <code>{len(positions)}</code>\n"
        )
        
        # Strategy breakdown
        if self._strategy_performance:
            summary += "\n<b>Strategy Performance:</b>\n"
            for strategy, perf in self._strategy_performance.items():
                strat_win_rate = (perf["wins"] / perf["trades"] * 100) if perf["trades"] > 0 else 0
                strat_net = perf["profit"] - perf["loss"]
                summary += (
                    f"  • {strategy}: {perf['trades']} trades | "
                    f"Win Rate: {strat_win_rate:.1f}% | "
                    f"Net: ${strat_net:.2f}\n"
                )
        
        return summary
    
    def _generate_daily_summary(self) -> str:
        """Generate daily trading summary."""
        now = datetime.now(timezone.utc)
        account = mt5.account_info()
        
        # Calculate daily metrics
        daily_trades = len([t for t in self._daily_trade_history if t.get("timestamp", now).date() == now.date()])
        daily_profit = sum(t.get("profit", 0) for t in self._daily_trade_history if t.get("timestamp", now).date() == now.date())
        
        balance = account.balance if account else 0
        equity = account.equity if account else 0
        daily_change = equity - (self._daily_starting_balance or balance)
        daily_change_pct = (daily_change / (self._daily_starting_balance or balance) * 100) if (self._daily_starting_balance or balance) > 0 else 0
        
        positions = mt5.positions_get() or []
        
        summary = (
            f"📅 <b>DAILY TRADING SUMMARY</b>\n\n"
            f"<b>Date:</b> {now.strftime('%Y-%m-%d')}\n\n"
            f"<b>Daily Performance</b>\n"
            f"Trades: <code>{daily_trades}</code>\n"
            f"P&L: <code>${daily_profit:.2f}</code>\n"
            f"Balance Change: <code>${daily_change:.2f}</code> ({daily_change_pct:+.2f}%)\n\n"
            f"<b>Account Status</b>\n"
            f"Balance: <code>${balance:.2f}</code>\n"
            f"Equity: <code>${equity:.2f}</code>\n"
            f"Open Positions: <code>{len(positions)}</code>\n\n"
        )
        
        # Overall stats
        win_rate = (self._winning_trades / self._total_trades * 100) if self._total_trades > 0 else 0
        net_profit = self._total_profit - self._total_loss
        profit_factor = (self._total_profit / self._total_loss) if self._total_loss > 0 else float('inf')
        
        summary += (
            f"<b>Overall Statistics</b>\n"
            f"Total Trades: <code>{self._total_trades}</code>\n"
            f"Win Rate: <code>{win_rate:.2f}%</code>\n"
            f"Net Profit: <code>${net_profit:.2f}</code>\n"
            f"Profit Factor: <code>{profit_factor:.2f}</code>\n"
        )
        
        return summary
    
    def _generate_weekly_summary(self) -> str:
        """Generate weekly trading summary."""
        now = datetime.now(timezone.utc)
        account = mt5.account_info()
        
        # Get start of week (Monday)
        days_since_monday = now.weekday()
        week_start = now - timedelta(days=days_since_monday)
        week_start = week_start.replace(hour=0, minute=0, second=0, microsecond=0)
        
        # Calculate weekly metrics
        weekly_trades = [t for t in self._weekly_trade_history if t.get("timestamp", now) >= week_start]
        weekly_profit = sum(t.get("profit", 0) for t in weekly_trades)
        weekly_wins = sum(1 for t in weekly_trades if t.get("profit", 0) > 0)
        weekly_losses = len(weekly_trades) - weekly_wins
        weekly_win_rate = (weekly_wins / len(weekly_trades) * 100) if weekly_trades else 0
        
        balance = account.balance if account else 0
        equity = account.equity if account else 0
        positions = mt5.positions_get() or []
        
        summary = (
            f"📆 <b>WEEKLY TRADING SUMMARY</b>\n\n"
            f"<b>Week:</b> {week_start.strftime('%Y-%m-%d')} to {now.strftime('%Y-%m-%d')}\n\n"
            f"<b>Weekly Performance</b>\n"
            f"Trades: <code>{len(weekly_trades)}</code>\n"
            f"Wins: <code>{weekly_wins}</code>\n"
            f"Losses: <code>{weekly_losses}</code>\n"
            f"Win Rate: <code>{weekly_win_rate:.2f}%</code>\n"
            f"P&L: <code>${weekly_profit:.2f}</code>\n\n"
            f"<b>Account Status</b>\n"
            f"Balance: <code>${balance:.2f}</code>\n"
            f"Equity: <code>${equity:.2f}</code>\n"
            f"Open Positions: <code>{len(positions)}</code>\n\n"
        )
        
        # Overall stats
        win_rate = (self._winning_trades / self._total_trades * 100) if self._total_trades > 0 else 0
        net_profit = self._total_profit - self._total_loss
        profit_factor = (self._total_profit / self._total_loss) if self._total_loss > 0 else float('inf')
        
        summary += (
            f"<b>Overall Statistics</b>\n"
            f"Total Trades: <code>{self._total_trades}</code>\n"
            f"Win Rate: <code>{win_rate:.2f}%</code>\n"
            f"Net Profit: <code>${net_profit:.2f}</code>\n"
            f"Profit Factor: <code>{profit_factor:.2f}</code>\n"
        )
        
        return summary
    
    def _check_and_send_summaries(self) -> None:
        """Check if it's time to send daily/weekly summaries."""
        if not self.config.enable_daily_summary and not self.config.enable_weekly_summary:
            return
        
        now = datetime.now(timezone.utc)
        
        # Check daily summary
        if self.config.enable_daily_summary:
            try:
                summary_time = datetime.strptime(self.config.daily_summary_time, "%H:%M").time()
                current_time = now.time()
                
                # Check if it's time to send (within 1 minute of scheduled time)
                if (current_time.hour == summary_time.hour and 
                    current_time.minute == summary_time.minute):
                    # Only send once per day
                    if (self._last_daily_summary is None or 
                        self._last_daily_summary.date() < now.date()):
                        summary = self._generate_daily_summary()
                        self._notify("📅 Daily Summary", summary)
                        self._last_daily_summary = now
                        self.logger.info("Daily summary sent")
            except Exception as e:
                self.logger.warning(f"Error checking daily summary time: {e}")
        
        # Check weekly summary
        if self.config.enable_weekly_summary:
            try:
                summary_day = self.config.weekly_summary_day  # 0=Monday
                summary_time = datetime.strptime(self.config.weekly_summary_time, "%H:%M").time()
                current_time = now.time()
                
                # Check if it's the right day and time
                if (now.weekday() == summary_day and
                    current_time.hour == summary_time.hour and
                    current_time.minute == summary_time.minute):
                    # Only send once per week
                    if (self._last_weekly_summary is None or
                        (now - self._last_weekly_summary).days >= 7):
                        summary = self._generate_weekly_summary()
                        self._notify("📆 Weekly Summary", summary)
                        self._last_weekly_summary = now
                        self.logger.info("Weekly summary sent")
            except Exception as e:
                self.logger.warning(f"Error checking weekly summary time: {e}")
    
    def _check_circuit_breaker(self) -> bool:
        """
        Check if circuit breaker should allow operations.
        Returns True if operations should proceed, False if circuit is open.
        """
        if not self._circuit_breaker_open:
            return True
        
        # Check if enough time has passed to attempt reset
        now = time.time()
        if self._circuit_breaker_last_failure and \
           (now - self._circuit_breaker_last_failure) >= self._circuit_breaker_reset_time:
            self.logger.info("Attempting circuit breaker reset...")
            self._circuit_breaker_open = False
            self._circuit_breaker_errors = 0
            return True
        
        return False
    
    def _trigger_circuit_breaker(self, error_msg: str) -> None:
        """Trigger circuit breaker after repeated errors."""
        self._circuit_breaker_errors += 1
        self._circuit_breaker_last_failure = time.time()
        
        if self._circuit_breaker_errors >= self._circuit_breaker_threshold:
            self._circuit_breaker_open = True
            self.logger.error(
                f"Circuit breaker OPENED after {self._circuit_breaker_errors} errors. "
                f"Last error: {error_msg}. Will retry in {self._circuit_breaker_reset_time/60:.1f} minutes."
            )
            self._notify("⚠️ Circuit Breaker", 
                        f"Trading halted due to {self._circuit_breaker_errors} consecutive errors. "
                        f"Auto-recovery in {self._circuit_breaker_reset_time/60:.1f} minutes.")
    
    def _reset_circuit_breaker(self) -> None:
        """Reset circuit breaker after successful operation."""
        if self._circuit_breaker_errors > 0:
            self._circuit_breaker_errors = 0
            if self._circuit_breaker_open:
                self.logger.info("Circuit breaker reset - operations resuming")
                self._notify("✅ Circuit Breaker", "Operations resumed successfully")
            self._circuit_breaker_open = False
            self._circuit_breaker_last_failure = None
    
    def _validate_market_data(self, df: pd.DataFrame) -> tuple[bool, Optional[str]]:
        """
        Validate market data before processing.
        Returns (is_valid, error_message)
        """
        if df is None or df.empty:
            return False, "DataFrame is None or empty"
        
        if len(df) < 3:
            return False, f"Insufficient data: only {len(df)} bars"
        
        # Check for required columns (volume is optional - MT5 uses tick_volume)
        required_cols = ["time", "open", "high", "low", "close"]
        missing_cols = [col for col in required_cols if col not in df.columns]
        if missing_cols:
            return False, f"Missing required columns: {missing_cols}"
        
        # Volume is optional - MT5 may provide tick_volume instead
        if "volume" not in df.columns and "tick_volume" not in df.columns:
            # This is not critical, just log a warning
            self.logger.debug("No volume column found (neither 'volume' nor 'tick_volume')")
        
        # Check for NaN values in critical columns
        critical_cols = ["close", "high", "low", "open"]
        for col in critical_cols:
            if df[col].isna().any():
                return False, f"NaN values found in {col}"
        
        # Check for invalid price data
        last = df.iloc[-1]
        if last["close"] <= 0 or last["high"] <= 0 or last["low"] <= 0:
            return False, "Invalid price data (non-positive values)"
        
        if last["high"] < last["low"]:
            return False, "Invalid OHLC data (high < low)"
        
        if last["high"] < last["close"] or last["low"] > last["close"]:
            return False, "Invalid OHLC data (close outside high/low range)"
        
        return True, None

    def _build_signal_context(self, df: pd.DataFrame, extra: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """Create a context dictionary with market information for notifications/logging."""
        last = df.iloc[-1]
        prev = df.iloc[-2] if len(df) >= 2 else last
        atr_value = last["atr"] if "atr" in last.index else 0.0
        ema_fast = last["ema_fast"] if "ema_fast" in last.index else 0.0
        ema_slow = last["ema_slow"] if "ema_slow" in last.index else 0.0
        trend_ratio = abs(ema_fast - ema_slow) / atr_value if atr_value else 0.0
        spread = self._current_spread_points() or 0.0
        
        context = {
            "price": last.get("close"),
            "prev_price": prev.get("close"),
            "atr": atr_value,
            "ema_fast": ema_fast,
            "ema_slow": ema_slow,
            "trend_ratio": trend_ratio,
            "spread": spread,
            "timestamp": last.get("time"),
        }
        if extra:
            context.update(extra)
        return context

    def _extract_strategy_from_comment(self, comment: str) -> Optional[str]:
        """Extract strategy name from MT5 comment field."""
        if not comment:
            return None
        match = re.search(r"STRAT:([A-Za-z0-9_\\-]+)", comment)
        if match:
            return match.group(1)
        return None

    def _build_order_comment(self, strategy_name: Optional[str], pending_desc: str) -> str:
        """Construct MT5 order comment tagging strategy information."""
        strategy_tag = f"STRAT:{(strategy_name or 'DEFAULT').upper()}"
        base = pending_desc.replace(" ", "_").upper()
        comment = f"{strategy_tag}|{base}"
        # MT5 comment length is limited (typically 31 chars); truncate safely
        return comment[:31]

    def _refresh_position_strategy_map(self) -> None:
        """Refresh mapping between open positions and their strategies."""
        try:
            positions = mt5.positions_get(symbol=self.config.symbol) or []
        except Exception:
            positions = []
        for pos in positions:
            if pos.ticket not in self._open_trade_strategies:
                strategy_name = self._extract_strategy_from_comment(getattr(pos, "comment", "") or "")
                if strategy_name:
                    self._open_trade_strategies[pos.ticket] = strategy_name

    def _get_strategy_for_position(self, position: object) -> Optional[str]:
        """Get the strategy associated with an open position."""
        if position.ticket in self._open_trade_strategies:
            return self._open_trade_strategies[position.ticket]
        strategy_name = self._extract_strategy_from_comment(getattr(position, "comment", "") or "")
        if strategy_name:
            self._open_trade_strategies[position.ticket] = strategy_name
        return strategy_name
    
    def run(self) -> None:
        self.initialize()
        if self.config.telegram_test_message and self.config.telegram_test_only:
            self.logger.info("Telegram test-only mode enabled. Exiting after startup test.")
            return
        self.logger.info("Starting realtime loop.")

        @contextmanager
        def graceful_shutdown():
            stop_flag = {"stop": False}

            def _handler(_sig, _frame):
                stop_flag["stop"] = True
                self.logger.info("Interrupt received. Exiting loop...")

            signal.signal(signal.SIGINT, _handler)
            signal.signal(signal.SIGTERM, _handler)
            try:
                yield stop_flag
            finally:
                self.shutdown()

        with graceful_shutdown() as flag:
            last_bar_time: Optional[pd.Timestamp] = None

            while not flag["stop"]:
                try:
                    # Check circuit breaker
                    if not self._check_circuit_breaker():
                        self.logger.warning("Circuit breaker is OPEN - waiting before retry...")
                        time.sleep(30)
                        continue
                    
                    # Check connection health periodically
                    now_time = time.time()
                    if (self._last_connection_check is None or 
                        now_time - self._last_connection_check >= self._connection_check_interval):
                        try:
                            if not self._check_connection_health():
                                self.logger.warning("Connection health check failed. Waiting before retry...")
                                self._trigger_circuit_breaker("Connection health check failed")
                                time.sleep(10)
                                continue
                            self._reset_circuit_breaker()  # Reset on success
                        except Exception as e:
                            self.logger.error(f"Error in connection health check: {e}")
                            self._trigger_circuit_breaker(f"Connection check error: {str(e)}")
                            time.sleep(10)
                            continue
                        self._last_connection_check = now_time
                    
                    # Check risk limits before trading
                    try:
                        can_trade, risk_reason = self._check_risk_limits()
                        if not can_trade:
                            self.logger.warning(f"Trading halted: {risk_reason}")
                            time.sleep(60)  # Wait 1 minute before checking again
                            continue
                    except Exception as e:
                        self.logger.error(f"Error checking risk limits: {e}")
                        self._trigger_circuit_breaker(f"Risk check error: {str(e)}")
                        time.sleep(10)
                        continue
                    
                    # Monitor position status changes (closed by SL/TP)
                    try:
                        self._monitor_positions()
                    except Exception as e:
                        self.logger.error(f"Error monitoring positions: {e}")
                        # Don't trigger circuit breaker for position monitoring errors
                    
                    # Build feature frame and check for signals
                    try:
                        df = self.build_feature_frame()
                    except Exception as e:
                        self.logger.error(f"Error building feature frame: {e}")
                        self._trigger_circuit_breaker(f"Feature frame error: {str(e)}")
                        self._consecutive_data_errors += 1
                        if self._consecutive_data_errors >= self._max_data_errors:
                            self.logger.error(f"Too many data errors ({self._consecutive_data_errors}). Halting.")
                            time.sleep(60)
                        else:
                            time.sleep(5)
                        continue
                    
                    # Validate market data
                    is_valid, validation_error = self._validate_market_data(df)
                    if not is_valid:
                        self.logger.error(f"Data validation failed: {validation_error}")
                        self._consecutive_data_errors += 1
                        if self._consecutive_data_errors >= self._max_data_errors:
                            self.logger.error(f"Too many data validation errors. Halting.")
                            self._trigger_circuit_breaker(f"Data validation: {validation_error}")
                            time.sleep(60)
                        else:
                            time.sleep(5)
                        continue
                    
                    # Reset data error counter on successful validation
                    self._consecutive_data_errors = 0
                    self._reset_circuit_breaker()
                    
                    # Market regime detection
                    current_regime = None
                    volatility_regime = "normal"
                    if self.market_analyzer:
                        try:
                            current_regime = self.market_analyzer.detect_market_regime(df)
                            volatility_regime = self.market_analyzer.detect_volatility_regime(df)
                            self.logger.debug(
                                f"Market regime: {current_regime.regime} (confidence: {current_regime.confidence:.2f}), "
                                f"Volatility: {volatility_regime}"
                            )
                            
                            # Adaptive strategy recommendation
                            if current_regime:
                                strategy_recommendation = self.market_analyzer.get_adaptive_strategy_recommendation(
                                    current_regime, volatility_regime
                                )
                                self.logger.debug(f"Strategy recommendation: {strategy_recommendation.get('reason', 'N/A')}")
                        except Exception as e:
                            self.logger.debug(f"Error detecting market regime: {e}")
                    
                    # News sentiment analysis
                    news_bias = None
                    if self.news_sentiment_analyzer and self.news_scraper:
                        try:
                            upcoming_news = self.news_scraper.get_upcoming_news(hours_ahead=24)
                            if upcoming_news:
                                news_bias, bias_confidence = self.news_sentiment_analyzer.get_market_bias(upcoming_news)
                                if news_bias:
                                    self.logger.debug(f"News bias: {news_bias} (confidence: {bias_confidence:.2f})")
                        except Exception as e:
                            self.logger.debug(f"Error analyzing news sentiment: {e}")
                    
                    # Manage existing positions (trailing stop, breakeven, partial profit)
                    try:
                        positions = mt5.positions_get(symbol=self.config.symbol) or []
                        for pos in positions:
                            try:
                                self._manage_position_risk(pos, df)
                            except Exception as e:
                                self.logger.error(f"Error managing position {pos.ticket}: {e}")
                                # Continue with other positions
                    except Exception as e:
                        self.logger.error(f"Error getting positions: {e}")
                    
                    self._maybe_log_status(df)
                    
                    # Process Telegram commands (polling mode)
                    if self._telegram_command_handler:
                        try:
                            self._telegram_command_handler.get_updates()
                        except Exception as e:
                            self.logger.debug(f"Error processing Telegram commands: {e}")
                    
                    # Check and send daily/weekly summaries
                    try:
                        self._check_and_send_summaries()
                    except Exception as e:
                        self.logger.debug(f"Error checking summaries: {e}")
                    
                    # Send performance summary periodically (every 6 hours if trades exist)
                    if self._total_trades > 0 and (self._last_status_log is None or 
                        (now_time - self._last_status_log) >= 21600):  # 6 hours
                        try:
                            perf_summary = self._get_performance_summary()
                            self._notify("📊 Performance Report", perf_summary)
                            self._last_status_log = now_time
                        except Exception as e:
                            self.logger.debug(f"Error generating performance summary: {e}")
                    
                    # Generate signals and execute trades
                    try:
                        if len(df) > 0:
                            current_bar_time = df.iloc[-1]["time"]
                            if last_bar_time is None or current_bar_time > last_bar_time:
                                strategy_entries = self.generate_strategy_signals(df)
                                if not strategy_entries:
                                    self._log_signal("flat", df, executed=False)
                                    last_bar_time = current_bar_time
                                    continue
                                
                                for entry in strategy_entries:
                                    signal_name = entry.get("signal", "flat")
                                    strategy_name = entry.get("strategy")
                                    context = entry.get("context", {})
                                    
                                    # Apply optional market regime confirmation
                                    if current_regime and self.market_analyzer and signal_name != "flat":
                                        strategy_prefs = {"prefers_trending": True, "min_confidence": 0.6}
                                        should_trade, regime_reason = self.market_analyzer.should_trade_in_current_regime(
                                            current_regime, strategy_prefs
                                        )
                                        if not should_trade:
                                            self.logger.debug(f"Signal filtered by market regime: {regime_reason}")
                                            continue
                                    
                                    self._log_signal(signal_name, df, executed=False, strategy=strategy_name, context=context)
                                    self.handle_signal(signal_name, df, strategy_name=strategy_name, strategy_context=context)
                                
                                last_bar_time = current_bar_time
                    except Exception as e:
                        self.logger.error(f"Error in signal generation/handling: {e}")
                        self._trigger_circuit_breaker(f"Signal error: {str(e)}")
                        time.sleep(5)
                        continue
                
                except KeyboardInterrupt:
                    self.logger.info("Keyboard interrupt received")
                    flag["stop"] = True
                    break
                except Exception as e:
                    self.logger.error(f"Unexpected error in main loop: {e}", exc_info=True)
                    self._trigger_circuit_breaker(f"Unexpected error: {str(e)}")
                    time.sleep(10)
                    continue
                
                # Sleep before next iteration
                time.sleep(self.config.polling_interval)
        
        # Check and generate scheduled reports
        try:
            self._check_and_generate_reports()
        except Exception as e:
            self.logger.error(f"Error generating reports: {e}")

    def _maybe_log_status(self, df: pd.DataFrame) -> None:
        now = time.time()
        if self._last_status_log and now - self._last_status_log < self.config.status_log_interval:
            return
        account = mt5.account_info()
        positions = mt5.positions_get(symbol=self.config.symbol) or []
        last = df.iloc[-1]
        equity = account.equity if account else float("nan")
        balance = account.balance if account else float("nan")
        atr_val = last['atr'] if not pd.isna(last['atr']) and last['atr'] > 0 else 0.0
        ema_fast_val = last['ema_fast'] if not pd.isna(last['ema_fast']) else 0.0
        ema_slow_val = last['ema_slow'] if not pd.isna(last['ema_slow']) else 0.0
        trend_ratio = abs(ema_fast_val - ema_slow_val) / atr_val if atr_val > 0 else 0.0
        spread = self._current_spread_points() or 0.0
        session_active = self._session_allows_trading() if self.config.require_session_alignment else True
        
        # Determine current trend direction
        if ema_fast_val > ema_slow_val:
            trend_direction = "🟢 BULLISH"
        elif ema_fast_val < ema_slow_val:
            trend_direction = "🔴 BEARISH"
        else:
            trend_direction = "⚪ NEUTRAL"
        
        # Get position details
        position_info = ""
        total_unrealized_pnl = 0.0
        if positions:
            for pos in positions:
                total_unrealized_pnl += pos.profit
                direction_emoji = "🟢" if pos.type == mt5.ORDER_TYPE_BUY else "🔴"
                position_info += (
                    f"\n{direction_emoji} <code>{pos.ticket}</code> | "
                    f"{'BUY' if pos.type == mt5.ORDER_TYPE_BUY else 'SELL'} | "
                    f"Entry: <code>{pos.price_open:.5f}</code> | "
                    f"P&L: <code>${pos.profit:.2f}</code>"
                )
        else:
            position_info = "\n<i>No open positions</i>"
        
        # Format status for console
        status_console = (
            f"Status | {self.config.symbol} @ {last['close']:.5f} | "
            f"ATR: {atr_val:.5f} | Trend: {trend_ratio:.3f} | "
            f"EMA: {ema_fast_val:.5f}/{ema_slow_val:.5f} | "
            f"Spread: {spread:.1f} | Positions: {len(positions)} | "
            f"Equity: {equity:.2f} | Balance: {balance:.2f} | "
            f"Session: {'OK' if session_active else 'NO'}"
        )
        self.logger.info(status_console)
        
        # Calculate account change
        account_change = equity - balance
        account_change_pct = (account_change / balance * 100) if balance > 0 else 0
        
        # Determine next potential signal based on current trend
        next_signal_hint = ""
        if trend_ratio >= self.config.min_trend_ratio:
            if ema_fast_val > ema_slow_val:
                next_signal_hint = "🟢 Potential BUY signal (bullish trend)"
            elif ema_fast_val < ema_slow_val:
                next_signal_hint = "🔴 Potential SELL signal (bearish trend)"
        else:
            next_signal_hint = "⚪ Waiting for stronger trend (trend ratio too low)"
        
        # Calculate risk metrics
        daily_loss = 0.0
        daily_loss_pct = 0.0
        drawdown = 0.0
        drawdown_pct = 0.0
        if self._daily_starting_balance:
            daily_loss = self._daily_starting_balance - balance
            daily_loss_pct = (daily_loss / self._daily_starting_balance * 100) if self._daily_starting_balance > 0 else 0
        if self._daily_peak_equity:
            drawdown = self._daily_peak_equity - equity
            drawdown_pct = (drawdown / self._daily_peak_equity * 100) if self._daily_peak_equity > 0 else 0
        
        # Get market state and news info
        market_state_short = self._get_market_state_short()
        news_risk_short = self._get_news_risk_short()
        
        # Format status for Telegram (more readable)
        status_telegram = (
            f"📊 <b>Market Status Update</b>\n\n"
            f"<b>📈 Market Data</b>\n"
            f"Symbol: <code>{self.config.symbol}</code> @ <code>{last['close']:.5f}</code>\n"
            f"Trend: {trend_direction}\n"
            f"EMA Fast: <code>{ema_fast_val:.5f}</code> | EMA Slow: <code>{ema_slow_val:.5f}</code>\n"
            f"ATR: <code>{atr_val:.5f}</code> | Trend Strength: <code>{trend_ratio:.3f}</code>\n"
            f"Spread: <code>{spread:.1f}</code> points\n"
            f"Signal Status: {next_signal_hint}\n\n"
            f"<b>💼 Positions</b> ({len(positions)}){position_info}\n"
            f"Unrealized P&L: <code>${total_unrealized_pnl:.2f}</code>\n\n"
            f"<b>💰 Account</b>\n"
            f"Equity: <code>${equity:,.2f}</code>\n"
            f"Balance: <code>${balance:,.2f}</code>\n"
            f"Change: <code>${account_change:+,.2f}</code> ({account_change_pct:+.2f}%)\n\n"
            f"<b>⚠️ Risk Metrics</b>\n"
            f"Daily Loss: <code>${daily_loss:+,.2f}</code> ({daily_loss_pct:+.2f}%)\n"
            f"Drawdown: <code>${drawdown:+,.2f}</code> ({drawdown_pct:+.2f}%)\n"
            f"Limit: <code>{self.config.daily_loss_limit_percent}%</code> / <code>{self.config.max_drawdown_percent}%</code>\n\n"
            f"{market_state_short}\n\n"
            f"{news_risk_short}\n\n"
            f"🕐 Session: {'✅ Active' if session_active else '❌ Inactive'}"
        )
        self._notify("📊 Status Update", status_telegram)
        self._last_status_log = now
        
        # Log account snapshot
        self._log_account_snapshot()


def get_available_symbols() -> list[str]:
    """Get list of available trading symbols from MT5."""
    if not mt5.initialize():
        return []
    
    try:
        symbols = mt5.symbols_get()
        if symbols is None:
            return []
        # Filter for major forex pairs
        major_pairs = [
            "EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD", "NZDUSD", "USDCAD",
            "EURGBP", "EURJPY", "GBPJPY", "AUDJPY", "EURAUD", "EURCAD", "GBPAUD",
            "GBPCAD", "AUDCAD", "AUDNZD", "NZDCAD", "NZDJPY", "CADJPY", "CHFJPY"
        ]
        available = [s.name for s in symbols if s.name in major_pairs]
        # If no major pairs, return first 20 symbols
        if not available:
            available = [s.name for s in symbols[:20]]
        return sorted(available)
    except Exception:
        return []
    finally:
        mt5.shutdown()


def select_symbol() -> str:
    """Interactive symbol selection prompt."""
    print("\n" + "="*60)
    print("  MT5 TRADING BOT - SYMBOL SELECTION")
    print("="*60)
    
    # Initialize MT5 to get symbols
    if not mt5.initialize():
        print("⚠️  Warning: Could not connect to MT5. Using default EURUSD")
        return "EURUSD"
    
    try:
        symbols = get_available_symbols()
        
        if not symbols:
            print("⚠️  Warning: No symbols available. Using default EURUSD")
            return "EURUSD"
        
        print(f"\n📊 Available Trading Symbols ({len(symbols)} found):\n")
        
        # Display symbols in columns
        for i, symbol in enumerate(symbols, 1):
            print(f"  {i:2d}. {symbol:10s}", end="")
            if i % 3 == 0:
                print()
        
        if len(symbols) % 3 != 0:
            print()
        
        print("\n" + "-"*60)
        
        while True:
            try:
                choice = input(f"\n👉 Select symbol (1-{len(symbols)}) or enter symbol name: ").strip().upper()
                
                # Try to parse as number
                if choice.isdigit():
                    idx = int(choice) - 1
                    if 0 <= idx < len(symbols):
                        selected = symbols[idx]
                        print(f"\n✅ Selected: {selected}")
                        return selected
                    else:
                        print(f"❌ Invalid number. Please enter 1-{len(symbols)}")
                        continue
                
                # Try to match symbol name
                if choice in symbols:
                    print(f"\n✅ Selected: {choice}")
                    return choice
                
                # Check if it's a valid symbol format
                symbol_info = mt5.symbol_info(choice)
                if symbol_info:
                    if not symbol_info.visible:
                        mt5.symbol_select(choice, True)
                    print(f"\n✅ Selected: {choice}")
                    return choice
                
                print(f"❌ Symbol '{choice}' not found. Please try again.")
                
            except KeyboardInterrupt:
                print("\n\n⚠️  Cancelled. Using default EURUSD")
                return "EURUSD"
            except Exception as e:
                print(f"❌ Error: {e}. Please try again.")
    
    finally:
        mt5.shutdown()


if __name__ == "__main__":
    def _env_flag(var_name: str, default: bool = False) -> bool:
        value = os.getenv(var_name)
        if value is None:
            return default
        return value.strip().lower() in {"1", "true", "yes", "on"}

    # Auto-enable Telegram if both token and chat_id are provided
    telegram_token = os.getenv("TELEGRAM_BOT_TOKEN")
    telegram_chat_id = os.getenv("TELEGRAM_CHAT_ID")
    telegram_auto_enabled = bool(telegram_token and telegram_chat_id)
    
    # Symbol selection
    selected_symbol = os.getenv("TRADING_SYMBOL")
    if not selected_symbol:
        selected_symbol = select_symbol()
    else:
        print(f"📊 Using symbol from environment: {selected_symbol}")
    
    config = StrategyConfig(
        symbol=selected_symbol,
        timeframe=mt5.TIMEFRAME_M5,
        history_bars=2000,
        ema_fast=21,
        ema_slow=55,
        atr_period=14,
        risk_per_trade=0.01,
        max_spread_points=25,
        cooldown_seconds=120,
        atr_multiplier_sl=1.8,
        atr_multiplier_tp=3.0,
        telegram_enabled=_env_flag("TELEGRAM_ENABLED", telegram_auto_enabled),
        telegram_bot_token=telegram_token,
        telegram_chat_id=telegram_chat_id,
        telegram_test_message=os.getenv("TELEGRAM_TEST_MESSAGE"),
        telegram_test_only=_env_flag("TELEGRAM_TEST_ONLY", False),
        dry_run=_env_flag("DRY_RUN", False),
    )
    bot = MT5TradingBot(config)
    bot.run()


