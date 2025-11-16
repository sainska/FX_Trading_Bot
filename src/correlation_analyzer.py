"""
Market Correlation Analysis Module
Analyzes correlations between currency pairs to avoid overexposure
"""

import logging
from typing import Optional, dict, list
import pandas as pd
import numpy as np


class CorrelationAnalyzer:
    """Analyzes correlations between currency pairs."""
    
    def __init__(self):
        self.logger = logging.getLogger("CorrelationAnalyzer")
        self._correlation_cache: dict[str, dict] = {}
        self._correlation_window: int = 100  # Bars to use for correlation
    
    def calculate_pair_correlation(self, df1: pd.DataFrame, df2: pd.DataFrame, 
                                   symbol1: str, symbol2: str) -> float:
        """
        Calculate correlation between two currency pairs.
        
        Args:
            df1: DataFrame for first symbol
            df2: DataFrame for second symbol
            symbol1: First trading symbol
            symbol2: Second trading symbol
            
        Returns:
            Correlation coefficient (-1.0 to 1.0)
        """
        if len(df1) < 20 or len(df2) < 20:
            return 0.0
        
        # Use recent data
        window = min(len(df1), len(df2), self._correlation_window)
        recent1 = df1.tail(window)["close"].values
        recent2 = df2.tail(window)["close"].values
        
        # Calculate returns
        returns1 = np.diff(recent1) / recent1[:-1]
        returns2 = np.diff(recent2) / recent2[:-1]
        
        if len(returns1) != len(returns2) or len(returns1) < 10:
            return 0.0
        
        # Calculate correlation
        correlation = np.corrcoef(returns1, returns2)[0, 1]
        
        if np.isnan(correlation):
            return 0.0
        
        return float(correlation)
    
    def get_currency_group(self, symbol: str) -> str:
        """
        Get currency group for a symbol.
        
        Args:
            symbol: Trading symbol (e.g., "EURUSD")
            
        Returns:
            Currency group name
        """
        if len(symbol) < 6:
            return "unknown"
        
        base = symbol[:3]
        quote = symbol[3:6]
        
        # Major pairs
        majors = ["EUR", "GBP", "USD", "JPY", "AUD", "CAD", "CHF", "NZD"]
        
        if base in majors and quote in majors:
            if "USD" in symbol:
                return "major_usd"
            elif "EUR" in symbol or "GBP" in symbol:
                return "major_european"
            elif "JPY" in symbol:
                return "major_asian"
            else:
                return "major_other"
        
        return "exotic"
    
    def check_overexposure(self, current_positions: list, new_symbol: str, 
                          max_correlation: float = 0.7) -> tuple[bool, str, dict]:
        """
        Check if adding a new position would create overexposure.
        
        Args:
            current_positions: List of current position symbols
            new_symbol: Symbol for new position
            max_correlation: Maximum allowed correlation (default: 0.7)
            
        Returns:
            (is_overexposed, reason, correlation_details)
        """
        if not current_positions:
            return False, "No existing positions", {}
        
        # Get currency groups
        new_group = self.get_currency_group(new_symbol)
        
        # Check if we already have positions in same currency group
        existing_groups = {}
        for pos_symbol in current_positions:
            group = self.get_currency_group(pos_symbol)
            existing_groups[group] = existing_groups.get(group, 0) + 1
        
        # Check for same currency group exposure
        if new_group in existing_groups:
            count = existing_groups[new_group]
            if count >= 2:  # Already have 2+ positions in same group
                return True, f"Already have {count} positions in {new_group} group", {
                    "group": new_group,
                    "count": count
                }
        
        # Check for USD exposure (most common)
        if new_group == "major_usd" and existing_groups.get("major_usd", 0) >= 2:
            return True, "High USD exposure - already have multiple USD pairs", {
                "group": "major_usd",
                "count": existing_groups.get("major_usd", 0)
            }
        
        return False, "No overexposure detected", {
            "new_group": new_group,
            "existing_groups": existing_groups
        }
    
    def get_portfolio_diversity_score(self, positions: list) -> dict:
        """
        Calculate portfolio diversity score.
        
        Args:
            positions: List of position symbols
            
        Returns:
            Dictionary with diversity metrics
        """
        if not positions:
            return {
                "score": 1.0,
                "unique_groups": 0,
                "total_positions": 0,
                "recommendation": "No positions - fully diversified"
            }
        
        groups = {}
        for symbol in positions:
            group = self.get_currency_group(symbol)
            groups[group] = groups.get(group, 0) + 1
        
        unique_groups = len(groups)
        total_positions = len(positions)
        
        # Diversity score: more groups = better (max 1.0)
        # Penalize if too many positions in same group
        max_in_group = max(groups.values()) if groups else 0
        diversity_score = (unique_groups / total_positions) if total_positions > 0 else 1.0
        
        # Penalize if any group has > 2 positions
        if max_in_group > 2:
            diversity_score *= 0.7
        
        if diversity_score >= 0.8:
            recommendation = "Well diversified portfolio"
        elif diversity_score >= 0.5:
            recommendation = "Moderately diversified - consider spreading risk"
        else:
            recommendation = "Low diversity - high concentration risk"
        
        return {
            "score": min(1.0, diversity_score),
            "unique_groups": unique_groups,
            "total_positions": total_positions,
            "group_distribution": groups,
            "max_in_group": max_in_group,
            "recommendation": recommendation
        }
    
    def recommend_position_adjustment(self, positions: list, max_positions: int = 3) -> dict:
        """
        Recommend position adjustments for better diversification.
        
        Args:
            positions: List of current position symbols
            max_positions: Maximum recommended positions
            
        Returns:
            Dictionary with recommendations
        """
        if len(positions) <= max_positions:
            diversity = self.get_portfolio_diversity_score(positions)
            if diversity["score"] >= 0.7:
                return {
                    "action": "maintain",
                    "reason": "Portfolio is well diversified",
                    "diversity_score": diversity["score"]
                }
        
        # Check for overexposure
        groups = {}
        for symbol in positions:
            group = self.get_currency_group(symbol)
            groups[group] = groups.get(group, 0) + 1
        
        overexposed_groups = [g for g, count in groups.items() if count > 2]
        
        if overexposed_groups:
            return {
                "action": "reduce",
                "reason": f"Overexposed to {', '.join(overexposed_groups)}",
                "overexposed_groups": overexposed_groups,
                "recommendation": "Close some positions in overexposed groups"
            }
        
        if len(positions) > max_positions:
            return {
                "action": "reduce",
                "reason": f"Too many positions ({len(positions)} > {max_positions})",
                "recommendation": f"Reduce to {max_positions} positions for better risk management"
            }
        
        return {
            "action": "maintain",
            "reason": "Portfolio is within limits",
            "diversity_score": self.get_portfolio_diversity_score(positions)["score"]
        }

