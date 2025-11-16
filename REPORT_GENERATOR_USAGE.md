# Trading Bot Report Generator - Usage Guide

## Overview

The Enhanced Report Generator (`report_generator.py`) is a comprehensive tool that generates detailed Excel reports with advanced analysis of your trading bot's performance. It provides:

- **Market Trend Analysis** - Identifies market bias, volatility levels, and trading activity
- **Profit Analysis** - Analyzes profit patterns, consistency, and optimization opportunities
- **Account Health Assessment** - Monitors account health, risk levels, and drawdown status
- **Actionable Recommendations** - Provides specific recommendations based on analysis
- **Complete Activity Logs** - Captures all trades, signals, positions, events, and risk events
- **Telegram Integration** - Automatically sends reports to Telegram upon generation

## Features

### Time Period Selection

The generator supports 12 different time periods:

1. **1 Minute** - Ultra-short term analysis
2. **5 Minutes** - Short-term analysis
3. **30 Minutes** - Intraday analysis
4. **1 Hour** - Hourly analysis
5. **6 Hours** - Half-day analysis
6. **12 Hours** - Daily half-session analysis
7. **24 Hours** - Full day analysis
8. **1 Week** - Weekly analysis
9. **1 Month** - Monthly analysis
10. **3 Months (Quarterly)** - Quarterly analysis
11. **6 Months (Semiannually)** - Semi-annual analysis
12. **1 Year (Annually)** - Annual analysis

## Usage

### Basic Usage

Run the report generator interactively:

```bash
cd src
python report_generator.py
```

The interactive menu will appear, allowing you to select a time period for report generation.

### Programmatic Usage

You can also use the report generator programmatically:

```python
from trading_storage import TradingStorage
from report_generator import ReportGenerator

# Initialize storage (use the same instance as your bot)
storage = TradingStorage(log_dir="trading_logs")

# Initialize report generator with optional Telegram credentials
# If not provided, will try to get from environment variables
generator = ReportGenerator(
    storage,
    telegram_bot_token="YOUR_BOT_TOKEN",  # Optional
    telegram_chat_id="YOUR_CHAT_ID"       # Optional
)

# Generate a report for a specific period
# Options: "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12"
file_path = generator.generate_report("7")  # 24-hour report

if file_path:
    print(f"Report saved to: {file_path}")
    # Report is automatically sent to Telegram if enabled
```

### Integration with Trading Bot

The report generator automatically uses the same `TradingStorage` instance that your bot uses, ensuring all bot activities are captured in the reports.

## Report Contents

Each generated Excel report contains the following sheets:

### 1. Executive Summary
- Report period information
- Key trading performance metrics
- Account performance metrics
- Quick overview of results

### 2. Market Analysis
- Market bias (Bullish/Bearish/Neutral)
- Volatility levels (High/Moderate/Low)
- Trading activity levels
- Signal analysis
- Market-based recommendations

### 3. Profit Analysis
- Total profit and profit trends
- Profit consistency analysis
- Profit optimization score
- Profit-based recommendations

### 4. Account Analysis
- Account health status
- Risk level assessment
- Drawdown analysis
- Equity trend analysis
- Risk management recommendations

### 5. Recommendations
- Strategy recommendations
- Market-based recommendations
- Profit optimization recommendations
- Risk management recommendations
- Overall trading guidelines

### 6. Performance Analysis
- Key Performance Indicators (KPIs)
- Target vs. Actual comparisons
- Performance status indicators

### 7. Trades
- Complete log of all trades
- Trade details, timestamps, profits/losses
- Entry/exit information

### 8. Signals
- All trading signals generated
- Signal types (BUY/SELL)
- Execution status
- Signal quality metrics

### 9. Positions
- All position changes
- Open, modify, and close actions
- Position details and P&L

### 10. Account History
- Account snapshots over time
- Balance and equity changes
- Drawdown tracking

### 11. Events
- All bot events
- System events
- Error events
- Status updates

### 12. Risk Management
- Risk events
- Risk management actions
- Risk warnings and alerts

### 13. Daily Statistics
- Daily trade counts
- Daily win/loss statistics
- Daily profit/loss
- Daily volume

## Analysis Features

### Market Trend Analysis

The generator analyzes:
- **Market Bias**: Determines if the market is bullish, bearish, or neutral based on signal ratios
- **Volatility Level**: Assesses market volatility from equity fluctuations
- **Trading Activity**: Evaluates trading frequency and activity levels

### Profit Analysis

The generator provides:
- **Profit Trends**: Identifies if profits are improving, declining, or stable
- **Profit Consistency**: Measures how consistent profits are over time
- **Optimization Score**: Calculates a score (0-100) indicating profit optimization potential

