"""
Comprehensive Trading Bot Report Generator

This module provides an interactive report generation system with:
- Time-based trigger selection menu (1 minute to annually)
- Enhanced market analysis and trend detection
- Profit analysis and recommendations
- Account analysis and risk assessment
- Comprehensive Excel report generation with all bot activities
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional, Dict, List, Tuple

import numpy as np
import pandas as pd

try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False

try:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.chart import LineChart, Reference, BarChart
    OPENPYXL_AVAILABLE = True
except ImportError:
    OPENPYXL_AVAILABLE = False

try:
    from trading_storage import TradingStorage
except ImportError:
    # Try relative import if absolute fails
    try:
        from .trading_storage import TradingStorage
    except ImportError:
        import sys
        from pathlib import Path
        # Add src directory to path
        src_path = Path(__file__).parent
        if str(src_path) not in sys.path:
            sys.path.insert(0, str(src_path))
        from trading_storage import TradingStorage


class ReportGenerator:
    """
    Comprehensive report generator with enhanced analysis and market insights.
    
    Features:
    - Interactive time period selection menu
    - Market trend analysis
    - Profit optimization recommendations
    - Account health assessment
    - Comprehensive Excel reports
    """
    
    # Time period definitions
    TIME_PERIODS = {
        "1": {
            "name": "1 Minute",
            "delta": timedelta(minutes=1),
            "key": "1min"
        },
        "2": {
            "name": "5 Minutes",
            "delta": timedelta(minutes=5),
            "key": "5min"
        },
        "3": {
            "name": "30 Minutes",
            "delta": timedelta(minutes=30),
            "key": "30min"
        },
        "4": {
            "name": "1 Hour",
            "delta": timedelta(hours=1),
            "key": "1hour"
        },
        "5": {
            "name": "6 Hours",
            "delta": timedelta(hours=6),
            "key": "6hour"
        },
        "6": {
            "name": "12 Hours",
            "delta": timedelta(hours=12),
            "key": "12hour"
        },
        "7": {
            "name": "24 Hours",
            "delta": timedelta(days=1),
            "key": "24hour"
        },
        "8": {
            "name": "1 Week",
            "delta": timedelta(weeks=1),
            "key": "1week"
        },
        "9": {
            "name": "1 Month",
            "delta": timedelta(days=30),
            "key": "1month"
        },
        "10": {
            "name": "3 Months (Quarterly)",
            "delta": timedelta(days=90),
            "key": "3month"
        },
        "11": {
            "name": "6 Months (Semiannually)",
            "delta": timedelta(days=180),
            "key": "6month"
        },
        "12": {
            "name": "1 Year (Annually)",
            "delta": timedelta(days=365),
            "key": "1year"
        }
    }
    
    def __init__(self, storage: TradingStorage, telegram_bot_token: Optional[str] = None, telegram_chat_id: Optional[str] = None):
        """
        Initialize the report generator.
        
        Args:
            storage: TradingStorage instance containing all trading data
            telegram_bot_token: Telegram bot token (optional, will try env var if not provided)
            telegram_chat_id: Telegram chat ID (optional, will try env var if not provided)
        """
        self.storage = storage
        self.logger = logging.getLogger("ReportGenerator")
        
        # Get Telegram credentials from parameters or environment variables
        self.telegram_bot_token = telegram_bot_token or os.getenv("TELEGRAM_BOT_TOKEN")
        self.telegram_chat_id = telegram_chat_id or os.getenv("TELEGRAM_CHAT_ID")
        self.telegram_enabled = bool(self.telegram_bot_token and self.telegram_chat_id)
        
    def display_menu(self) -> None:
        """Display the interactive time period selection menu."""
        print("\n" + "="*70)
        print(" " * 20 + "TRADING BOT REPORT GENERATOR")
        print("="*70)
        print("\nSelect time period for report generation:\n")
        
        for key, period in self.TIME_PERIODS.items():
            print(f"  [{key:>2}] {period['name']}")
        
        print("\n  [ 0] Exit")
        print("="*70)
        print()
    
    def get_user_selection(self) -> Optional[str]:
        """
        Get user selection from menu.
        
        Returns:
            Selected period key or None if exit
        """
        while True:
            try:
                selection = input("Enter your selection (0-12): ").strip()
                
                if selection == "0":
                    return None
                
                if selection in self.TIME_PERIODS:
                    return selection
                
                print(f"❌ Invalid selection. Please enter a number between 0-12.")
            except KeyboardInterrupt:
                print("\n\nExiting...")
                return None
            except Exception as e:
                print(f"❌ Error: {e}")
    
    def generate_report(self, period_selection: str) -> Optional[Path]:
        """
        Generate comprehensive report for selected time period.
        
        Args:
            period_selection: Selection key from TIME_PERIODS
            
        Returns:
            Path to generated Excel file or None
        """
        if period_selection not in self.TIME_PERIODS:
            self.logger.error(f"Invalid period selection: {period_selection}")
            return None
        
        period_info = self.TIME_PERIODS[period_selection]
        end_date = datetime.now(timezone.utc)
        start_date = end_date - period_info["delta"]
        
        print(f"\n📊 Generating {period_info['name']} report...")
        print(f"   Period: {start_date.strftime('%Y-%m-%d %H:%M:%S')} to {end_date.strftime('%Y-%m-%d %H:%M:%S')}")
        
        # Generate comprehensive report
        file_path = self._generate_enhanced_excel_report(
            period_info["key"],
            period_info["name"],
            start_date,
            end_date
        )
        
        if file_path:
            print(f"✅ Report generated successfully: {file_path}")
            
            # Send report to Telegram if enabled
            if self.telegram_enabled:
                caption = (
                    f"📊 Enhanced Trading Report - {period_info['name']}\n\n"
                    f"Period: {start_date.strftime('%Y-%m-%d %H:%M:%S')} to {end_date.strftime('%Y-%m-%d %H:%M:%S')}\n"
                    f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}"
                )
                if self._send_telegram_file(file_path, caption):
                    print("📤 Report sent to Telegram successfully")
                else:
                    print("⚠️  Failed to send report to Telegram (check logs for details)")
        else:
            print("❌ Failed to generate report. Check logs for details.")
        
        return file_path
    
    def _send_telegram_file(self, file_path: Path, caption: str) -> bool:
        """
        Send a file to Telegram.
        
        Args:
            file_path: Path to the file to send
            caption: Caption text for the file
            
        Returns:
            True if sent successfully, False otherwise
        """
        if not self.telegram_enabled:
            return False
        
        if not REQUESTS_AVAILABLE:
            self.logger.warning("requests library not available. Cannot send file to Telegram.")
            return False
        
        if not file_path.exists():
            self.logger.error(f"File not found: {file_path}")
            return False
        
        try:
            url = f"https://api.telegram.org/bot{self.telegram_bot_token}/sendDocument"
            with open(file_path, 'rb') as f:
                files = {'document': (file_path.name, f, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')}
                data = {
                    'chat_id': str(self.telegram_chat_id),
                    'caption': caption,
                }
                resp = requests.post(url, files=files, data=data, timeout=60)
                resp.raise_for_status()
                result = resp.json()
                if result.get("ok"):
                    self.logger.info(f"Report sent to Telegram: {file_path.name}")
                    return True
                else:
                    error_desc = result.get("description", "Unknown error")
                    self.logger.warning(f"Telegram API error: {error_desc}")
                    return False
        except requests.exceptions.RequestException as exc:
            self.logger.warning(f"Failed to send file to Telegram: {exc}")
            return False
        except Exception as exc:
            self.logger.error(f"Unexpected error sending file to Telegram: {exc}", exc_info=True)
            return False
    
    def _generate_enhanced_excel_report(
        self,
        period_key: str,
        period_name: str,
        start_date: datetime,
        end_date: datetime
    ) -> Optional[Path]:
        """
        Generate enhanced Excel report with comprehensive analysis.
        
        Args:
            period_key: Short key for period
            period_name: Full name of period
            start_date: Start of reporting period
            end_date: End of reporting period
            
        Returns:
            Path to generated file or None
        """
        if not OPENPYXL_AVAILABLE:
            self.logger.error("openpyxl not available. Cannot generate Excel reports.")
            return None
        
        try:
            wb = Workbook()
            wb.remove(wb.active)
            
            # Style definitions
            header_fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
            header_font = Font(bold=True, color="FFFFFF", size=11)
            title_font = Font(bold=True, size=14)
            subheader_font = Font(bold=True, size=12)
            border = Border(
                left=Side(style='thin'),
                right=Side(style='thin'),
                top=Side(style='thin'),
                bottom=Side(style='thin')
            )
            
            # Calculate comprehensive analysis
            analysis = self.storage.calculate_comprehensive_analysis(start_date, end_date)
            
            # Enhanced analysis
            market_analysis = self._analyze_market_trends(start_date, end_date)
            profit_analysis = self._analyze_profits(start_date, end_date)
            account_analysis = self._analyze_account_health(start_date, end_date)
            recommendations = self._generate_recommendations(analysis, market_analysis, profit_analysis, account_analysis)
            
            # 1. Executive Summary Sheet
            ws_summary = wb.create_sheet("Executive Summary", 0)
            self._create_enhanced_summary_sheet(
                ws_summary, analysis, period_name, start_date, end_date,
                header_fill, header_font, title_font, border
            )
            
            # 2. Market Analysis Sheet
            ws_market = wb.create_sheet("Market Analysis")
            self._create_market_analysis_sheet(
                ws_market, market_analysis, recommendations,
                header_fill, header_font, title_font, border
            )
            
            # 3. Profit Analysis Sheet
            ws_profit = wb.create_sheet("Profit Analysis")
            self._create_profit_analysis_sheet(
                ws_profit, profit_analysis, recommendations,
                header_fill, header_font, title_font, border
            )
            
            # 4. Account Analysis Sheet
            ws_account = wb.create_sheet("Account Analysis")
            self._create_account_analysis_sheet(
                ws_account, account_analysis, recommendations,
                header_fill, header_font, title_font, border
            )
            
            # 5. Recommendations & Guidelines Sheet
            ws_recommendations = wb.create_sheet("Recommendations")
            self._create_recommendations_sheet(
                ws_recommendations, recommendations, analysis,
                header_fill, header_font, title_font, border
            )
            
            # 6. Performance Analysis Sheet
            ws_performance = wb.create_sheet("Performance Analysis")
            self._create_performance_sheet(
                ws_performance, analysis,
                header_fill, header_font, title_font, border
            )
            
            # 7. Trades Sheet
            if self.storage.trades:
                ws_trades = wb.create_sheet("Trades")
                self._create_data_sheet(
                    ws_trades, self.storage.trades, "Trades",
                    start_date, end_date,
                    header_fill, header_font, border
                )
            
            # 8. Signals Sheet
            if self.storage.signals:
                ws_signals = wb.create_sheet("Signals")
                self._create_data_sheet(
                    ws_signals, self.storage.signals, "Signals",
                    start_date, end_date,
                    header_fill, header_font, border
                )
            
            # 9. Positions Sheet
            if self.storage.positions:
                ws_positions = wb.create_sheet("Positions")
                self._create_data_sheet(
                    ws_positions, self.storage.positions, "Positions",
                    start_date, end_date,
                    header_fill, header_font, border
                )
            
            # 10. Account History Sheet
            if self.storage.account_snapshots:
                ws_account_history = wb.create_sheet("Account History")
                self._create_account_sheet(
                    ws_account_history, self.storage.account_snapshots,
                    start_date, end_date,
                    header_fill, header_font, title_font, border
                )
            
            # 11. Events Sheet
            if self.storage.events:
                ws_events = wb.create_sheet("Events")
                self._create_data_sheet(
                    ws_events, self.storage.events, "Events",
                    start_date, end_date,
                    header_fill, header_font, border
                )
            
            # 12. Risk Management Sheet
            if self.storage.risk_events:
                ws_risk = wb.create_sheet("Risk Management")
                self._create_data_sheet(
                    ws_risk, self.storage.risk_events, "Risk Events",
                    start_date, end_date,
                    header_fill, header_font, border
                )
            
            # 13. Daily Statistics Sheet
            if self.storage.daily_stats:
                ws_daily = wb.create_sheet("Daily Statistics")
                self._create_daily_stats_sheet(
                    ws_daily, self.storage.daily_stats,
                    header_fill, header_font, border
                )
            
            # Save file
            filename = f"Enhanced_Trading_Report_{period_key}_{start_date.strftime('%Y%m%d_%H%M')}_{end_date.strftime('%Y%m%d_%H%M')}.xlsx"
            file_path = self.storage.log_dir / filename
            wb.save(file_path)
            self.logger.info(f"Enhanced Excel report generated: {file_path}")
            return file_path
            
        except Exception as exc:
            self.logger.error(f"Failed to generate enhanced Excel report: {exc}", exc_info=True)
            return None
    
    def _analyze_market_trends(self, start_date: datetime, end_date: datetime) -> Dict:
        """Analyze market trends and conditions."""
        # Filter trades and signals by date
        trades_df = pd.DataFrame(self.storage.trades) if self.storage.trades else pd.DataFrame()
        signals_df = pd.DataFrame(self.storage.signals) if self.storage.signals else pd.DataFrame()
        
        if not trades_df.empty:
            trades_df["timestamp"] = pd.to_datetime(trades_df["timestamp"])
            trades_df = trades_df[(trades_df["timestamp"] >= start_date) & (trades_df["timestamp"] <= end_date)]
        
        if not signals_df.empty:
            signals_df["timestamp"] = pd.to_datetime(signals_df["timestamp"])
            signals_df = signals_df[(signals_df["timestamp"] >= start_date) & (signals_df["timestamp"] <= end_date)]
        
        analysis = {
            "total_signals": len(signals_df) if not signals_df.empty else 0,
            "buy_signals": len(signals_df[signals_df["signal"] == "BUY"]) if not signals_df.empty else 0,
            "sell_signals": len(signals_df[signals_df["signal"] == "SELL"]) if not signals_df.empty else 0,
            "signal_ratio": 0,
            "market_bias": "NEUTRAL",
            "volatility_level": "MODERATE",
            "trading_activity": "NORMAL",
        }
        
        if not signals_df.empty and len(signals_df) > 0:
            buy_count = analysis["buy_signals"]
            sell_count = analysis["sell_signals"]
            total = buy_count + sell_count
            
            if total > 0:
                analysis["signal_ratio"] = buy_count / total
                
                if analysis["signal_ratio"] > 0.6:
                    analysis["market_bias"] = "BULLISH"
                elif analysis["signal_ratio"] < 0.4:
                    analysis["market_bias"] = "BEARISH"
                else:
                    analysis["market_bias"] = "NEUTRAL"
        
        # Analyze trading activity
        if not trades_df.empty:
            trade_count = len(trades_df)
            period_days = (end_date - start_date).total_seconds() / 86400
            trades_per_day = trade_count / max(period_days, 0.1)
            
            if trades_per_day > 10:
                analysis["trading_activity"] = "HIGH"
            elif trades_per_day < 2:
                analysis["trading_activity"] = "LOW"
            else:
                analysis["trading_activity"] = "NORMAL"
        
        # Analyze volatility from account snapshots
        snapshots_df = pd.DataFrame(self.storage.account_snapshots) if self.storage.account_snapshots else pd.DataFrame()
        if not snapshots_df.empty:
            snapshots_df["timestamp"] = pd.to_datetime(snapshots_df["timestamp"])
            snapshots_df = snapshots_df[(snapshots_df["timestamp"] >= start_date) & (snapshots_df["timestamp"] <= end_date)]
            
            if "equity" in snapshots_df.columns and len(snapshots_df) > 1:
                equity_values = snapshots_df["equity"].values
                equity_std = np.std(equity_values)
                equity_mean = np.mean(equity_values)
                cv = (equity_std / equity_mean * 100) if equity_mean > 0 else 0
                
                if cv > 15:
                    analysis["volatility_level"] = "HIGH"
                elif cv < 5:
                    analysis["volatility_level"] = "LOW"
                else:
                    analysis["volatility_level"] = "MODERATE"
        
        return analysis
    
    def _analyze_profits(self, start_date: datetime, end_date: datetime) -> Dict:
        """Analyze profit patterns and optimization opportunities."""
        positions_df = pd.DataFrame(self.storage.positions) if self.storage.positions else pd.DataFrame()
        
        if not positions_df.empty:
            positions_df["timestamp"] = pd.to_datetime(positions_df["timestamp"])
            positions_df = positions_df[(positions_df["timestamp"] >= start_date) & (positions_df["timestamp"] <= end_date)]
        
        closed_trades = positions_df[positions_df["action"] == "CLOSE"] if not positions_df.empty else pd.DataFrame()
        
        analysis = {
            "total_profit": 0.0,
            "profit_trend": "STABLE",
            "profit_consistency": "MODERATE",
            "best_performing_period": "N/A",
            "worst_performing_period": "N/A",
            "profit_optimization_score": 0.0,
        }
        
        if not closed_trades.empty and "profit" in closed_trades.columns:
            profits = closed_trades["profit"].dropna()
            
            if len(profits) > 0:
                analysis["total_profit"] = float(profits.sum())
                
                # Analyze profit trend
                if len(profits) > 5:
                    recent_profits = profits.tail(5).mean()
                    earlier_profits = profits.head(len(profits) - 5).mean() if len(profits) > 5 else recent_profits
                    
                    if recent_profits > earlier_profits * 1.1:
                        analysis["profit_trend"] = "IMPROVING"
                    elif recent_profits < earlier_profits * 0.9:
                        analysis["profit_trend"] = "DECLINING"
                    else:
                        analysis["profit_trend"] = "STABLE"
                
                # Analyze consistency
                profit_std = profits.std()
                profit_mean = abs(profits.mean())
                if profit_mean > 0:
                    cv = (profit_std / profit_mean) * 100
                    if cv < 50:
                        analysis["profit_consistency"] = "HIGH"
                    elif cv > 100:
                        analysis["profit_consistency"] = "LOW"
                    else:
                        analysis["profit_consistency"] = "MODERATE"
                
                # Calculate optimization score (0-100)
                win_rate = analysis.get("win_rate", 0) if hasattr(self, 'analysis') else 50
                profit_factor = analysis.get("profit_factor", 0) if hasattr(self, 'analysis') else 1.0
                consistency_score = 100 if analysis["profit_consistency"] == "HIGH" else (50 if analysis["profit_consistency"] == "MODERATE" else 25)
                
                analysis["profit_optimization_score"] = min(100, (win_rate * 0.4 + min(profit_factor, 3) * 20 + consistency_score * 0.4))
        
        return analysis
    
    def _analyze_account_health(self, start_date: datetime, end_date: datetime) -> Dict:
        """Analyze account health and risk metrics."""
        snapshots_df = pd.DataFrame(self.storage.account_snapshots) if self.storage.account_snapshots else pd.DataFrame()
        
        if not snapshots_df.empty:
            snapshots_df["timestamp"] = pd.to_datetime(snapshots_df["timestamp"])
            snapshots_df = snapshots_df[(snapshots_df["timestamp"] >= start_date) & (snapshots_df["timestamp"] <= end_date)]
        
        analysis = {
            "account_health": "HEALTHY",
            "risk_level": "MODERATE",
            "drawdown_status": "ACCEPTABLE",
            "equity_trend": "STABLE",
            "balance_growth_rate": 0.0,
            "recommended_action": "CONTINUE",
        }
        
        if not snapshots_df.empty and len(snapshots_df) > 1:
            if "balance" in snapshots_df.columns and "equity" in snapshots_df.columns:
                first_balance = float(snapshots_df.iloc[0]["balance"])
                last_balance = float(snapshots_df.iloc[-1]["balance"])
                equity_values = snapshots_df["equity"].values
                
                # Calculate growth rate
                if first_balance > 0:
                    period_days = (end_date - start_date).total_seconds() / 86400
                    growth_rate = ((last_balance - first_balance) / first_balance) * 100
                    analysis["balance_growth_rate"] = growth_rate / max(period_days, 1) * 30  # Monthly rate
                
                # Analyze equity trend
                if len(equity_values) > 5:
                    recent_equity = np.mean(equity_values[-5:])
                    earlier_equity = np.mean(equity_values[:5])
                    
                    if recent_equity > earlier_equity * 1.05:
                        analysis["equity_trend"] = "RISING"
                    elif recent_equity < earlier_equity * 0.95:
                        analysis["equity_trend"] = "FALLING"
                    else:
                        analysis["equity_trend"] = "STABLE"
                
                # Analyze drawdown
                if "drawdown" in snapshots_df.columns:
                    max_dd = float(snapshots_df["drawdown"].max())
                    max_equity = float(max(equity_values))
                    
                    if max_equity > 0:
                        dd_pct = (max_dd / max_equity) * 100
                        
                        if dd_pct > 20:
                            analysis["drawdown_status"] = "CRITICAL"
                            analysis["account_health"] = "AT_RISK"
                            analysis["risk_level"] = "HIGH"
                            analysis["recommended_action"] = "REDUCE_RISK"
                        elif dd_pct > 10:
                            analysis["drawdown_status"] = "ELEVATED"
                            analysis["account_health"] = "CAUTION"
                            analysis["risk_level"] = "MODERATE"
                        else:
                            analysis["drawdown_status"] = "ACCEPTABLE"
                
                # Overall health assessment
                if analysis["balance_growth_rate"] > 5 and analysis["drawdown_status"] == "ACCEPTABLE":
                    analysis["account_health"] = "EXCELLENT"
                    analysis["recommended_action"] = "OPTIMIZE"
                elif analysis["balance_growth_rate"] < -2 or analysis["drawdown_status"] == "CRITICAL":
                    analysis["account_health"] = "CRITICAL"
                    analysis["risk_level"] = "HIGH"
                    analysis["recommended_action"] = "STOP_OR_REDUCE"
        
        return analysis
    
    def _generate_recommendations(
        self,
        analysis: Dict,
        market_analysis: Dict,
        profit_analysis: Dict,
        account_analysis: Dict
    ) -> Dict:
        """Generate actionable recommendations based on all analyses."""
        recommendations = {
            "market_recommendations": [],
            "profit_recommendations": [],
            "risk_recommendations": [],
            "strategy_recommendations": [],
            "overall_guidelines": [],
        }
        
        # Market-based recommendations
        if market_analysis["market_bias"] == "BULLISH":
            recommendations["market_recommendations"].append(
                "Market shows bullish bias - Consider increasing long position exposure"
            )
        elif market_analysis["market_bias"] == "BEARISH":
            recommendations["market_recommendations"].append(
                "Market shows bearish bias - Consider increasing short position exposure or reducing long positions"
            )
        
        if market_analysis["volatility_level"] == "HIGH":
            recommendations["market_recommendations"].append(
                "High volatility detected - Consider wider stop losses and position sizing adjustments"
            )
        elif market_analysis["volatility_level"] == "LOW":
            recommendations["market_recommendations"].append(
                "Low volatility environment - May be good for range trading strategies"
            )
        
        if market_analysis["trading_activity"] == "LOW":
            recommendations["market_recommendations"].append(
                "Low trading activity - Review market conditions and strategy filters"
            )
        elif market_analysis["trading_activity"] == "HIGH":
            recommendations["market_recommendations"].append(
                "High trading activity - Ensure risk management is properly configured"
            )
        
        # Profit-based recommendations
        win_rate = analysis.get("win_rate", 0)
        profit_factor = analysis.get("profit_factor", 0)
        
        if win_rate < 40:
            recommendations["profit_recommendations"].append(
                f"Win rate is {win_rate:.1f}% - Consider reviewing entry criteria and signal quality"
            )
        elif win_rate > 60:
            recommendations["profit_recommendations"].append(
                f"Excellent win rate of {win_rate:.1f}% - Consider optimizing position sizing for better returns"
            )
        
        if profit_factor < 1.0:
            recommendations["profit_recommendations"].append(
                "Profit factor below 1.0 - Strategy is losing money. Review and adjust strategy parameters"
            )
        elif profit_factor < 1.5:
            recommendations["profit_recommendations"].append(
                f"Profit factor of {profit_factor:.2f} is acceptable but could be improved - Focus on reducing average loss size"
            )
        
        if profit_analysis["profit_trend"] == "DECLINING":
            recommendations["profit_recommendations"].append(
                "Profit trend is declining - Review recent trades and market conditions"
            )
        elif profit_analysis["profit_trend"] == "IMPROVING":
            recommendations["profit_recommendations"].append(
                "Profit trend is improving - Current strategy appears effective"
            )
        
        if profit_analysis["profit_consistency"] == "LOW":
            recommendations["profit_recommendations"].append(
                "Profit consistency is low - Consider more conservative position sizing"
            )
        
        # Risk-based recommendations
        max_dd_pct = analysis.get("max_drawdown_pct", 0)
        
        if max_dd_pct > 20:
            recommendations["risk_recommendations"].append(
                f"Maximum drawdown of {max_dd_pct:.1f}% is critical - Immediately reduce position sizes and review risk management"
            )
        elif max_dd_pct > 10:
            recommendations["risk_recommendations"].append(
                f"Maximum drawdown of {max_dd_pct:.1f}% is elevated - Consider reducing risk per trade"
            )
        
        if account_analysis["account_health"] == "CRITICAL":
            recommendations["risk_recommendations"].append(
                "Account health is critical - Stop trading and review all positions and risk parameters"
            )
        elif account_analysis["account_health"] == "AT_RISK":
            recommendations["risk_recommendations"].append(
                "Account is at risk - Reduce position sizes by 50% and review strategy"
            )
        
        if account_analysis["equity_trend"] == "FALLING":
            recommendations["risk_recommendations"].append(
                "Equity trend is falling - Review open positions and consider reducing exposure"
            )
        
        # Strategy recommendations
        total_trades = analysis.get("total_trades", 0)
        
        if total_trades < 10:
            recommendations["strategy_recommendations"].append(
                "Low number of trades - Review strategy filters and market conditions"
            )
        elif total_trades > 100:
            recommendations["strategy_recommendations"].append(
                "High number of trades - Ensure quality over quantity, review entry criteria"
            )
        
        avg_profit = analysis.get("average_profit", 0)
        if avg_profit < 0:
            recommendations["strategy_recommendations"].append(
                "Average profit per trade is negative - Strategy needs immediate review"
            )
        
        # Overall guidelines
        recommendations["overall_guidelines"] = [
            "Always maintain proper risk management - Never risk more than 1-2% per trade",
            "Monitor drawdown closely - If drawdown exceeds 15%, reduce position sizes",
            "Review win rate regularly - Aim for at least 50% win rate with proper risk:reward",
            "Keep profit factor above 1.5 for sustainable trading",
            "Adjust strategy based on market conditions - Different strategies work in different market environments",
            "Maintain trading journal - Review all trades to identify patterns and improve",
            "Stay disciplined - Follow your trading plan and avoid emotional decisions",
            "Diversify strategies - Don't rely on a single trading approach",
            "Monitor account health metrics weekly - Early detection of issues prevents major losses",
            "Continuously optimize - Markets change, so should your strategy parameters"
        ]
        
        return recommendations
    
    def _create_enhanced_summary_sheet(
        self, ws, analysis, period_name, start_date, end_date,
        header_fill, header_font, title_font, border
    ):
        """Create enhanced executive summary sheet."""
        row = 1
        
        # Title
        ws.merge_cells(f'A{row}:B{row}')
        cell = ws.cell(row=row, column=1, value="ENHANCED TRADING BOT EXECUTIVE SUMMARY")
        cell.font = title_font
        cell.alignment = Alignment(horizontal='center')
        row += 2
        
        # Period Information
        ws.cell(row=row, column=1, value="Report Period:").font = Font(bold=True)
        ws.cell(row=row, column=2, value=period_name)
        row += 1
        
        ws.cell(row=row, column=1, value="Start Date:").font = Font(bold=True)
        ws.cell(row=row, column=2, value=start_date.strftime('%Y-%m-%d %H:%M:%S UTC'))
        row += 1
        
        ws.cell(row=row, column=1, value="End Date:").font = Font(bold=True)
        ws.cell(row=row, column=2, value=end_date.strftime('%Y-%m-%d %H:%M:%S UTC'))
        row += 1
        
        ws.cell(row=row, column=1, value="Generated:").font = Font(bold=True)
        ws.cell(row=row, column=2, value=analysis.get("report_generated", datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')))
        row += 2
        
        # Trading Performance
        ws.cell(row=row, column=1, value="TRADING PERFORMANCE").font = Font(bold=True, size=12)
        row += 1
        
        metrics = [
            ("Total Trades", analysis.get("total_trades", 0)),
            ("Winning Trades", analysis.get("winning_trades", 0)),
            ("Losing Trades", analysis.get("losing_trades", 0)),
            ("Win Rate", f"{analysis.get('win_rate', 0):.2f}%"),
            ("Total Profit", f"${analysis.get('total_profit', 0):,.2f}"),
            ("Average Profit per Trade", f"${analysis.get('average_profit', 0):,.2f}"),
            ("Average Win", f"${analysis.get('average_win', 0):,.2f}"),
            ("Average Loss", f"${analysis.get('average_loss', 0):,.2f}"),
            ("Largest Win", f"${analysis.get('largest_win', 0):,.2f}"),
            ("Largest Loss", f"${analysis.get('largest_loss', 0):,.2f}"),
            ("Profit Factor", f"{analysis.get('profit_factor', 0):.2f}"),
            ("Expectancy", f"${analysis.get('expectancy', 0):,.2f}"),
            ("Max Consecutive Wins", analysis.get("max_consecutive_wins", 0)),
            ("Max Consecutive Losses", analysis.get("max_consecutive_losses", 0)),
        ]
        
        for metric, value in metrics:
            ws.cell(row=row, column=1, value=metric).font = Font(bold=True)
            ws.cell(row=row, column=2, value=value)
            row += 1
        
        row += 1
        
        # Account Performance
        ws.cell(row=row, column=1, value="ACCOUNT PERFORMANCE").font = Font(bold=True, size=12)
        row += 1
        
        account_metrics = [
            ("Starting Balance", f"${analysis.get('starting_balance', 0):,.2f}"),
            ("Ending Balance", f"${analysis.get('ending_balance', 0):,.2f}"),
            ("Balance Change", f"${analysis.get('balance_change', 0):+,.2f}"),
            ("Balance Change %", f"{analysis.get('balance_change_pct', 0):+.2f}%"),
            ("Peak Equity", f"${analysis.get('peak_equity', 0):,.2f}"),
            ("Lowest Equity", f"${analysis.get('lowest_equity', 0):,.2f}"),
            ("Max Drawdown", f"${analysis.get('max_drawdown', 0):,.2f}"),
            ("Max Drawdown %", f"{analysis.get('max_drawdown_pct', 0):.2f}%"),
            ("Sharpe Ratio", f"{analysis.get('sharpe_ratio', 0):.2f}"),
            ("Equity Volatility", f"${analysis.get('equity_volatility', 0):,.2f}"),
        ]
        
        for metric, value in account_metrics:
            ws.cell(row=row, column=1, value=metric).font = Font(bold=True)
            ws.cell(row=row, column=2, value=value)
            row += 1
        
        # Format cells
        for row_cells in ws.iter_rows():
            for cell in row_cells:
                cell.border = border
        
        # Auto-adjust column widths
        ws.column_dimensions['A'].width = 25
        ws.column_dimensions['B'].width = 20
    
    def _create_market_analysis_sheet(
        self, ws, market_analysis, recommendations,
        header_fill, header_font, title_font, border
    ):
        """Create market analysis sheet."""
        row = 1
        
        ws.cell(row=row, column=1, value="MARKET TREND ANALYSIS").font = title_font
        row += 2
        
        # Market Metrics
        metrics = [
            ("Total Signals", market_analysis.get("total_signals", 0)),
            ("Buy Signals", market_analysis.get("buy_signals", 0)),
            ("Sell Signals", market_analysis.get("sell_signals", 0)),
            ("Signal Ratio (Buy/Sell)", f"{market_analysis.get('signal_ratio', 0):.2%}"),
            ("Market Bias", market_analysis.get("market_bias", "NEUTRAL")),
            ("Volatility Level", market_analysis.get("volatility_level", "MODERATE")),
            ("Trading Activity", market_analysis.get("trading_activity", "NORMAL")),
        ]
        
        for metric, value in metrics:
            ws.cell(row=row, column=1, value=metric).font = Font(bold=True)
            ws.cell(row=row, column=2, value=value)
            cell = ws.cell(row=row, column=1)
            cell.border = border
            cell = ws.cell(row=row, column=2)
            cell.border = border
            row += 1
        
        row += 1
        
        # Market Recommendations
        ws.cell(row=row, column=1, value="MARKET-BASED RECOMMENDATIONS").font = Font(bold=True, size=12)
        row += 1
        
        for rec in recommendations.get("market_recommendations", []):
            ws.cell(row=row, column=1, value=f"• {rec}")
            ws.merge_cells(f'A{row}:C{row}')
            cell = ws.cell(row=row, column=1)
            cell.border = border
            row += 1
        
        # Auto-adjust widths
        ws.column_dimensions['A'].width = 40
        ws.column_dimensions['B'].width = 20
        ws.column_dimensions['C'].width = 30
    
    def _create_profit_analysis_sheet(
        self, ws, profit_analysis, recommendations,
        header_fill, header_font, title_font, border
    ):
        """Create profit analysis sheet."""
        row = 1
        
        ws.cell(row=row, column=1, value="PROFIT ANALYSIS & OPTIMIZATION").font = title_font
        row += 2
        
        # Profit Metrics
        metrics = [
            ("Total Profit", f"${profit_analysis.get('total_profit', 0):,.2f}"),
            ("Profit Trend", profit_analysis.get("profit_trend", "STABLE")),
            ("Profit Consistency", profit_analysis.get("profit_consistency", "MODERATE")),
            ("Profit Optimization Score", f"{profit_analysis.get('profit_optimization_score', 0):.1f}/100"),
        ]
        
        for metric, value in metrics:
            ws.cell(row=row, column=1, value=metric).font = Font(bold=True)
            ws.cell(row=row, column=2, value=value)
            cell = ws.cell(row=row, column=1)
            cell.border = border
            cell = ws.cell(row=row, column=2)
            cell.border = border
            row += 1
        
        row += 1
        
        # Profit Recommendations
        ws.cell(row=row, column=1, value="PROFIT OPTIMIZATION RECOMMENDATIONS").font = Font(bold=True, size=12)
        row += 1
        
        for rec in recommendations.get("profit_recommendations", []):
            ws.cell(row=row, column=1, value=f"• {rec}")
            ws.merge_cells(f'A{row}:C{row}')
            cell = ws.cell(row=row, column=1)
            cell.border = border
            row += 1
        
        # Auto-adjust widths
        ws.column_dimensions['A'].width = 50
        ws.column_dimensions['B'].width = 20
        ws.column_dimensions['C'].width = 30
    
    def _create_account_analysis_sheet(
        self, ws, account_analysis, recommendations,
        header_fill, header_font, title_font, border
    ):
        """Create account analysis sheet."""
        row = 1
        
        ws.cell(row=row, column=1, value="ACCOUNT HEALTH ANALYSIS").font = title_font
        row += 2
        
        # Account Metrics
        metrics = [
            ("Account Health", account_analysis.get("account_health", "HEALTHY")),
            ("Risk Level", account_analysis.get("risk_level", "MODERATE")),
            ("Drawdown Status", account_analysis.get("drawdown_status", "ACCEPTABLE")),
            ("Equity Trend", account_analysis.get("equity_trend", "STABLE")),
            ("Balance Growth Rate (Monthly)", f"{account_analysis.get('balance_growth_rate', 0):.2f}%"),
            ("Recommended Action", account_analysis.get("recommended_action", "CONTINUE")),
        ]
        
        for metric, value in metrics:
            ws.cell(row=row, column=1, value=metric).font = Font(bold=True)
            ws.cell(row=row, column=2, value=value)
            cell = ws.cell(row=row, column=1)
            cell.border = border
            cell = ws.cell(row=row, column=2)
            cell.border = border
            row += 1
        
        row += 1
        
        # Risk Recommendations
        ws.cell(row=row, column=1, value="RISK MANAGEMENT RECOMMENDATIONS").font = Font(bold=True, size=12)
        row += 1
        
        for rec in recommendations.get("risk_recommendations", []):
            ws.cell(row=row, column=1, value=f"• {rec}")
            ws.merge_cells(f'A{row}:C{row}')
            cell = ws.cell(row=row, column=1)
            cell.border = border
            row += 1
        
        # Auto-adjust widths
        ws.column_dimensions['A'].width = 50
        ws.column_dimensions['B'].width = 20
        ws.column_dimensions['C'].width = 30
    
    def _create_recommendations_sheet(
        self, ws, recommendations, analysis,
        header_fill, header_font, title_font, border
    ):
        """Create recommendations and guidelines sheet."""
        row = 1
        
        ws.cell(row=row, column=1, value="TRADING RECOMMENDATIONS & GUIDELINES").font = title_font
        row += 2
        
        # Strategy Recommendations
        ws.cell(row=row, column=1, value="STRATEGY RECOMMENDATIONS").font = Font(bold=True, size=12)
        row += 1
        
        for rec in recommendations.get("strategy_recommendations", []):
            ws.cell(row=row, column=1, value=f"• {rec}")
            ws.merge_cells(f'A{row}:C{row}')
            cell = ws.cell(row=row, column=1)
            cell.border = border
            row += 1
        
        row += 1
        
        # Overall Guidelines
        ws.cell(row=row, column=1, value="OVERALL TRADING GUIDELINES").font = Font(bold=True, size=12)
        row += 1
        
        for guideline in recommendations.get("overall_guidelines", []):
            ws.cell(row=row, column=1, value=f"• {guideline}")
            ws.merge_cells(f'A{row}:C{row}')
            cell = ws.cell(row=row, column=1)
            cell.border = border
            row += 1
        
        # Auto-adjust widths
        ws.column_dimensions['A'].width = 80
        ws.column_dimensions['B'].width = 20
        ws.column_dimensions['C'].width = 30
    
    def _create_performance_sheet(
        self, ws, analysis,
        header_fill, header_font, title_font, border
    ):
        """Create performance analysis sheet."""
        row = 1
        
        ws.cell(row=row, column=1, value="PERFORMANCE METRICS ANALYSIS").font = title_font
        row += 2
        
        # Key Performance Indicators
        kpis = [
            ("Metric", "Value", "Target", "Status"),
            ("Win Rate", f"{analysis.get('win_rate', 0):.2f}%", ">50%", "✓" if analysis.get('win_rate', 0) > 50 else "✗"),
            ("Profit Factor", f"{analysis.get('profit_factor', 0):.2f}", ">1.5", "✓" if analysis.get('profit_factor', 0) > 1.5 else "✗"),
            ("Sharpe Ratio", f"{analysis.get('sharpe_ratio', 0):.2f}", ">1.0", "✓" if analysis.get('sharpe_ratio', 0) > 1.0 else "✗"),
            ("Max Drawdown %", f"{analysis.get('max_drawdown_pct', 0):.2f}%", "<10%", "✓" if analysis.get('max_drawdown_pct', 0) < 10 else "✗"),
        ]
        
        for kpi_row in kpis:
            for col_idx, value in enumerate(kpi_row, 1):
                cell = ws.cell(row=row, column=col_idx, value=value)
                if row == 2:  # Header row
                    cell.fill = header_fill
                    cell.font = header_font
                cell.border = border
            row += 1
        
        # Auto-adjust widths
        for col in range(1, 5):
            ws.column_dimensions[get_column_letter(col)].width = 20
    
    def _create_data_sheet(
        self, ws, data, sheet_name, start_date, end_date,
        header_fill, header_font, border
    ):
        """Create a data sheet from a list of dictionaries."""
        if not data:
            return
        
        df = pd.DataFrame(data)
        if df.empty:
            return
        
        # Filter by date
        if "timestamp" in df.columns:
            df["timestamp"] = pd.to_datetime(df["timestamp"])
            df = df[(df["timestamp"] >= start_date) & (df["timestamp"] <= end_date)]
        
        if df.empty:
            return
        
        # Write headers
        headers = list(df.columns)
        for col_idx, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col_idx, value=str(header))
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal='center', vertical='center')
            cell.border = border
        
        # Write data
        for idx, (_, row_data) in enumerate(df.iterrows(), start=2):
            for col_idx, header in enumerate(headers, 1):
                value = row_data.get(header, "")
                cell = ws.cell(row=idx, column=col_idx, value=value)
                cell.border = border
        
        # Auto-adjust column widths
        for col in ws.columns:
            max_length = 0
            col_letter = get_column_letter(col[0].column)
            for cell in col:
                try:
                    if cell.value and len(str(cell.value)) > max_length:
                        max_length = len(str(cell.value))
                except:
                    pass
            adjusted_width = min(max_length + 2, 50)
            ws.column_dimensions[col_letter].width = adjusted_width
    
    def _create_account_sheet(
        self, ws, snapshots, start_date, end_date,
        header_fill, header_font, title_font, border
    ):
        """Create account history sheet."""
        self._create_data_sheet(ws, snapshots, "Account History", start_date, end_date, header_fill, header_font, border)
    
    def _create_daily_stats_sheet(
        self, ws, daily_stats,
        header_fill, header_font, border
    ):
        """Create daily statistics sheet."""
        # Headers
        headers = ["Date", "Trades", "Wins", "Losses", "Win Rate %", "Profit", "Volume"]
        for col_idx, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col_idx, value=header)
            cell.fill = header_fill
            cell.font = header_font
            cell.border = border
        
        # Data
        row = 2
        for date, stats in sorted(daily_stats.items()):
            win_rate = (stats["wins"] / stats["trades"] * 100) if stats["trades"] > 0 else 0
            ws.cell(row=row, column=1, value=str(date))
            ws.cell(row=row, column=2, value=stats["trades"])
            ws.cell(row=row, column=3, value=stats["wins"])
            ws.cell(row=row, column=4, value=stats["losses"])
            ws.cell(row=row, column=5, value=f"{win_rate:.2f}%")
            ws.cell(row=row, column=6, value=f"${stats['profit']:.2f}")
            ws.cell(row=row, column=7, value=f"{stats['volume']:.2f}")
            row += 1
        
        # Auto-adjust widths
        for col in range(1, 8):
            ws.column_dimensions[get_column_letter(col)].width = 15


def main():
    """Main function to run the report generator interactively."""
    import sys
    
    # Load environment variables from .env file if available
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass  # dotenv not available, will use system environment variables
    
    # Setup logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    # Initialize storage
    storage = TradingStorage()
    
    # Initialize report generator
    generator = ReportGenerator(storage)
    
    print("\n" + "="*70)
    print(" " * 15 + "TRADING BOT ENHANCED REPORT GENERATOR")
    print("="*70)
    print("\nThis tool generates comprehensive Excel reports with:")
    print("  • Market trend analysis")
    print("  • Profit optimization insights")
    print("  • Account health assessment")
    print("  • Actionable recommendations")
    print("  • Complete trading activity logs")
    
    # Show Telegram status
    if generator.telegram_enabled:
        print("\n📤 Telegram notifications: ENABLED")
        print("   Reports will be automatically sent to Telegram upon generation")
    else:
        print("\n📤 Telegram notifications: DISABLED")
        print("   Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID environment variables to enable")
    
    print("\n" + "="*70)
    
    while True:
        generator.display_menu()
        selection = generator.get_user_selection()
        
        if selection is None:
            print("\nThank you for using the Report Generator. Goodbye!")
            break
        
        generator.generate_report(selection)
        
        # Ask if user wants to generate another report
        print("\n" + "-"*70)
        try:
            continue_choice = input("Generate another report? (y/n): ").strip().lower()
            if continue_choice not in ['y', 'yes']:
                print("\nThank you for using the Report Generator. Goodbye!")
                break
        except KeyboardInterrupt:
            print("\n\nExiting...")
            break


if __name__ == "__main__":
    main()

