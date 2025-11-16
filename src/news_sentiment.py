"""
News Sentiment Analysis Module
Analyzes news events and their potential market impact
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional, Literal
import re


@dataclass
class NewsSentiment:
    """Represents news sentiment analysis."""
    sentiment: Literal["bullish", "bearish", "neutral"]
    confidence: float  # 0.0 to 1.0
    impact_score: float  # 0.0 to 1.0
    currency_affected: Optional[str] = None
    description: str = ""


class NewsSentimentAnalyzer:
    """Analyzes news events for sentiment and market impact."""
    
    # Bullish keywords (typically positive for currency)
    BULLISH_KEYWORDS = [
        "strong", "growth", "increase", "rise", "surge", "gain", "positive",
        "beat", "exceed", "expansion", "improvement", "recovery", "optimistic",
        "higher", "upward", "momentum", "robust", "solid", "better than expected"
    ]
    
    # Bearish keywords (typically negative for currency)
    BEARISH_KEYWORDS = [
        "weak", "decline", "fall", "drop", "decrease", "negative", "miss",
        "below", "contraction", "deterioration", "recession", "pessimistic",
        "lower", "downward", "slowdown", "concern", "worry", "worse than expected"
    ]
    
    # High-impact events that typically move markets
    HIGH_IMPACT_EVENTS = [
        "NFP", "Non-Farm Payrolls", "CPI", "FOMC", "Interest Rate Decision",
        "ECB", "GDP", "Unemployment Rate", "Central Bank", "Rate Decision"
    ]
    
    def __init__(self):
        self.logger = logging.getLogger("NewsSentimentAnalyzer")
        self._sentiment_cache: dict[str, NewsSentiment] = {}
    
    def analyze_sentiment(self, news_title: str, news_description: str = "") -> NewsSentiment:
        """
        Analyze sentiment of a news event.
        
        Args:
            news_title: Title of the news event
            news_description: Optional description of the news event
            
        Returns:
            NewsSentiment object
        """
        # Check cache first
        cache_key = f"{news_title}_{news_description}"
        if cache_key in self._sentiment_cache:
            return self._sentiment_cache[cache_key]
        
        text = f"{news_title} {news_description}".upper()
        
        # Count bullish and bearish keywords
        bullish_count = sum(1 for keyword in self.BULLISH_KEYWORDS if keyword.upper() in text)
        bearish_count = sum(1 for keyword in self.BEARISH_KEYWORDS if keyword.upper() in text)
        
        # Determine sentiment
        if bullish_count > bearish_count:
            sentiment = "bullish"
            confidence = min(0.9, 0.5 + (bullish_count - bearish_count) * 0.1)
        elif bearish_count > bullish_count:
            sentiment = "bearish"
            confidence = min(0.9, 0.5 + (bearish_count - bullish_count) * 0.1)
        else:
            sentiment = "neutral"
            confidence = 0.5
        
        # Calculate impact score based on event type
        impact_score = 0.5  # Default medium impact
        for high_impact in self.HIGH_IMPACT_EVENTS:
            if high_impact.upper() in text:
                impact_score = 0.9
                break
        
        # Extract currency from title
        currency_affected = None
        currencies = ["USD", "EUR", "GBP", "JPY", "AUD", "CAD", "CHF", "NZD"]
        for curr in currencies:
            if curr in text or text.startswith(curr):
                currency_affected = curr
                break
        
        # Generate description
        if sentiment == "bullish":
            description = f"Bullish sentiment detected ({bullish_count} positive indicators)"
        elif sentiment == "bearish":
            description = f"Bearish sentiment detected ({bearish_count} negative indicators)"
        else:
            description = "Neutral sentiment - mixed signals"
        
        if currency_affected:
            description += f" - affects {currency_affected}"
        
        result = NewsSentiment(
            sentiment=sentiment,
            confidence=confidence,
            impact_score=impact_score,
            currency_affected=currency_affected,
            description=description
        )
        
        # Cache result
        self._sentiment_cache[cache_key] = result
        return result
    
    def get_market_bias(self, news_events: list) -> tuple[Optional[str], float]:
        """
        Get overall market bias from multiple news events.
        
        Args:
            news_events: List of news event objects with 'title' attribute
            
        Returns:
            (sentiment, confidence) - sentiment is "bullish", "bearish", or None
        """
        if not news_events:
            return None, 0.0
        
        sentiments = []
        for event in news_events[:10]:  # Analyze up to 10 most recent events
            title = getattr(event, 'title', str(event))
            sentiment = self.analyze_sentiment(title)
            sentiments.append(sentiment)
        
        # Aggregate sentiments
        bullish_count = sum(1 for s in sentiments if s.sentiment == "bullish")
        bearish_count = sum(1 for s in sentiments if s.sentiment == "bearish")
        neutral_count = len(sentiments) - bullish_count - bearish_count
        
        if bullish_count > bearish_count and bullish_count > neutral_count:
            confidence = bullish_count / len(sentiments)
            return "bullish", confidence
        elif bearish_count > bullish_count and bearish_count > neutral_count:
            confidence = bearish_count / len(sentiments)
            return "bearish", confidence
        else:
            return None, 0.5  # Neutral/uncertain
    
    def should_avoid_trading(self, news_events: list, minutes_before: int = 30) -> tuple[bool, str]:
        """
        Determine if trading should be avoided based on news sentiment and timing.
        
        Args:
            news_events: List of upcoming news events
            minutes_before: Minutes before news to avoid trading
            
        Returns:
            (should_avoid, reason)
        """
        if not news_events:
            return False, "No upcoming news events"
        
        now = datetime.now(timezone.utc)
        
        for event in news_events:
            event_time = getattr(event, 'time', None)
            if not event_time:
                continue
            
            time_diff = (event_time - now).total_seconds() / 60
            
            # Check if event is within avoidance window
            if 0 <= time_diff <= minutes_before:
                impact = getattr(event, 'impact', 'low')
                title = getattr(event, 'title', 'Unknown event')
                
                if impact == "high":
                    sentiment = self.analyze_sentiment(title)
                    return True, f"High-impact news in {int(time_diff)} min: {title} ({sentiment.sentiment} sentiment)"
        
        return False, "No high-impact news in avoidance window"