### Account Health Analysis

The generator monitors:
- **Account Health**: Overall health status (Excellent/Healthy/Caution/At Risk/Critical)
- **Risk Level**: Current risk assessment (Low/Moderate/High)
- **Drawdown Status**: Drawdown severity (Acceptable/Elevated/Critical)
- **Equity Trend**: Direction of equity movement (Rising/Stable/Falling)
- **Growth Rate**: Monthly balance growth rate

## Recommendations

The generator provides actionable recommendations in several categories:

### Market Recommendations
- Adjustments based on market bias
- Volatility-based position sizing suggestions
- Trading activity recommendations

### Profit Recommendations
- Win rate optimization suggestions
- Profit factor improvements
- Profit consistency enhancements

### Risk Recommendations
- Drawdown management strategies
- Risk reduction actions
- Account protection measures

### Strategy Recommendations
- Strategy parameter adjustments
- Entry/exit criteria reviews
- Trade frequency optimizations

### Overall Guidelines
- General trading best practices
- Risk management principles
- Strategy optimization tips

## File Naming Convention

Reports are saved with the following naming convention:

```
Enhanced_Trading_Report_{period_key}_{start_date}_{end_date}.xlsx
```

Example:
```
Enhanced_Trading_Report_24hour_20241113_143000_20241114_143000.xlsx
```

## Telegram Integration

The report generator can automatically send reports to Telegram upon generation. To enable:

1. **Set Environment Variables:**
   ```bash
   # In your .env file or system environment
   TELEGRAM_BOT_TOKEN=your_bot_token_here
   TELEGRAM_CHAT_ID=your_chat_id_here
   ```

2. **Or Pass Credentials Programmatically:**
   ```python
   generator = ReportGenerator(
       storage,
       telegram_bot_token="your_token",
       telegram_chat_id="your_chat_id"
   )
   ```

When enabled, reports are automatically sent to Telegram with a caption containing:
- Report period name
- Start and end dates
- Generation timestamp

The generator will show Telegram status when started:
- ✅ **ENABLED** - Reports will be sent automatically
- ❌ **DISABLED** - Set environment variables to enable

## Requirements

- Python 3.7+
- pandas
- numpy
- openpyxl (for Excel generation)
- requests (for Telegram integration)
- python-dotenv (optional, for .env file support)
- trading_storage module (from the same project)

## Notes

- The report generator uses the same `TradingStorage` instance as your trading bot
- All bot activities are automatically captured in the storage
- Reports are saved in the same directory as configured in `TradingStorage` (default: `trading_logs/`)
- The generator analyzes all data within the selected time period
- Reports include comprehensive analysis even if some data is missing

## Troubleshooting

### Import Error
If you get an import error for `trading_storage`, make sure:
- Both files are in the same directory (`src/`)
- You're running from the correct directory
- The Python path includes the `src` directory

### No Data in Report
If the report is empty or missing data:
- Ensure your trading bot has been running and logging data
- Check that `TradingStorage` is properly initialized in your bot
- Verify that the selected time period contains trading activity

### Excel File Not Generated
If Excel files aren't being generated:
- Install openpyxl: `pip install openpyxl`
- Check file permissions in the log directory
- Review error logs for specific issues

## Example Output

When you run the generator, you'll see:

```
======================================================================
                    TRADING BOT REPORT GENERATOR
======================================================================

Select time period for report generation:

  [ 1] 1 Minute
  [ 2] 5 Minutes
  [ 3] 30 Minutes
  [ 4] 1 Hour
  [ 5] 6 Hours
  [ 6] 12 Hours
  [ 7] 24 Hours
  [ 8] 1 Week
  [ 9] 1 Month
  [10] 3 Months (Quarterly)
  [11] 6 Months (Semiannually)
  [12] 1 Year (Annually)

  [ 0] Exit
======================================================================

Enter your selection (0-12): 7

📊 Generating 24 Hours report...
   Period: 2024-11-13 14:30:00 to 2024-11-14 14:30:00
✅ Report generated successfully: trading_logs/Enhanced_Trading_Report_24hour_20241113_143000_20241114_143000.xlsx
```

## Best Practices

1. **Regular Reports**: Generate reports regularly to monitor performance
2. **Compare Periods**: Compare reports from different time periods to identify trends
3. **Review Recommendations**: Act on the recommendations provided in each report
4. **Monitor Account Health**: Pay special attention to account health metrics
5. **Track Improvements**: Use reports to track improvements over time

## Support

For issues or questions, refer to the main trading bot documentation or check the code comments in `report_generator.py`.

