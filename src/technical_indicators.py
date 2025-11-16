"""
Advanced Technical Indicators Module
Provides RSI, MACD, Bollinger Bands, ADX, Stochastic, and other indicators
"""

import numpy as np
import pandas as pd
from typing import Optional, Tuple


def calculate_rsi(series: pd.Series, period: int = 14) -> pd.Series:
    """
    Calculate Relative Strength Index (RSI).
    
    Args:
        series: Price series (typically close prices)
        period: RSI period (default: 14)
        
    Returns:
        RSI values (0-100)
    """
    delta = series.diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    
    rs = gain / loss
    rsi = 100 - (100 / (1 + rs))
    
    return rsi.fillna(50)  # Fill NaN with neutral 50


def calculate_macd(
    series: pd.Series,
    fast_period: int = 12,
    slow_period: int = 26,
    signal_period: int = 9
) -> Tuple[pd.Series, pd.Series, pd.Series]:
    """
    Calculate MACD (Moving Average Convergence Divergence).
    
    Args:
        series: Price series (typically close prices)
        fast_period: Fast EMA period (default: 12)
        slow_period: Slow EMA period (default: 26)
        signal_period: Signal line EMA period (default: 9)
        
    Returns:
        Tuple of (MACD line, Signal line, Histogram)
    """
    ema_fast = series.ewm(span=fast_period, adjust=False).mean()
    ema_slow = series.ewm(span=slow_period, adjust=False).mean()
    
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal_period, adjust=False).mean()
    histogram = macd_line - signal_line
    
    return macd_line, signal_line, histogram


def calculate_bollinger_bands(
    series: pd.Series,
    period: int = 20,
    num_std: float = 2.0
) -> Tuple[pd.Series, pd.Series, pd.Series]:
    """
    Calculate Bollinger Bands.
    
    Args:
        series: Price series (typically close prices)
        period: Moving average period (default: 20)
        num_std: Number of standard deviations (default: 2.0)
        
    Returns:
        Tuple of (Upper Band, Middle Band (SMA), Lower Band)
    """
    sma = series.rolling(window=period).mean()
    std = series.rolling(window=period).std()
    
    upper_band = sma + (std * num_std)
    lower_band = sma - (std * num_std)
    
    return upper_band, sma, lower_band


def calculate_adx(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    period: int = 14
) -> Tuple[pd.Series, pd.Series, pd.Series]:
    """
    Calculate ADX (Average Directional Index) and DI+ / DI-.
    
    Args:
        high: High prices
        low: Low prices
        close: Close prices
        period: ADX period (default: 14)
        
    Returns:
        Tuple of (ADX, DI+, DI-)
    """
    # Calculate True Range
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    
    # Calculate Directional Movement
    plus_dm = high.diff()
    minus_dm = -low.diff()
    
    plus_dm[plus_dm < 0] = 0
    minus_dm[minus_dm < 0] = 0
    
    # Smooth TR and DM
    atr = tr.rolling(window=period).mean()
    plus_di = 100 * (plus_dm.rolling(window=period).mean() / atr)
    minus_di = 100 * (minus_dm.rolling(window=period).mean() / atr)
    
    # Calculate DX and ADX
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    adx = dx.rolling(window=period).mean()
    
    return adx.fillna(0), plus_di.fillna(0), minus_di.fillna(0)


def calculate_stochastic(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    k_period: int = 14,
    d_period: int = 3
) -> Tuple[pd.Series, pd.Series]:
    """
    Calculate Stochastic Oscillator (%K and %D).
    
    Args:
        high: High prices
        low: Low prices
        close: Close prices
        k_period: %K period (default: 14)
        d_period: %D smoothing period (default: 3)
        
    Returns:
        Tuple of (%K, %D)
    """
    lowest_low = low.rolling(window=k_period).min()
    highest_high = high.rolling(window=k_period).max()
    
    k_percent = 100 * ((close - lowest_low) / (highest_high - lowest_low))
    d_percent = k_percent.rolling(window=d_period).mean()
    
    return k_percent.fillna(50), d_percent.fillna(50)


def calculate_obv(close: pd.Series, volume: Optional[pd.Series] = None) -> pd.Series:
    """
    Calculate On-Balance Volume (OBV).
    If volume is not available, uses price change as proxy.
    
    Args:
        close: Close prices
        volume: Volume (optional, uses price change if not available)
        
    Returns:
        OBV values
    """
    if volume is not None:
        obv = (np.sign(close.diff()) * volume).fillna(0).cumsum()
    else:
        # Use price change as volume proxy
        price_change = close.diff()
        obv = (np.sign(price_change) * abs(price_change)).fillna(0).cumsum()
    
    return obv


