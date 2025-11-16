import pytest
from src.python_mt5_bot import MT5TradingBot
from src.config import StrategyConfig

@pytest.fixture
def trading_bot():
    config = StrategyConfig()
    bot = MT5TradingBot(config)
    return bot

def test_initialization(trading_bot):
    assert trading_bot.config is not None
    assert trading_bot.logger is not None

def test_fetch_historical_data(trading_bot):
    data = trading_bot.fetch_historical_data()
    assert not data.empty
    assert 'time' in data.columns
    assert 'close' in data.columns

def test_generate_signal(trading_bot):
    # Assuming the bot has a method to build feature frame
    df = trading_bot.build_feature_frame()
    signal = trading_bot.generate_signal(df)
    assert signal in ["buy", "sell", "flat"]

def test_logging(trading_bot):
    trading_bot._log_trade("OPEN", "buy", 1.1234, 0.1, 1.1200, 1.1300, None)
    assert len(trading_bot._trade_log) == 1
    assert trading_bot._trade_log[0]["trade_type"] == "OPEN"

def test_account_snapshot_logging(trading_bot):
    trading_bot._log_account_snapshot()
    assert len(trading_bot._account_snapshot_log) == 1
    assert "timestamp" in trading_bot._account_snapshot_log[0]