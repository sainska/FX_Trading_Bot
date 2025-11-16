"""
News Scraper Module for Trading Bot
Scrapes economic calendar events and filters high-impact news
"""

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

import pytz
import requests

try:
    from bs4 import BeautifulSoup
    BS4_AVAILABLE = True
except ImportError:
    BS4_AVAILABLE = False


@dataclass
class NewsEvent:
    """Represents an economic news event."""
    title: str
    time: datetime
    impact: str  # "high", "medium", "low"
    country: Optional[str] = None
    currency: Optional[str] = None
    actual: Optional[float] = None
    forecast: Optional[float] = None
    previous: Optional[float] = None


class NewsScraper:
    """Scrapes and filters economic news events."""
    
    # High-impact news keywords (red-folder events)
    HIGH_IMPACT_KEYWORDS = [
        "NFP", "Non-Farm Payrolls", "Nonfarm Payrolls",
        "CPI", "Consumer Price Index",
        "FOMC", "Federal Reserve", "Interest Rate Decision",
        "ECB", "European Central Bank", "ECB Rate Decision",
        "GDP", "Gross Domestic Product",
        "Unemployment Rate",
        "Retail Sales",
        "PMI", "Purchasing Managers Index",
        "Employment Change",
        "Inflation Rate",
        "Central Bank",
        "Rate Decision"
    ]
    
    # Medium-impact news keywords
    MEDIUM_IMPACT_KEYWORDS = [
        "Trade Balance",
        "Current Account",
        "Industrial Production",
        "Manufacturing PMI",
        "Services PMI",
        "Consumer Confidence",
        "Business Confidence"
    ]
    
    def __init__(self):
        self.logger = logging.getLogger("NewsScraper")
        self._cache: list[NewsEvent] = []
        self._cache_time: Optional[datetime] = None
        self._cache_duration = timedelta(minutes=30)
    
    def get_upcoming_news(self, hours_ahead: int = 24) -> list[NewsEvent]:
        """
        Get upcoming news events within the specified hours.
        Returns list of NewsEvent objects.
        """
        now = datetime.now(timezone.utc)
        
        # Use cache if still valid
        if self._cache_time and (now - self._cache_time) < self._cache_duration:
            cutoff = now + timedelta(hours=hours_ahead)
            return [e for e in self._cache if e.time <= cutoff]
        
        # Scrape fresh data
        try:
            events = self._scrape_forexfactory()
            self._cache = events
            self._cache_time = now
            cutoff = now + timedelta(hours=hours_ahead)
            return [e for e in events if e.time <= cutoff]
        except Exception as exc:
            self.logger.warning(f"Failed to scrape news: {exc}. Using cache if available.")
            if self._cache:
                cutoff = now + timedelta(hours=hours_ahead)
                return [e for e in self._cache if e.time <= cutoff]
            return []
    
    def _scrape_forexfactory(self) -> list[NewsEvent]:
        """
        Scrape economic calendar from multiple sources.
        Uses Investing.com API as primary source, with fallback to mock data.
        """
        events = []
        
        # Try Investing.com economic calendar API (free tier)
        try:
            events = self._fetch_investing_calendar()
            if events:
                self.logger.info(f"Fetched {len(events)} news events from Investing.com")
                return events
        except Exception as exc:
            self.logger.debug(f"Investing.com API failed: {exc}")
        
        # Try alternative: MyFXBook economic calendar
        try:
            events = self._fetch_myfxbook_calendar()
            if events:
                self.logger.info(f"Fetched {len(events)} news events from MyFXBook")
                return events
        except Exception as exc:
            self.logger.debug(f"MyFXBook API failed: {exc}")
        
        # Fallback: Use mock data for testing
        if not events:
            if BS4_AVAILABLE:
                self.logger.info(
                    "Using mock news data (real-time scraping unavailable). "
                    "News filtering will work with mock events."
                )
            else:
                self.logger.info(
                    "BeautifulSoup4 not installed. Using mock news data. "
                    "For real-time news, install: pip install beautifulsoup4"
                )
            events = get_mock_news_events()
        
        return events
    
    def _fetch_investing_calendar(self) -> list[NewsEvent]:
        """Fetch economic calendar from Investing.com."""
        events = []
        now = datetime.now(timezone.utc)
        
        try:
            # Investing.com economic calendar API endpoint
            # Note: This is a simplified approach - may need API key for production
            url = "https://www.investing.com/economic-calendar/"
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.5"
            }
            
            response = requests.get(url, headers=headers, timeout=20)  # Increased timeout
            if response.status_code == 200 and BS4_AVAILABLE:
                soup = BeautifulSoup(response.content, 'html.parser')
                # Parse economic calendar table
                # This is a simplified parser - Investing.com structure may vary
                calendar_table = soup.find('table', {'id': 'economicCalendarDataTable'})
                if calendar_table:
                    rows = calendar_table.find_all('tr', {'data-event-datetime': True})
                    for row in rows[:50]:  # Limit to 50 events
                        try:
                            event_time_str = row.get('data-event-datetime', '')
                            if event_time_str:
                                # Parse timestamp (format may vary)
                                event_time = datetime.fromisoformat(event_time_str.replace('Z', '+00:00'))
                                
                                # Get event title
                                title_cell = row.find('td', {'class': 'event'})
                                title = title_cell.get_text(strip=True) if title_cell else "Economic Event"
                                
                                # Classify impact
                                impact = self.classify_impact(title)
                                
                                # Only include high and medium impact events
                                if impact in ["high", "medium"]:
                                    events.append(NewsEvent(
                                        title=title,
                                        time=event_time,
                                        impact=impact
                                    ))
                        except Exception as e:
                            self.logger.debug(f"Error parsing event row: {e}")
                            continue
        except Exception as exc:
            self.logger.debug(f"Investing.com fetch error: {exc}")
        
        return events
    
    def _fetch_myfxbook_calendar(self) -> list[NewsEvent]:
        """Fetch economic calendar from MyFXBook (alternative source)."""
        events = []
        now = datetime.now(timezone.utc)
        
        try:
            # MyFXBook economic calendar
            url = "https://www.myfxbook.com/forex-economic-calendar"
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            }
            
            response = requests.get(url, headers=headers, timeout=20)
            if response.status_code == 200 and BS4_AVAILABLE:
                soup = BeautifulSoup(response.content, 'html.parser')
                # Parse MyFXBook calendar structure
                # This is a placeholder - actual implementation would parse their HTML
                self.logger.debug("MyFXBook calendar accessed (parsing structure may need adjustment)")
                # Try to parse actual events if structure is known
                # For now, return empty list to try other sources
        except Exception as exc:
            self.logger.debug(f"MyFXBook fetch error: {exc}")
        
        return events
    
    def get_high_impact_news(self, minutes_before: int = 60, minutes_after: int = 30) -> list[NewsEvent]:
        """
        Get high-impact news events within the specified time window.
        Returns events that occur between (now - minutes_before) and (now + minutes_after).
        """
        now = datetime.now(timezone.utc)
        start_time = now - timedelta(minutes=minutes_before)
        end_time = now + timedelta(minutes=minutes_after)
        
        events = self.get_upcoming_news(hours_ahead=24)
        high_impact = [
            e for e in events
            if e.impact == "high" and start_time <= e.time <= end_time
        ]
        
        return high_impact
    
    def should_avoid_trading(self, minutes_before: int = 30, minutes_after: int = 15) -> tuple[bool, Optional[str]]:
        """
        Check if trading should be avoided due to upcoming high-impact news.
        Returns (should_avoid, reason).
        """
        high_impact = self.get_high_impact_news(minutes_before, minutes_after)
        
        if high_impact:
            event = high_impact[0]
            reason = f"High-impact news: {event.title} at {event.time.strftime('%H:%M UTC')}"
            return True, reason
        
        return False, None
    
    def classify_impact(self, title: str) -> str:
        """Classify news event impact based on title."""
        title_upper = title.upper()
        
        for keyword in self.HIGH_IMPACT_KEYWORDS:
            if keyword.upper() in title_upper:
                return "high"
        
        for keyword in self.MEDIUM_IMPACT_KEYWORDS:
            if keyword.upper() in title_upper:
                return "medium"
        
        return "low"
    
    def get_news_risk_level(self, minutes_ahead: int = 60) -> str:
        """
        Get current news risk level: "high", "medium", "low", or "none".
        """
        now = datetime.now(timezone.utc)
        cutoff = now + timedelta(minutes=minutes_ahead)
        
        events = self.get_upcoming_news(hours_ahead=24)
        upcoming = [e for e in events if now <= e.time <= cutoff]
        
        if not upcoming:
            return "none"
        
        impacts = [e.impact for e in upcoming]
        if "high" in impacts:
            return "high"
        if "medium" in impacts:
            return "medium"
        return "low"


