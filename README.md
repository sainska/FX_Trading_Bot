# 🚀 Python MT5 Trading Bot

A comprehensive, production-ready automated trading bot for MetaTrader 5 (MT5) that combines multiple trading strategies, advanced risk management, news filtering, and real-time market analysis. The bot is designed for 24/7 operation with automatic error recovery, comprehensive logging, and Telegram integration.

## 📋 Table of Contents

- [Features](#-features)
- [Trading Strategies](#-trading-strategies)
- [Installation](#-installation)
- [Configuration](#-configuration)
- [Running the Bot](#-running-the-bot)
- [Risk Management](#-risk-management)
- [Telegram Integration](#-telegram-integration)
- [Reporting & Analytics](#-reporting--analytics)
- [Project Structure](#-project-structure)
- [Troubleshooting](#-troubleshooting)

---

## ✨ Features

### 🎯 Core Trading Features

- **Multi-Strategy Trading System**: Combines 7 different trading strategies with weighted voting
- **Interactive Symbol Selection**: Choose trading pairs at startup or via environment variable
- **Real-Time Market Analysis**: Continuous monitoring with configurable polling intervals
- **Multi-Timeframe Support**: Higher timeframe confirmation for increased signal quality
- **Session-Based Trading**: Trade during specific market sessions (Sydney, Tokyo, London, New York)
- **Strategy Testing Mode**: Trigger trades as soon as any enabled strategy fires, with per-strategy logging

### 🛡️ Risk Management

- **Dynamic Position Sizing**: 4 methods available (Fixed, Kelly Criterion, Volatility-based, Risk Model)
  - **Enhanced with Market Conditions**: Adjusts position size based on market regime
  - **Strategy Performance Based**: Uses historical win rates to optimize position sizing
  - **Volatility Adjusted**: Reduces size in high volatility, increases in favorable conditions
- **Trailing Stops**: Automatically adjusts stop loss as price moves favorably
- **Breakeven Protection**: Moves stop loss to entry price when profit target is reached
- **Partial Profit Taking**: Closes portion of position at first target, lets rest run
- **Daily Loss Limits**: Automatic trading halt when daily loss threshold is reached
- **Drawdown Protection**: Stops trading if maximum drawdown is exceeded
- **Portfolio Exposure Limits**: Controls maximum portfolio exposure percentage
- **Market Correlation Analysis**: Prevents overexposure to correlated currency pairs
- **Spread Filtering**: Avoids trading when spreads are too wide
- **Minimum Risk:Reward Ratio**: Ensures trades meet minimum R:R requirements
- **Circuit Breaker**: Automatic trading halt after repeated errors with auto-recovery

### 📰 News & Market Condition Filtering

- **News Impact Detection**: Scrapes and analyzes economic calendar for high-impact events
- **News Avoidance Windows**: Configurable minutes before/after news events
- **Market Session Filtering**: Trade only during specified market sessions
- **Weekend Detection**: Automatically avoids trading during weekends
- **Friday/Monday Filters**: Avoids last hours of Friday and first hours of Monday
- **Holiday Detection**: Optional holiday avoidance

### 📊 Technical Indicators

The bot uses a comprehensive set of technical indicators:

- **RSI (Relative Strength Index)**: Overbought/oversold conditions
- **MACD**: Trend and momentum analysis
- **Bollinger Bands**: Volatility and mean reversion
- **ADX (Average Directional Index)**: Trend strength measurement
- **Stochastic Oscillator**: Momentum and overbought/oversold
- **Momentum Indicator**: Rate of price change
- **CCI (Commodity Channel Index)**: Trend and momentum
- **OBV (On-Balance Volume)**: Volume-based confirmation
- **ATR (Average True Range)**: Volatility measurement for stops/targets
- **EMA (Exponential Moving Averages)**: Trend identification

### 🧠 Advanced Market Analysis

- **Market Regime Detection**: Automatically detects trending, ranging, volatile, or quiet markets
- **Volatility Regime Analysis**: Identifies low, normal, high, or extreme volatility conditions
- **News Sentiment Analysis**: Analyzes news events for bullish/bearish/neutral sentiment
- **Session Timing Optimization**: Determines optimal trading hours for each currency pair
- **Historical Performance Analysis**: Analyzes past performance to improve future decisions
- **Adaptive Strategy Selection**: Automatically recommends strategies based on market conditions
- **Market Correlation Analysis**: Prevents overexposure to correlated currency pairs

### 🔄 Connection & Reliability

- **Connection Health Monitoring**: Automatic health checks every 60 seconds
- **Auto-Reconnection**: Automatically reconnects after connection failures
- **Error Recovery**: Graceful error handling with automatic retry mechanisms
- **Circuit Breaker Pattern**: Prevents infinite error loops, auto-recovers after cooldown
- **Data Validation**: Comprehensive validation of all market data before processing
- **Comprehensive Logging**: Detailed logs for debugging and analysis
- **Graceful Shutdown**: Clean shutdown on interrupt signals
- **Crash Prevention**: All operations wrapped in error handling to prevent crashes

### 📱 Telegram Integration

- **Real-Time Notifications**: Trade alerts, status updates, and performance reports
- **Interactive Commands**: Control the bot via Telegram commands
- **Auto-Forward Service**: Automatically forward messages to groups/channels
- **Daily/Weekly Summaries**: Automated performance summaries
- **Market Status Updates**: Real-time market session and news impact information
- **Strategy Insights**: Optional per-strategy trigger details, weights, and reasons in every alert

### 📈 Performance Tracking

- **Trade Statistics**: Win rate, profit factor, R-multiple, drawdown tracking
- **Strategy Performance**: Per-strategy breakdown of performance
- **Excel Logging**: Comprehensive trade and signal logging to Excel files
- **Automated Reports**: 24h, 7d, monthly, quarterly, semi-annual, and annual reports
- **Performance Analytics**: Detailed execution analytics and trade analysis

---

## 📊 Trading Strategies

The bot implements 7 different trading strategies that can be used individually or in combination:

### 1. **Trend Strategy** (Default: Enabled)

**How it works:**
- Uses EMA crossover (21/55) to identify trend direction
- Confirms with higher timeframe analysis (if enabled)
- Analyzes market structure (Higher Highs/Higher Lows for uptrends, Lower Highs/Lower Lows for downtrends)
- Uses ADX to confirm trend strength (requires ADX ≥ 25)
- MACD confirmation for additional signal quality

**Best for:** Trending markets with clear directional moves

**Timeframes:** Works on all timeframes, best on M5, M15, H1

**Indicators used:** EMA Fast (21), EMA Slow (55), ADX, MACD

---

### 2. **Scalping Strategy** (Default: Enabled)

**How it works:**
- Designed for quick momentum trades on lower timeframes (M1/M5)
- Detects rapid price movements relative to volatility
- Uses RSI to avoid extreme overbought/oversold conditions
- Stochastic oscillator crossovers for entry timing
- Automatically disabled during high-impact news events

**Best for:** High-frequency, short-duration trades during active market hours

**Timeframes:** M1, M5

**Indicators used:** ATR, RSI, Stochastic Oscillator

**Note:** Automatically disabled during high-impact news events for risk management

---

### 3. **Swing Strategy** (Default: Enabled)

**How it works:**
- Identifies support and resistance levels from recent price action
- Enters long positions near support in uptrends
- Enters short positions near resistance in downtrends
- Uses RSI to avoid extreme conditions
- ADX confirms trend strength
- Candlestick pattern confirmation (hammer, engulfing patterns)

**Best for:** Medium-term trades capturing swings within trends

**Timeframes:** H1, H4

**Indicators used:** Support/Resistance levels, RSI, ADX, Candlestick patterns

---

### 4. **Breakout Strategy** (Default: Enabled)

**How it works:**
- Detects consolidation zones (narrow price ranges)
- Waits for price to break above/below consolidation
- Confirms breakouts with volume analysis (OBV)
- RSI confirmation to avoid false breakouts
- Requires bullish/bearish candle confirmation

**Best for:** Volatile markets with clear consolidation and breakout patterns

**Timeframes:** M15, M30, H1

**Indicators used:** Consolidation detection, OBV, RSI

---

### 5. **Mean Reversion Strategy** (Default: Disabled)

**How it works:**
- Uses Bollinger Bands to identify overextended price moves
- Buys when price touches lower band and RSI is oversold
- Sells when price touches upper band and RSI is overbought
- Requires price to be on correct side of middle band

**Best for:** Range-bound markets with mean-reverting behavior

**Timeframes:** M15, M30, H1

**Indicators used:** Bollinger Bands, RSI

**Note:** Must be explicitly enabled in configuration

---

### 6. **Momentum Strategy** (Default: Disabled)

**How it works:**
- Combines multiple momentum indicators (MACD, Momentum, RSI, CCI)
- Requires at least 2 momentum signals to agree
- Detects momentum shifts and trend acceleration
- Avoids extreme RSI levels (trades in 40-60 range)

**Best for:** Strong trending moves with accelerating momentum

**Timeframes:** M5, M15, H1

**Indicators used:** MACD, Momentum, RSI, CCI

**Note:** Must be explicitly enabled in configuration

---

### 7. **Divergence Strategy** (Default: Disabled)

**How it works:**
- Detects divergences between price and indicators (RSI, MACD)
- Bullish divergence: Price makes lower lows, indicator makes higher lows → Buy signal
- Bearish divergence: Price makes higher highs, indicator makes lower highs → Sell signal
- Optional candlestick pattern confirmation

**Best for:** Trend exhaustion and potential reversal points

**Timeframes:** H1, H4

**Indicators used:** RSI, MACD, Divergence detection, Candlestick patterns

**Note:** Must be explicitly enabled in configuration

---

### Strategy Trigger Modes

- **`any` (default)**: Every enabled strategy can trigger trades independently. Each signal is logged, announced on Telegram (if enabled), and tracked in performance analytics with the exact strategy name and trigger reason.
- **`alignment`**: Legacy weighted voting mode. Multiple strategies must agree before a trade is taken.

Switch between modes with `strategy_trigger_mode` in `StrategyConfig`.

---

### Multi-Strategy Voting System

When multiple strategies are enabled, the bot uses a **weighted voting system**:

1. Each active strategy analyzes the market and votes:
   - `"buy"` - Bullish signal
   - `"sell"` - Bearish signal
   - `None` - No signal (abstains)

2. Strategies have configurable weights (default weights shown):
   - Trend: 1.0
   - Scalping: 0.8
   - Swing: 1.2
   - Breakout: 1.0
   - Mean Reversion: 0.9
   - Momentum: 1.1
   - Divergence: 1.3

3. The bot calculates weighted sums:
   - `buy_weight = sum(weights of strategies voting "buy")`
   - `sell_weight = sum(weights of strategies voting "sell")`

4. Signal is generated only if:
   - Minimum number of strategies agree (default: 2)
   - Weighted sum exceeds threshold
   - No conflicting signals (buy and sell can't both win)

**Example:**
- Trend: Buy (weight 1.0)
- Momentum: Buy (weight 1.1)
- Divergence: Buy (weight 1.3)
- **Total Weight**: 3.4
- **Required**: 2.0 (if 2 strategies required)
- **Result**: ✅ Strong BUY signal

---

## 🚀 Installation

### Prerequisites

- **Python 3.8+**
- **MetaTrader 5** installed and running
- **MT5 Account** (demo or live)
- **Windows OS** (MT5 Python API is Windows-only)

### Step 1: Clone the Repository

   ```bash
   git clone https://github.com/yourusername/python-mt5-trading-bot.git
   cd python-mt5-trading-bot
   ```

### Step 2: Create Virtual Environment (Recommended)

**Windows:**
   ```bash
   python -m venv venv
venv\Scripts\activate
```

**Linux/Mac (if using Wine for MT5):**
```bash
python3 -m venv venv
source venv/bin/activate
```

### Step 3: Install Dependencies

   ```bash
   pip install -r requirements.txt
   ```

**Required packages:**
- `MetaTrader5` - MT5 API
- `pandas` - Data analysis
- `numpy` - Numerical computations
- `python-dotenv` - Environment variable management
- `pytz` - Timezone handling
- `requests` - HTTP requests (for news scraping)
- `openpyxl` - Excel file generation
- `python-telegram-bot` - Telegram integration
- `beautifulsoup4` - Web scraping (optional, for news)

**Optional:**
- `win10toast` - Windows notifications (Windows only)

### Step 4: Configure Environment Variables

Create a `.env` file in the project root:

```env
# MT5 Connection (Optional - uses default if not set)
MT5_LOGIN=your_mt5_login
MT5_PASSWORD=your_mt5_password
MT5_SERVER=your_mt5_server

# Trading Symbol (Optional - will prompt if not set)
TRADING_SYMBOL=EURUSD

# Telegram Integration (Optional)
TELEGRAM_BOT_TOKEN=your_telegram_bot_token
TELEGRAM_CHAT_ID=your_telegram_chat_id
TELEGRAM_ENABLED=true

# Bot Settings (Optional)
DRY_RUN=false
TELEGRAM_TEST_MESSAGE=Hello from bot!
TELEGRAM_TEST_ONLY=false
```

**Getting Telegram Bot Token:**
1. Open Telegram and search for `@BotFather`
2. Send `/newbot` and follow instructions
3. Copy the bot token
4. Send `/start` to your bot
5. Get your chat ID using `@userinfobot` or the included `get_telegram_chat_id.py` script

---

## ⚙️ Configuration

### Basic Configuration

The bot can be configured in two ways:

1. **Environment Variables** (see above)
2. **Direct Code Modification** (in `src/python_mt5_bot.py`)

### Key Configuration Options

#### Trading Settings

```python
symbol: str = "EURUSD"                    # Trading symbol
timeframe: int = mt5.TIMEFRAME_M5         # Chart timeframe
history_bars: int = 2000                  # Historical bars to load
risk_per_trade: float = 0.01              # Risk per trade (1% of balance)
max_spread_points: float = 25             # Maximum spread to trade
cooldown_seconds: int = 60                # Seconds between trades
```

#### Strategy Configuration

```python
enable_multi_strategy: bool = True         # Enable multi-strategy mode
require_strategy_alignment: int = 2        # Min strategies that must agree
strategy_trigger_mode: str = "any"         # "any" (fire per strategy) or "alignment"
enable_strategy_notifications: bool = True # Include strategy details in Telegram/logs

# Individual strategies
enable_trend_strategy: bool = True
enable_scalping_strategy: bool = True
enable_swing_strategy: bool = True
enable_breakout_strategy: bool = True
enable_mean_reversion_strategy: bool = False
enable_momentum_strategy: bool = False
enable_divergence_strategy: bool = False

# Strategy weights
strategy_weights: dict = {
    "Trend": 1.0,
    "Scalping": 0.8,
    "Swing": 1.2,
    "Breakout": 1.0,
    "MeanReversion": 0.9,
    "Momentum": 1.1,
    "Divergence": 1.3,
}
```

- `strategy_trigger_mode`: `any` fires each strategy independently; `alignment` requires multiple strategies to agree.
- `enable_strategy_notifications`: Toggle per-strategy details in Telegram/logs.

#### Risk Management

```python
# Position Sizing
lot_sizing_method: str = "fixed"          # "fixed", "kelly", "volatility", "risk_model"
risk_per_trade: float = 0.01               # 1% of balance per trade

# Stop Loss / Take Profit
atr_multiplier_sl: float = 1.8            # Stop loss = 1.8x ATR
atr_multiplier_tp: float = 3.0            # Take profit = 3.0x ATR
min_rr_ratio: float = 2.0                 # Minimum Risk:Reward (1:2)

# Position Management
enable_trailing_stop: bool = True
trailing_stop_atr_multiplier: float = 1.0
enable_breakeven_stop: bool = True
breakeven_trigger_atr: float = 1.5
enable_partial_profit: bool = True
partial_profit_percent: float = 0.5       # Close 50% at first TP
partial_profit_atr_multiplier: float = 2.0

# Risk Limits
daily_loss_limit_percent: float = 5.0     # Stop trading if daily loss >= 5%
max_drawdown_percent: float = 10.0       # Stop trading if drawdown >= 10%
max_positions: int = 1                    # Maximum concurrent positions
max_portfolio_exposure_percent: float = 50.0
```

#### News & Market Filters

```python
enable_news_filter: bool = True
news_avoid_minutes_before: int = 30       # Avoid trading 30 min before news
news_avoid_minutes_after: int = 15       # Avoid trading 15 min after news
disable_scalping_during_high_news: bool = True

# Market Conditions
avoid_friday_last_hours: int = 3         # Avoid last 3 hours on Friday
avoid_monday_first_hours: int = 2        # Avoid first 2 hours on Monday
require_session_alignment: bool = True    # Trade only during active sessions
```

#### Technical Indicators

```python
# EMA Settings
ema_fast: int = 21
ema_slow: int = 55

# ATR Settings
atr_period: int = 14

# RSI Settings
rsi_period: int = 14
rsi_overbought: float = 70.0
rsi_oversold: float = 30.0

# MACD Settings
macd_fast: int = 12
macd_slow: int = 26
macd_signal: int = 9

# Bollinger Bands
bollinger_period: int = 20
bollinger_std: float = 2.0

# ADX Settings
adx_period: int = 14
adx_threshold: float = 25.0

# Stochastic
stochastic_k_period: int = 14
stochastic_d_period: int = 3
stochastic_overbought: float = 80.0
stochastic_oversold: float = 20.0
```

#### Reporting

```python
enable_excel_logging: bool = True
enable_daily_summary: bool = True
daily_summary_time: str = "18:00"        # UTC time
enable_weekly_summary: bool = True
weekly_summary_day: int = 0               # 0=Monday, 6=Sunday
weekly_summary_time: str = "18:00"       # UTC time
```

---

## 🏃 Running the Bot

### Method 1: Direct Execution

**Windows:**
   ```bash
   python src/python_mt5_bot.py
   ```

**Linux/Mac (with Wine):**
```bash
python3 src/python_mt5_bot.py
```

### Method 2: Using Docker

**Build the Docker image:**
   ```bash
   docker build -t python-mt5-trading-bot .
   ```

**Run the container:**
   ```bash
   docker run --env-file .env python-mt5-trading-bot
   ```

**Note:** Docker requires MT5 to be accessible, which may need special configuration.

### Method 3: Docker Compose

```bash
docker-compose up -d
```

### First Run

1. **Symbol Selection**: If `TRADING_SYMBOL` is not set, the bot will prompt you to select a symbol:
   ```
   Available symbols:
   1. EURUSD
   2. GBPUSD
   3. USDJPY
   ...
   Enter symbol number or name:
   ```

2. **MT5 Connection**: The bot will attempt to connect to MT5. Ensure MT5 is running and logged in.

3. **Initialization**: The bot will:
   - Load historical data
   - Calculate indicators
   - Check market conditions
   - Send startup notification (if Telegram enabled)

4. **Trading Loop**: The bot enters a continuous loop:
   - Monitors market data
   - Evaluates strategies
   - Manages positions
   - Sends updates

### Stopping the Bot

Press `Ctrl+C` to gracefully stop the bot. It will:
- Close all open positions (optional)
- Save logs
- Generate final reports
- Send shutdown notification

---

## 🛡️ Risk Management

### Position Sizing Methods

The bot supports 4 position sizing methods:

#### 1. **Fixed** (Default)
```
Lot Size = (Risk Per Trade × Balance) / (Stop Loss in Pips × Pip Value)
```

#### 2. **Kelly Criterion**
Uses Kelly formula with safety multiplier:
```
Kelly Fraction = (Win Rate × Avg Win) - (Loss Rate × Avg Loss) / Avg Win
Lot Size = Kelly Fraction × Safety Multiplier × Balance
```

#### 3. **Volatility-Based**
Adjusts position size based on current volatility:
```
Volatility Factor = Current ATR / Average ATR
Lot Size = Fixed Size × Volatility Factor
```

#### 4. **Risk Model**
Combines multiple factors:
```
Lot Size = Base Size × Volatility Factor × Account Health Factor × Performance Factor
```

### Risk Limits

The bot enforces multiple risk limits:

- **Daily Loss Limit**: Stops trading if daily loss exceeds threshold (default: 5%)
- **Maximum Drawdown**: Stops trading if drawdown exceeds threshold (default: 10%)
- **Maximum Positions**: Limits concurrent positions per symbol (default: 1)
- **Portfolio Exposure**: Limits total portfolio exposure (default: 50%)
- **Minimum R:R Ratio**: Only takes trades with minimum risk:reward (default: 1:2)

### Position Management

#### Trailing Stop
- Automatically adjusts stop loss as price moves favorably
- Maintains ATR-based distance from current price
- Configurable multiplier (default: 1.0x ATR)

#### Breakeven Stop
- Moves stop loss to entry price when profit reaches threshold
- Default trigger: 1.5x ATR profit
- Protects against reversals

#### Partial Profit Taking
- Closes portion of position at first target (default: 50%)
- First target: 2.0x ATR (configurable)
- Remaining position runs to final target (3.0x ATR)

---

## 📱 Telegram Integration

### Setup

1. **Create Bot**: Message `@BotFather` on Telegram, send `/newbot`
2. **Get Token**: Copy the bot token
3. **Get Chat ID**: 
   - Message `@userinfobot` or
   - Run `python src/get_telegram_chat_id.py`
4. **Configure**: Add to `.env`:
   ```env
   TELEGRAM_BOT_TOKEN=your_token_here
   TELEGRAM_CHAT_ID=your_chat_id_here
   ```

### Notifications

The bot sends notifications for:

- **Startup**: Bot initialization with full configuration
- **Trade Execution**: Order details, risk metrics, market state
- **Position Updates**: Status changes, P&L updates
- **Performance Reports**: Every 6 hours (if trades exist)
- **Daily Summaries**: At configured time (default: 18:00 UTC)
- **Weekly Summaries**: On configured day/time (default: Monday 18:00 UTC)
- **Connection Issues**: Reconnection alerts
- **Risk Limits**: Trading halt notifications

### Telegram Commands

Control the bot via Telegram messages:

- `/stats` - Get current trading statistics
- `/config` - View current configuration
- `/pause` - Pause trading (stops taking new trades)
- `/resume` - Resume trading
- `/closeall` - Force close all open positions
- `/set <param> <value>` - Update configuration parameter
- `/help` - Show all available commands

**Example:**
```
You: /stats
Bot: 📊 Trading Statistics
     Total Trades: 25
     Win Rate: 64%
     Profit Factor: 1.85
     ...
```

### Auto-Forward Service

The bot can automatically forward all messages to Telegram groups/channels:

1. Add your bot to a group/channel
2. Bot automatically detects and registers the chat
3. All notifications are forwarded to registered chats
4. Manage targets via `telegram_targets.json`

See `AUTO_FORWARD_QUICK_START.md` for detailed setup.

---

## 📊 Reporting & Analytics

### Excel Logging

The bot automatically logs all trading activity to Excel files:

- **Trade Logs**: All executed trades with details
- **Signal Logs**: All generated signals (executed and non-executed)
- **Position Logs**: Position status changes
- **Account Snapshots**: Periodic account state
- **Event Logs**: Important events and errors

**Location**: `src/trading_logs/` and `trading_logs/`

### Automated Reports

The bot generates comprehensive reports at scheduled intervals:

- **24-Hour Reports**: Daily performance summary
- **7-Day Reports**: Weekly performance analysis
- **Monthly Reports**: Monthly trading statistics
- **Quarterly Reports**: Quarterly performance review
- **Semi-Annual Reports**: 6-month analysis
- **Annual Reports**: Yearly performance summary

**Report Contents:**
- Trade statistics (count, win rate, profit factor)
- P&L analysis (total profit, total loss, net)
- Strategy performance breakdown
- Risk metrics (drawdown, exposure, R-multiple)
- Time-based analysis
- Charts and visualizations

**Generate Reports Manually:**

```bash
python src/report_generator.py
```

See `REPORT_GENERATOR_USAGE.md` for detailed usage.

### Performance Metrics

The bot tracks:

- **Win Rate**: Percentage of winning trades
- **Profit Factor**: Gross profit / Gross loss
- **R-Multiple**: Average risk:reward ratio
- **Maximum Drawdown**: Largest peak-to-trough decline
- **Sharpe Ratio**: Risk-adjusted returns
- **Strategy Performance**: Per-strategy breakdown

---

## 📁 Project Structure

```
python-mt5-trading-bot/
├── src/
│   ├── python_mt5_bot.py          # Main trading bot implementation
│   ├── trading_storage.py          # Excel logging and storage
│   ├── technical_indicators.py    # Technical indicator calculations
│   ├── news_scraper.py            # Economic calendar scraping
│   ├── news_sentiment.py           # News sentiment analysis
│   ├── market_analyzer.py          # Market regime detection and analysis
│   ├── correlation_analyzer.py    # Market correlation analysis
│   ├── telegram_commands.py       # Telegram command handler
│   ├── telegram_auto_forward.py   # Auto-forward service
│   ├── report_generator.py        # Report generation tool
│   ├── get_telegram_chat_id.py    # Helper script for Telegram setup
│   ├── delete_telegram_webhook.py # Webhook cleanup utility
│   ├── trading_logs/              # Excel log files
│   └── __init__.py
├── tests/
│   └── test_bot.py                # Unit tests
├── docker/
│   └── entrypoint.sh              # Docker entry point
├── .github/
│   └── workflows/
│       └── scheduled_run.yml      # GitHub Actions workflow
├── Dockerfile                     # Docker image definition
├── docker-compose.yml             # Docker Compose configuration
├── requirements.txt               # Python dependencies
├── .env.example                   # Environment variable template
├── .dockerignore                  # Docker ignore file
├── README.md                      # This file
├── BOT_FEATURES.md                # Detailed feature list
├── STRATEGY_ENHANCEMENTS.md       # Strategy documentation
├── FEATURES_IMPLEMENTATION_SUMMARY.md  # Implementation details
└── REPORT_GENERATOR_USAGE.md      # Report generator guide
```

---

## 🔧 Troubleshooting

### Common Issues

#### 1. **MT5 Connection Failed**

**Symptoms:** `Failed to initialize MT5` error

**Solutions:**
- Ensure MT5 is installed and running
- Check that you're logged into MT5
- Verify MT5 is not in "Offline" mode
- Try restarting MT5
- Check firewall/antivirus settings

#### 2. **No Trades Executed**

**Possible Causes:**
- Market conditions filters active (news, sessions, weekends)
- Spread too wide
- Risk limits reached (daily loss, drawdown)
- Insufficient strategy alignment
- Low volatility (ATR too small)

**Check:**
- Review logs for filter messages
- Check Telegram notifications for risk limit alerts
- Verify strategy configuration
- Check market hours and session settings

#### 3. **Telegram Not Working**

**Symptoms:** No Telegram notifications

**Solutions:**
- Verify `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env`
- Check bot token is correct
- Ensure bot is started (send `/start` to bot)
- Test with `TELEGRAM_TEST_MESSAGE` environment variable
- Check internet connection

#### 4. **Import Errors**

**Symptoms:** `ModuleNotFoundError`

**Solutions:**
```bash
pip install -r requirements.txt
```

If using virtual environment, ensure it's activated.

#### 5. **Excel Logging Errors**

**Symptoms:** Excel files not created or errors

**Solutions:**
- Ensure `openpyxl` is installed: `pip install openpyxl`
- Check write permissions in `trading_logs/` directory
- Verify disk space available

#### 6. **News Scraper Not Working**

**Symptoms:** News filter always shows "NONE"

**Solutions:**
- Install `beautifulsoup4`: `pip install beautifulsoup4`
- Bot uses mock data fallback if scraping fails (still functional)
- Check internet connection
- Verify news scraper URL is accessible

### Debug Mode

Enable detailed logging by modifying the logging level in `python_mt5_bot.py`:

```python
logging.basicConfig(level=logging.DEBUG)
```

### Testing

Run unit tests:

```bash
pytest tests/test_bot.py
```

### Dry Run Mode

Test the bot without executing real trades:

```env
DRY_RUN=true
```

The bot will:
- Generate signals
- Log everything
- **Not execute real trades**
- Send notifications as normal

---

## 📝 License

This project is licensed under the MIT License. See the LICENSE file for details.

---

## 🤝 Contributing

Contributions are welcome! Please:

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Add tests if applicable
5. Submit a pull request

---

## ⚠️ Disclaimer

**This software is for educational and research purposes only. Trading forex and CFDs carries a high level of risk and may not be suitable for all investors. Past performance is not indicative of future results. Always trade responsibly and never risk more than you can afford to lose.**

**The authors and contributors are not responsible for any financial losses incurred from using this software. Use at your own risk.**

---

## 📞 Support

For issues, questions, or contributions:

- Open an issue on GitHub
- Check existing documentation in the `docs/` folder
- Review the code comments for implementation details

---

## 🆕 Latest Enhancements

### Robustness & Reliability
- ✅ **Circuit Breaker Pattern**: Automatic error recovery with cooldown periods
- ✅ **Data Validation**: Comprehensive validation of all market data
- ✅ **Crash Prevention**: All operations wrapped in error handling

### Advanced Market Analysis
- ✅ **Market Regime Detection**: Automatically adapts to market conditions
- ✅ **Volatility Regime Analysis**: Identifies volatility levels for better risk management
- ✅ **News Sentiment Analysis**: Analyzes news for market bias
- ✅ **Session Timing Optimization**: Finds best trading hours per pair
- ✅ **Historical Performance Analysis**: Uses past data to improve decisions
- ✅ **Adaptive Strategy Selection**: Recommends strategies based on conditions
- ✅ **Market Correlation Analysis**: Prevents overexposure to correlated pairs

### Enhanced Position Sizing
- ✅ **Market Condition Based**: Adjusts size based on market regime
- ✅ **Strategy Performance Based**: Uses historical win rates
- ✅ **Volatility Adjusted**: Adapts to current volatility levels

## 🎯 Quick Start Checklist

- [ ] Python 3.8+ installed
- [ ] MetaTrader 5 installed and running
- [ ] Repository cloned
- [ ] Virtual environment created and activated
- [ ] Dependencies installed (`pip install -r requirements.txt`)
- [ ] `.env` file created with configuration
- [ ] Telegram bot created (optional)
- [ ] MT5 logged in and connected
- [ ] Run `python src/python_mt5_bot.py`
- [ ] Select trading symbol (if prompted)
- [ ] Monitor Telegram notifications (if enabled)

---

**Happy Trading! 🚀📈**
