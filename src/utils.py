def calculate_ema(prices, period):
    """Calculate the Exponential Moving Average (EMA) for a given list of prices."""
    if len(prices) < period:
        return None
    ema = [sum(prices[:period]) / period]  # Start with the simple average for the first period
    multiplier = 2 / (period + 1)
    for price in prices[period:]:
        ema.append((price - ema[-1]) * multiplier + ema[-1])
    return ema

def calculate_atr(highs, lows, closes, period):
    """Calculate the Average True Range (ATR) for a given list of high, low, and close prices."""
    if len(highs) < period:
        return None
    tr = []
    for i in range(1, len(highs)):
        high_low = highs[i] - lows[i]
        high_prev_close = abs(highs[i] - closes[i - 1])
        low_prev_close = abs(lows[i] - closes[i - 1])
        tr.append(max(high_low, high_prev_close, low_prev_close))
    atr = [sum(tr[:period]) / period]  # Start with the simple average for the first period
    for i in range(period, len(tr)):
        atr.append((atr[-1] * (period - 1) + tr[i]) / period)
    return atr

def preprocess_data(df):
    """Preprocess the DataFrame for trading signals."""
    df['ema_fast'] = calculate_ema(df['close'].tolist(), 21)
    df['ema_slow'] = calculate_ema(df['close'].tolist(), 55)
    df['atr'] = calculate_atr(df['high'].tolist(), df['low'].tolist(), df['close'].tolist(), 14)
    return df.dropna()  # Drop rows with NaN values after calculations