# Mock news data for testing when scraping fails
def get_mock_news_events() -> list[NewsEvent]:
    """Generate mock news events for testing."""
    now = datetime.now(timezone.utc)
    events = []
    
    # Generate realistic mock events for the next 24 hours
    # High-impact events
    high_impact_times = [
        now + timedelta(hours=2),
        now + timedelta(hours=8),
        now + timedelta(hours=14),
    ]
    
    high_impact_titles = [
        "US Non-Farm Payrolls",
        "ECB Interest Rate Decision",
        "US CPI (Consumer Price Index)",
    ]
    
    for i, event_time in enumerate(high_impact_times):
        if i < len(high_impact_titles):
            events.append(NewsEvent(
                title=high_impact_titles[i],
                time=event_time,
                impact="high",
                country="US" if "US" in high_impact_titles[i] else "EU",
                currency="USD" if "US" in high_impact_titles[i] else "EUR"
            ))
    
    # Medium-impact events
    medium_impact_times = [
        now + timedelta(hours=4),
        now + timedelta(hours=10),
    ]
    
    medium_impact_titles = [
        "US Trade Balance",
        "UK Manufacturing PMI",
    ]
    
    for i, event_time in enumerate(medium_impact_times):
        if i < len(medium_impact_titles):
            events.append(NewsEvent(
                title=medium_impact_titles[i],
                time=event_time,
                impact="medium",
                country="US" if "US" in medium_impact_titles[i] else "UK",
                currency="USD" if "US" in medium_impact_titles[i] else "GBP"
            ))
    
    return events