def detect_divergence(
    price: pd.Series,
    indicator: pd.Series,
    lookback: int = 20
) -> Tuple[bool, bool]:
    """
    Detect bullish and bearish divergences between price and indicator.
    
    Args:
        price: Price series
        indicator: Indicator series (RSI, MACD, etc.)
        lookback: Number of bars to look back
        
    Returns:
        Tuple of (bullish_divergence, bearish_divergence)
    """
    if len(price) < lookback or len(indicator) < lookback:
        return False, False
    
    recent_price = price.tail(lookback)
    recent_indicator = indicator.tail(lookback)
    
    # Find price and indicator peaks/troughs
    price_high_idx = recent_price.idxmax()
    price_low_idx = recent_price.idxmin()
    indicator_high_idx = recent_indicator.idxmax()
    indicator_low_idx = recent_indicator.idxmin()
    
    # Bullish divergence: price makes lower low, indicator makes higher low
    if price_low_idx > price_high_idx:  # Recent low after high
        price_low = recent_price.loc[price_low_idx]
        prev_price_low = recent_price.head(int(price_low_idx - price.index[0])).min() if price_low_idx > price.index[0] else price_low
        
        indicator_low = recent_indicator.loc[indicator_low_idx]
        prev_indicator_low = recent_indicator.head(int(indicator_low_idx - indicator.index[0])).min() if indicator_low_idx > indicator.index[0] else indicator_low
        
        if price_low < prev_price_low and indicator_low > prev_indicator_low:
            return True, False
    
    # Bearish divergence: price makes higher high, indicator makes lower high
    if price_high_idx > price_low_idx:  # Recent high after low
        price_high = recent_price.loc[price_high_idx]
        prev_price_high = recent_price.head(int(price_high_idx - price.index[0])).max() if price_high_idx > price.index[0] else price_high
        
        indicator_high = recent_indicator.loc[indicator_high_idx]
        prev_indicator_high = recent_indicator.head(int(indicator_high_idx - indicator.index[0])).max() if indicator_high_idx > indicator.index[0] else indicator_high
        
        if price_high > prev_price_high and indicator_high < prev_indicator_high:
            return False, True
    
    return False, False


def detect_candlestick_patterns(df: pd.DataFrame) -> dict:
    """
    Detect common candlestick patterns.
    
    Args:
        df: DataFrame with open, high, low, close columns
        
    Returns:
        Dictionary with pattern names and boolean values
    """
    if len(df) < 3:
        return {}
    
    patterns = {}
    
    # Get last 3 candles
    c1 = df.iloc[-3] if len(df) >= 3 else None
    c2 = df.iloc[-2] if len(df) >= 2 else None
    c3 = df.iloc[-1]
    
    if c1 is None or c2 is None:
        return patterns
    
    # Calculate candle body and wick sizes
    def body_size(candle):
        return abs(candle['close'] - candle['open'])
    
    def upper_wick(candle):
        return candle['high'] - max(candle['open'], candle['close'])
    
    def lower_wick(candle):
        return min(candle['open'], candle['close']) - candle['low']
    
    # Bullish patterns
    # Hammer
    if (lower_wick(c3) > 2 * body_size(c3) and 
        upper_wick(c3) < body_size(c3) and
        c3['close'] > c3['open']):
        patterns['hammer'] = True
    
    # Engulfing (bullish)
    if (c2['close'] < c2['open'] and  # Previous bearish
        c3['close'] > c3['open'] and  # Current bullish
        c3['open'] < c2['close'] and
        c3['close'] > c2['open']):
        patterns['bullish_engulfing'] = True
    
    # Three White Soldiers
    if len(df) >= 3:
        if all(df.iloc[-3:]['close'] > df.iloc[-3:]['open']):
            if all(df.iloc[-3:]['close'] > df.iloc[-3:]['close'].shift(1).fillna(0)):
                patterns['three_white_soldiers'] = True
    
    # Bearish patterns
    # Shooting Star
    if (upper_wick(c3) > 2 * body_size(c3) and
        lower_wick(c3) < body_size(c3) and
        c3['close'] < c3['open']):
        patterns['shooting_star'] = True
    
    # Engulfing (bearish)
    if (c2['close'] > c2['open'] and  # Previous bullish
        c3['close'] < c3['open'] and  # Current bearish
        c3['open'] > c2['close'] and
        c3['close'] < c2['open']):
        patterns['bearish_engulfing'] = True
    
    # Three Black Crows
    if len(df) >= 3:
        if all(df.iloc[-3:]['close'] < df.iloc[-3:]['open']):
            if all(df.iloc[-3:]['close'] < df.iloc[-3:]['close'].shift(1).fillna(float('inf'))):
                patterns['three_black_crows'] = True
    
    return patterns


def calculate_fibonacci_levels(
    high: float,
    low: float
) -> dict:
    """
    Calculate Fibonacci retracement levels.
    
    Args:
        high: Swing high
        low: Swing low
        
    Returns:
        Dictionary with Fibonacci levels (0.236, 0.382, 0.5, 0.618, 0.786)
    """
    diff = high - low
    levels = {
        0.0: low,
        0.236: low + diff * 0.236,
        0.382: low + diff * 0.382,
        0.5: low + diff * 0.5,
        0.618: low + diff * 0.618,
        0.786: low + diff * 0.786,
        1.0: high
    }
    return levels


def calculate_momentum(series: pd.Series, period: int = 10) -> pd.Series:
    """
    Calculate Momentum indicator.
    
    Args:
        series: Price series
        period: Momentum period (default: 10)
        
    Returns:
        Momentum values
    """
    return series.diff(period)


def calculate_cci(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    period: int = 20
) -> pd.Series:
    """
    Calculate Commodity Channel Index (CCI).
    
    Args:
        high: High prices
        low: Low prices
        close: Close prices
        period: CCI period (default: 20)
        
    Returns:
        CCI values
    """
    tp = (high + low + close) / 3  # Typical Price
    sma_tp = tp.rolling(window=period).mean()
    mad = tp.rolling(window=period).apply(lambda x: np.abs(x - x.mean()).mean())
    
    cci = (tp - sma_tp) / (0.015 * mad)
    
    return cci.fillna(0)

