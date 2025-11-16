"""
Trading Bot Storage and Analysis Module

This module handles all data storage, Excel report generation, and analysis
for the MT5 trading bot. It provides comprehensive logging and reporting.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

try:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.chart import LineChart, Reference, BarChart
    OPENPYXL_AVAILABLE = True
except ImportError:
    OPENPYXL_AVAILABLE = False


class TradingStorage:
    """Handles all trading data storage and Excel report generation."""
    
    def __init__(self, log_dir: str = "trading_logs"):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(exist_ok=True)
        self.logger = logging.getLogger("TradingStorage")
        
        # Data storage
        self.trades: list[dict] = []
        self.signals: list[dict] = []
        self.positions: list[dict] = []
        self.account_snapshots: list[dict] = []
        self.events: list[dict] = []
        self.risk_events: list[dict] = []
        
        # Performance tracking
        self.daily_stats: dict = defaultdict(lambda: {
            "trades": 0,
            "wins": 0,
            "losses": 0,
            "profit": 0.0,
            "volume": 0.0,
        })
    
    def log_trade(self, trade_data: dict) -> None:
        """Log a trade execution."""
        trade_data["logged_at"] = datetime.now(timezone.utc)
        self.trades.append(trade_data)
        
        # Update daily stats
        if trade_data.get("trade_type") == "CLOSE":
            date_key = trade_data["timestamp"].date() if isinstance(trade_data["timestamp"], datetime) else datetime.fromtimestamp(trade_data["timestamp"]).date()
            self.daily_stats[date_key]["trades"] += 1
            profit = trade_data.get("profit", 0)
            if profit > 0:
                self.daily_stats[date_key]["wins"] += 1
            else:
                self.daily_stats[date_key]["losses"] += 1
            self.daily_stats[date_key]["profit"] += profit
    
    def log_signal(self, signal_data: dict) -> None:
        """Log a trading signal."""
        signal_data["logged_at"] = datetime.now(timezone.utc)
        self.signals.append(signal_data)
    
    def log_position(self, position_data: dict) -> None:
        """Log position changes."""
        position_data["logged_at"] = datetime.now(timezone.utc)
        self.positions.append(position_data)
    
    def log_account_snapshot(self, snapshot_data: dict) -> None:
        """Log account snapshot."""
        snapshot_data["logged_at"] = datetime.now(timezone.utc)
        self.account_snapshots.append(snapshot_data)
    
    def log_event(self, event_data: dict) -> None:
        """Log an event."""
        event_data["logged_at"] = datetime.now(timezone.utc)
        self.events.append(event_data)
    
    def log_risk_event(self, risk_data: dict) -> None:
        """Log risk management events."""
        risk_data["logged_at"] = datetime.now(timezone.utc)
        self.risk_events.append(risk_data)
    
    def calculate_comprehensive_analysis(self, start_date: datetime, end_date: datetime) -> dict:
        """Calculate comprehensive trading analysis."""
        # Filter data by date range
        trades_df = pd.DataFrame(self.trades) if self.trades else pd.DataFrame()
        signals_df = pd.DataFrame(self.signals) if self.signals else pd.DataFrame()
        positions_df = pd.DataFrame(self.positions) if self.positions else pd.DataFrame()
        snapshots_df = pd.DataFrame(self.account_snapshots) if self.account_snapshots else pd.DataFrame()
        
        if not trades_df.empty:
            trades_df["timestamp"] = pd.to_datetime(trades_df["timestamp"])
            trades_df = trades_df[(trades_df["timestamp"] >= start_date) & (trades_df["timestamp"] <= end_date)]
        
        if not signals_df.empty:
            signals_df["timestamp"] = pd.to_datetime(signals_df["timestamp"])
            signals_df = signals_df[(signals_df["timestamp"] >= start_date) & (signals_df["timestamp"] <= end_date)]
        
        if not positions_df.empty:
            positions_df["timestamp"] = pd.to_datetime(positions_df["timestamp"])
            positions_df = positions_df[(positions_df["timestamp"] >= start_date) & (positions_df["timestamp"] <= end_date)]
        
        if not snapshots_df.empty:
            snapshots_df["timestamp"] = pd.to_datetime(snapshots_df["timestamp"])
            snapshots_df = snapshots_df[(snapshots_df["timestamp"] >= start_date) & (snapshots_df["timestamp"] <= end_date)]
        
        analysis = {
            "period": f"{start_date.strftime('%Y-%m-%d %H:%M')} to {end_date.strftime('%Y-%m-%d %H:%M')}",
            "report_generated": datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC'),
        }
        
        # Trade Statistics
        closed_trades = positions_df[positions_df["action"] == "CLOSE"] if not positions_df.empty else pd.DataFrame()
        if not closed_trades.empty and "profit" in closed_trades.columns:
            profits = closed_trades["profit"].dropna()
            winning_trades = profits[profits > 0]
            losing_trades = profits[profits < 0]
            
            analysis.update({
                "total_trades": len(closed_trades),
                "winning_trades": len(winning_trades),
                "losing_trades": len(losing_trades),
                "breakeven_trades": len(profits[profits == 0]),
                "win_rate": (len(winning_trades) / len(profits) * 100) if len(profits) > 0 else 0,
                "total_profit": float(profits.sum()),
                "average_profit": float(profits.mean()) if len(profits) > 0 else 0,
                "average_win": float(winning_trades.mean()) if len(winning_trades) > 0 else 0,
                "average_loss": float(losing_trades.mean()) if len(losing_trades) > 0 else 0,
                "largest_win": float(winning_trades.max()) if len(winning_trades) > 0 else 0,
                "largest_loss": float(losing_trades.min()) if len(losing_trades) > 0 else 0,
                "profit_factor": abs(winning_trades.sum() / losing_trades.sum()) if len(losing_trades) > 0 and losing_trades.sum() != 0 else 0,
                "expectancy": float((winning_trades.mean() * len(winning_trades) + losing_trades.mean() * len(losing_trades)) / len(profits)) if len(profits) > 0 else 0,
            })
            
            # Consecutive wins/losses
            if len(profits) > 1:
                consecutive_wins = 0
                consecutive_losses = 0
                max_consecutive_wins = 0
                max_consecutive_losses = 0
                
                for profit in profits:
                    if profit > 0:
                        consecutive_wins += 1
                        consecutive_losses = 0
                        max_consecutive_wins = max(max_consecutive_wins, consecutive_wins)
                    elif profit < 0:
                        consecutive_losses += 1
                        consecutive_wins = 0
                        max_consecutive_losses = max(max_consecutive_losses, consecutive_losses)
                    else:
                        consecutive_wins = 0
                        consecutive_losses = 0
                
                analysis.update({
                    "max_consecutive_wins": max_consecutive_wins,
                    "max_consecutive_losses": max_consecutive_losses,
                })
        else:
            analysis.update({
                "total_trades": 0,
                "winning_trades": 0,
                "losing_trades": 0,
                "breakeven_trades": 0,
                "win_rate": 0,
                "total_profit": 0,
                "average_profit": 0,
                "average_win": 0,
                "average_loss": 0,
                "largest_win": 0,
                "largest_loss": 0,
                "profit_factor": 0,
                "expectancy": 0,
                "max_consecutive_wins": 0,
                "max_consecutive_losses": 0,
            })
        
        # Signal Statistics
        if not signals_df.empty:
            analysis.update({
                "total_signals": len(signals_df),
                "executed_signals": len(signals_df[signals_df.get("executed", False) == True]),
                "buy_signals": len(signals_df[signals_df["signal"] == "BUY"]),
                "sell_signals": len(signals_df[signals_df["signal"] == "SELL"]),
                "signal_execution_rate": (len(signals_df[signals_df.get("executed", False) == True]) / len(signals_df) * 100) if len(signals_df) > 0 else 0,
            })
        else:
            analysis.update({
                "total_signals": 0,
                "executed_signals": 0,
                "buy_signals": 0,
                "sell_signals": 0,
                "signal_execution_rate": 0,
            })
        
        # Account Metrics
        if not snapshots_df.empty:
            first_snapshot = snapshots_df.iloc[0]
            last_snapshot = snapshots_df.iloc[-1]
            
            equity_values = snapshots_df["equity"].values if "equity" in snapshots_df.columns else []
            balance_values = snapshots_df["balance"].values if "balance" in snapshots_df.columns else []
            
            analysis.update({
                "starting_balance": float(first_snapshot.get("balance", 0)),
                "ending_balance": float(last_snapshot.get("balance", 0)),
                "balance_change": float(last_snapshot.get("balance", 0) - first_snapshot.get("balance", 0)),
                "balance_change_pct": float((last_snapshot.get("balance", 0) - first_snapshot.get("balance", 0)) / first_snapshot.get("balance", 0) * 100) if first_snapshot.get("balance", 0) > 0 else 0,
                "peak_equity": float(max(equity_values)) if len(equity_values) > 0 else 0,
                "lowest_equity": float(min(equity_values)) if len(equity_values) > 0 else 0,
                "max_drawdown": float(max(snapshots_df["drawdown"].values)) if "drawdown" in snapshots_df.columns else 0,
                "max_drawdown_pct": float((max(snapshots_df["drawdown"].values) / max(equity_values) * 100)) if "drawdown" in snapshots_df.columns and len(equity_values) > 0 and max(equity_values) > 0 else 0,
                "average_equity": float(np.mean(equity_values)) if len(equity_values) > 0 else 0,
                "equity_volatility": float(np.std(equity_values)) if len(equity_values) > 0 else 0,
            })
            
            # Calculate Sharpe Ratio (simplified)
            if len(equity_values) > 1:
                returns = np.diff(equity_values) / equity_values[:-1]
                if len(returns) > 0 and np.std(returns) > 0:
                    sharpe_ratio = (np.mean(returns) / np.std(returns)) * np.sqrt(252)  # Annualized
                    analysis["sharpe_ratio"] = float(sharpe_ratio)
                else:
                    analysis["sharpe_ratio"] = 0
            else:
                analysis["sharpe_ratio"] = 0
        else:
            analysis.update({
                "starting_balance": 0,
                "ending_balance": 0,
                "balance_change": 0,
                "balance_change_pct": 0,
                "peak_equity": 0,
                "lowest_equity": 0,
                "max_drawdown": 0,
                "max_drawdown_pct": 0,
                "average_equity": 0,
                "equity_volatility": 0,
                "sharpe_ratio": 0,
            })
        
        # Position Statistics
        if not positions_df.empty:
            open_positions = positions_df[positions_df["action"] == "OPEN"]
            modify_positions = positions_df[positions_df["action"] == "MODIFY_SL"]
            partial_closes = positions_df[positions_df["action"] == "PARTIAL_CLOSE"]
            
            analysis.update({
                "positions_opened": len(open_positions),
                "stop_loss_modifications": len(modify_positions),
                "partial_closes": len(partial_closes),
                "average_position_duration": 0,  # Would need to calculate from open/close times
            })
        else:
            analysis.update({
                "positions_opened": 0,
                "stop_loss_modifications": 0,
                "partial_closes": 0,
                "average_position_duration": 0,
            })
        
        return analysis
    
    def generate_excel_report(self, period_type: str, start_date: datetime, end_date: datetime) -> Optional[Path]:
        """Generate comprehensive Excel report with analysis."""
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
            border = Border(
                left=Side(style='thin'),
                right=Side(style='thin'),
                top=Side(style='thin'),
                bottom=Side(style='thin')
            )
            
            # Calculate comprehensive analysis
            analysis = self.calculate_comprehensive_analysis(start_date, end_date)
            
            # 1. Executive Summary Sheet
            ws_summary = wb.create_sheet("Executive Summary", 0)
            self._create_summary_sheet(ws_summary, analysis, header_fill, header_font, title_font, border)
            
            # 2. Performance Analysis Sheet
            ws_performance = wb.create_sheet("Performance Analysis")
            self._create_performance_sheet(ws_performance, analysis, header_fill, header_font, title_font, border)
            
            # 3. Trades Sheet
            if self.trades:
                ws_trades = wb.create_sheet("Trades")
                self._create_data_sheet(ws_trades, self.trades, "Trades", start_date, end_date, 
                                      header_fill, header_font, border)
            
            # 4. Signals Sheet
            if self.signals:
                ws_signals = wb.create_sheet("Signals")
                self._create_data_sheet(ws_signals, self.signals, "Signals", start_date, end_date,
                                      header_fill, header_font, border)
            
            # 5. Positions Sheet
            if self.positions:
                ws_positions = wb.create_sheet("Positions")
                self._create_data_sheet(ws_positions, self.positions, "Positions", start_date, end_date,
                                      header_fill, header_font, border)
            
            # 6. Account History Sheet
            if self.account_snapshots:
                ws_account = wb.create_sheet("Account History")
                self._create_account_sheet(ws_account, self.account_snapshots, start_date, end_date,
                                        header_fill, header_font, title_font, border)
            
            # 7. Events Sheet
            if self.events:
                ws_events = wb.create_sheet("Events")
                self._create_data_sheet(ws_events, self.events, "Events", start_date, end_date,
                                      header_fill, header_font, border)
            
            # 8. Risk Management Sheet
            if self.risk_events:
                ws_risk = wb.create_sheet("Risk Management")
                self._create_data_sheet(ws_risk, self.risk_events, "Risk Events", start_date, end_date,
                                      header_fill, header_font, border)
            
            # 9. Daily Statistics Sheet
            if self.daily_stats:
                ws_daily = wb.create_sheet("Daily Statistics")
                self._create_daily_stats_sheet(ws_daily, self.daily_stats, header_fill, header_font, border)
            
            # Save file
            period_names = {
                "24h": "24_Hour",
                "7d": "7_Day",
                "monthly": "Monthly",
                "quarterly": "Quarterly",
                "semi_annual": "Semi_Annual",
                "annual": "Annual",
                "all": "Complete",
            }
            filename = f"Trading_Report_{period_names.get(period_type, period_type)}_{start_date.strftime('%Y%m%d')}_{end_date.strftime('%Y%m%d')}.xlsx"
            file_path = self.log_dir / filename
            wb.save(file_path)
            self.logger.info(f"Excel report generated: {file_path}")
            return file_path
            
        except Exception as exc:
            self.logger.error(f"Failed to generate Excel report: {exc}", exc_info=True)
            return None
    
    def _create_summary_sheet(self, ws, analysis, header_fill, header_font, title_font, border):
        """Create executive summary sheet."""
        row = 1
        
        # Title
        ws.merge_cells(f'A{row}:B{row}')
        cell = ws.cell(row=row, column=1, value="TRADING BOT EXECUTIVE SUMMARY")
        cell.font = title_font
        cell.alignment = Alignment(horizontal='center')
        row += 2
        
        # Period
        ws.cell(row=row, column=1, value="Report Period:").font = Font(bold=True)
        ws.cell(row=row, column=2, value=analysis["period"])
        row += 1
        
        ws.cell(row=row, column=1, value="Generated:").font = Font(bold=True)
        ws.cell(row=row, column=2, value=analysis["report_generated"])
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
                if cell.value and isinstance(cell.value, str) and cell.value.isupper() and " " not in cell.value:
                    cell.fill = header_fill
                    cell.font = header_font
        
        # Auto-adjust column widths
        ws.column_dimensions['A'].width = 25
        ws.column_dimensions['B'].width = 20
    
    def _create_performance_sheet(self, ws, analysis, header_fill, header_font, title_font, border):
        """Create performance analysis sheet with charts."""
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
    
    def _create_data_sheet(self, ws, data, sheet_name, start_date, end_date, header_fill, header_font, border):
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
    
    def _create_account_sheet(self, ws, snapshots, start_date, end_date, header_fill, header_font, title_font, border):
        """Create account history sheet with potential charts."""
        self._create_data_sheet(ws, snapshots, "Account History", start_date, end_date, header_fill, header_font, border)
    
    def _create_daily_stats_sheet(self, ws, daily_stats, header_fill, header_font, border):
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

