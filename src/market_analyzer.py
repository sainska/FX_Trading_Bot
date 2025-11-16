"""
Market Analysis Module
Provides market regime detection, session timing optimization, and historical analysis
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional, Literal
import numpy as np
import pandas as pd
import pytz


@dataclass
class MarketRegime:
    """Represents current market regime."""
    regime: Literal["trending", "ranging", "volatile", "quiet"]
    confidence: float  # 0.0 to 1.0
    trend_strength: float  # ADX-like measure
    volatility_level: float  # Normalized ATR
    description: str


@dataclass
class SessionTiming:
    """Optimal trading session timing for a currency pair."""
    pair: str
    best_sessions: list[str]  # List of best sessions (e.g., ["london", "new_york"])
    best_hours: tuple[int, int]  # (start_hour, end_hour) in UTC
    avg_volatility: float
    avg_spread: float
    recommendation: str


class MarketAnalyzer:
    """Analyzes market conditions and provides trading insights."""
    
    def __init__(self):
        self.logger = logging.getLogger("MarketAnalyzer")
        self._historical_data_cache: dict[str, pd.DataFrame] = {}
        self._regime_history: list[MarketRegime] = []
        
    def detect_market_regime(self, df: pd.DataFrame, lookback: int = 50) -> MarketRegime:
        """
        Detect current market regime: trending, ranging, volatile, or quiet.
        
        Args:
            df: DataFrame with OHLCV data and indicators
            lookback: Number of bars to analyze
            
        Returns:
            MarketRegime object
        """
        if len(df) < lookback:
            lookback = len(df)
        
        if lookback < 10:
            return MarketRegime(
                regime="quiet",
                confidence=0.5,
                trend_strength=0.0,
                volatility_level=0.0,
                description="Insufficient data for regime detection"
            )
        
        recent = df.tail(lookback).copy()
        
        # Calculate trend strength (ADX-like)
        trend_strength = 0.0
        if "adx" in recent.columns:
            trend_strength = recent["adx"].iloc[-1] if not pd.isna(recent["adx"].iloc[-1]) else 0.0
        else:
            # Simple trend strength: EMA separation / ATR
            if "ema_fast" in recent.columns and "ema_slow" in recent.columns and "atr" in recent.columns:
                ema_diff = abs(recent["ema_fast"].iloc[-1] - recent["ema_slow"].iloc[-1])
                atr_val = recent["atr"].iloc[-1] if not pd.isna(recent["atr"].iloc[-1]) else 0.0001
                trend_strength = (ema_diff / atr_val) * 100 if atr_val > 0 else 0.0
        
        # Calculate volatility level (normalized ATR)
        volatility_level = 0.0
        if "atr" in recent.columns:
            atr_values = recent["atr"].dropna()
            if len(atr_values) > 0:
                current_atr = recent["atr"].iloc[-1]
                avg_atr = atr_values.mean()
                volatility_level = (current_atr / avg_atr) if avg_atr > 0 else 1.0
        
        # Calculate price range (for ranging detection)
        price_range = recent["high"].max() - recent["low"].min()
        price_range_pct = (price_range / recent["close"].mean()) * 100 if recent["close"].mean() > 0 else 0.0
        
        # Detect regime
        if trend_strength > 25 and volatility_level > 0.8:
            regime = "trending"
            confidence = min(0.9, trend_strength / 50.0)
            description = f"Strong trending market (trend strength: {trend_strength:.1f})"
        elif trend_strength < 15 and price_range_pct < 1.0:
            regime = "ranging"
            confidence = 0.7
            description = f"Range-bound market (range: {price_range_pct:.2f}%)"
        elif volatility_level > 1.5:
            regime = "volatile"
            confidence = min(0.9, volatility_level / 2.0)
            description = f"High volatility market (volatility: {volatility_level:.2f}x average)"
        else:
            regime = "quiet"
            confidence = 0.6
            description = f"Quiet market conditions (low volatility and weak trend)"
        
        return MarketRegime(
            regime=regime,
            confidence=min(1.0, confidence),
            trend_strength=trend_strength,
            volatility_level=volatility_level,
            description=description
        )
    
    def get_optimal_session_timing(self, symbol: str, df: pd.DataFrame) -> SessionTiming:
        """
        Determine optimal trading session timing for a currency pair.
        
        Args:
            symbol: Trading symbol (e.g., "EURUSD")
            df: Historical DataFrame with time and volatility data
            
        Returns:
            SessionTiming object
        """
        # Extract base and quote currencies
        base_currency = symbol[:3] if len(symbol) >= 6 else "USD"
        quote_currency = symbol[3:6] if len(symbol) >= 6 else "USD"
        
        # Define session hours (UTC)
        sessions = {
            "sydney": (22, 7),  # 22:00 - 07:00 UTC
            "tokyo": (0, 9),    # 00:00 - 09:00 UTC
            "london": (8, 17),  # 08:00 - 17:00 UTC
            "new_york": (13, 22)  # 13:00 - 22:00 UTC
        }
        
        # Calculate session performance (if we have time data)
        session_scores = {}
        if "time" in df.columns and len(df) > 100:
            df["hour"] = pd.to_datetime(df["time"]).dt.hour
            
            for session_name, (start_hour, end_hour) in sessions.items():
                # Handle sessions that span midnight
                if start_hour > end_hour:
                    session_mask = (df["hour"] >= start_hour) | (df["hour"] < end_hour)
                else:
                    session_mask = (df["hour"] >= start_hour) & (df["hour"] < end_hour)
                
                session_data = df[session_mask]
                if len(session_data) > 10:
                    # Score based on volatility and spread
                    avg_volatility = session_data["atr"].mean() if "atr" in session_data.columns else 0.0
                    session_scores[session_name] = avg_volatility
        
        # Determine best sessions based on currency pairs
        best_sessions = []
        if base_currency in ["EUR", "GBP", "CHF"] or quote_currency in ["EUR", "GBP", "CHF"]:
            best_sessions.append("london")
        if base_currency in ["USD"] or quote_currency in ["USD"]:
            best_sessions.append("new_york")
        if base_currency in ["JPY", "AUD", "NZD"] or quote_currency in ["JPY", "AUD", "NZD"]:
            best_sessions.append("tokyo")
            if "AUD" in symbol or "NZD" in symbol:
                best_sessions.append("sydney")
        
        # If no specific match, use London/New York overlap (most liquid)
        if not best_sessions:
            best_sessions = ["london", "new_york"]
        
        # Get best hours (London-New York overlap is typically best: 13:00-17:00 UTC)
        best_hours = (13, 17)  # London-New York overlap
        
        # Calculate average metrics
        avg_volatility = df["atr"].mean() if "atr" in df.columns and len(df) > 0 else 0.0
        avg_spread = 2.0  # Default, would need real spread data
        
        recommendation = f"Trade {symbol} during {', '.join(best_sessions).title()} sessions for optimal liquidity"
        
        return SessionTiming(
            pair=symbol,
            best_sessions=best_sessions,
            best_hours=best_hours,
            avg_volatility=avg_volatility,
            avg_spread=avg_spread,
            recommendation=recommendation
        )
    
    def analyze_historical_performance(self, df: pd.DataFrame, strategy_name: str = "default") -> dict:
        """
        Analyze historical performance to improve future decisions.
        
        Args:
            df: Historical DataFrame with price and indicator data
            strategy_name: Name of strategy to analyze
            
        Returns:
            Dictionary with performance metrics
        """
        if len(df) < 20:
            return {
                "sufficient_data": False,
                "message": "Insufficient historical data"
            }
        
        analysis = {
            "sufficient_data": True,
            "total_bars": len(df),
            "avg_volatility": 0.0,
            "volatility_trend": "stable",
            "best_timeframes": [],
            "correlation_insights": {}
        }
        
        # Calculate average volatility
        if "atr" in df.columns:
            atr_values = df["atr"].dropna()
            if len(atr_values) > 0:
                analysis["avg_volatility"] = float(atr_values.mean())
                
                # Check volatility trend
                if len(atr_values) >= 20:
                    recent_vol = atr_values.tail(10).mean()
                    older_vol = atr_values.head(10).mean()
                    if recent_vol > older_vol * 1.2:
                        analysis["volatility_trend"] = "increasing"
                    elif recent_vol < older_vol * 0.8:
                        analysis["volatility_trend"] = "decreasing"
        
        # Analyze best timeframes (if we have time data)
        if "time" in df.columns:
            df["hour"] = pd.to_datetime(df["time"]).dt.hour
            hour_volatility = df.groupby("hour")["atr"].mean() if "atr" in df.columns else pd.Series()
            if len(hour_volatility) > 0:
                best_hours = hour_volatility.nlargest(3).index.tolist()
                analysis["best_timeframes"] = [int(h) for h in best_hours]
        
        return analysis
    
    def should_trade_in_current_regime(self, regime: MarketRegime, strategy_preferences: dict) -> tuple[bool, str]:
        """
        Determine if trading should proceed based on market regime and strategy preferences.
        
        Args:
            regime: Current market regime
            strategy_preferences: Dict with strategy preferences (e.g., {"prefers_trending": True})
            
        Returns:
            (should_trade, reason)
        """
        prefers_trending = strategy_preferences.get("prefers_trending", True)
        prefers_ranging = strategy_preferences.get("prefers_ranging", False)
        min_confidence = strategy_preferences.get("min_confidence", 0.6)
        
        if regime.confidence < min_confidence:
            return False, f"Regime confidence too low: {regime.confidence:.2f}"
        
        if regime.regime == "trending" and prefers_trending:
            return True, "Trending market matches strategy preference"
        elif regime.regime == "ranging" and prefers_ranging:
            return True, "Ranging market matches strategy preference"
        elif regime.regime == "volatile":
            return False, "Market too volatile - high risk"
        elif regime.regime == "quiet":
            return False, "Market too quiet - low opportunity"
        else:
            return False, f"Market regime ({regime.regime}) doesn't match strategy preferences"
    
    def detect_volatility_regime(self, df: pd.DataFrame, lookback: int = 50) -> Literal["low", "normal", "high", "extreme"]:
        """
        Detect current volatility regime for adaptive strategy selection.
        
        Args:
            df: DataFrame with OHLCV data
            lookback: Number of bars to analyze
            
        Returns:
            Volatility regime: "low", "normal", "high", or "extreme"
        """
        if len(df) < lookback:
            lookback = len(df)
        
        if lookback < 10:
            return "normal"
        
        recent = df.tail(lookback).copy()
        
        if "atr" not in recent.columns:
            return "normal"
        
        atr_values = recent["atr"].dropna()
        if len(atr_values) < 10:
            return "normal"
        
        current_atr = atr_values.iloc[-1]
        avg_atr = atr_values.mean()
        std_atr = atr_values.std()
        
        if std_atr == 0:
            return "normal"
        
        # Calculate z-score
        z_score = (current_atr - avg_atr) / std_atr
        
        if z_score < -1.0:
            return "low"
        elif z_score < 1.0:
            return "normal"
        elif z_score < 2.0:
            return "high"
        else:
            return "extreme"
    
    def get_optimal_entry_exit_times(self, df: pd.DataFrame, symbol: str) -> dict:
        """
        Analyze historical data to determine optimal entry/exit times.
        
        Args:
            df: Historical DataFrame with time and price data
            symbol: Trading symbol
            
        Returns:
            Dictionary with optimal timing recommendations
        """
        if len(df) < 100:
            return {
                "sufficient_data": False,
                "message": "Insufficient historical data"
            }
        
        result = {
            "sufficient_data": True,
            "best_entry_hours": [],
            "best_exit_hours": [],
            "worst_hours": [],
            "avg_volatility_by_hour": {},
            "win_rate_by_hour": {}
        }
        
        if "time" in df.columns:
            df["hour"] = pd.to_datetime(df["time"]).dt.hour
            
            # Calculate average volatility by hour
            if "atr" in df.columns:
                hourly_volatility = df.groupby("hour")["atr"].mean()
                result["avg_volatility_by_hour"] = hourly_volatility.to_dict()
                
                # Best hours for entry (moderate volatility)
                best_hours = hourly_volatility.nlargest(5).index.tolist()
                result["best_entry_hours"] = [int(h) for h in best_hours]
                
                # Worst hours (very low or very high volatility)
                worst_hours = hourly_volatility.nsmallest(3).index.tolist()
                result["worst_hours"] = [int(h) for h in worst_hours]
        
        return result
    
    def calculate_historical_win_rate(self, df: pd.DataFrame, strategy_signals: list) -> dict:
        """
        Calculate historical win rate for strategy signals.
        
        Args:
            df: Historical DataFrame
            strategy_signals: List of historical signal results
            
        Returns:
            Dictionary with win rate statistics
        """
        if not strategy_signals or len(strategy_signals) == 0:
            return {
                "total_signals": 0,
                "win_rate": 0.0,
                "avg_profit": 0.0,
                "avg_loss": 0.0,
                "profit_factor": 0.0
            }
        
        wins = sum(1 for s in strategy_signals if s.get("profit", 0) > 0)
        losses = sum(1 for s in strategy_signals if s.get("profit", 0) < 0)
        total = len(strategy_signals)
        
        win_rate = (wins / total * 100) if total > 0 else 0.0
        
        profits = [s.get("profit", 0) for s in strategy_signals if s.get("profit", 0) > 0]
        losses_list = [abs(s.get("profit", 0)) for s in strategy_signals if s.get("profit", 0) < 0]
        
        avg_profit = sum(profits) / len(profits) if profits else 0.0
        avg_loss = sum(losses_list) / len(losses_list) if losses_list else 0.0
        profit_factor = (avg_profit / avg_loss) if avg_loss > 0 else 0.0
        
        return {
            "total_signals": total,
            "wins": wins,
            "losses": losses,
            "win_rate": win_rate,
            "avg_profit": avg_profit,
            "avg_loss": avg_loss,
            "profit_factor": profit_factor
        }
    
    def get_adaptive_strategy_recommendation(self, regime: MarketRegime, volatility_regime: str) -> dict:
        """
        Recommend which strategies to use based on market conditions.
        
        Args:
            regime: Current market regime
            volatility_regime: Current volatility regime
            
        Returns:
            Dictionary with strategy recommendations
        """
        recommendations = {
            "trend_strategy": False,
            "scalping_strategy": False,
            "swing_strategy": False,
            "breakout_strategy": False,
            "mean_reversion_strategy": False,
            "momentum_strategy": False,
            "divergence_strategy": False,
            "reason": ""
        }
        
        if regime.regime == "trending":
            recommendations["trend_strategy"] = True
            recommendations["momentum_strategy"] = True
            recommendations["swing_strategy"] = True
            recommendations["reason"] = "Trending market - use trend-following strategies"
        elif regime.regime == "ranging":
            recommendations["mean_reversion_strategy"] = True
            recommendations["swing_strategy"] = True
            recommendations["reason"] = "Range-bound market - use mean reversion strategies"
        elif regime.regime == "volatile":
            if volatility_regime in ["high", "extreme"]:
                recommendations["breakout_strategy"] = True
                recommendations["reason"] = "High volatility - use breakout strategies with caution"
            else:
                recommendations["scalping_strategy"] = True
                recommendations["reason"] = "Volatile market - scalping may work"
        else:  # quiet
            recommendations["swing_strategy"] = True
            recommendations["reason"] = "Quiet market - swing trading preferred"
        
        return recommendations

