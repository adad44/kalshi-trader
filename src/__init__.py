"""
Kalshi Trading Bot - Algorithmic Trading Framework
===================================================

A complete trading system following the SCAN→SIGNAL→RESEARCH→DECIDE→EXECUTE→MONITOR→CLOSE
architecture for trading on Kalshi prediction markets.

⚠️  WARNING: This system can lose real money. Always start with paper_trading: true.

Modules:
    scanner: Market monitoring and opportunity detection
    signals: Pattern recognition and alert generation
    research: Context analysis with Perplexity integration
    decision: Strategy engine for long/short/wait decisions
    executor: Order placement with risk controls
    monitor: Position tracking and alerts
    close: Exit logic and trade journaling
    config: Configuration management
"""

__version__ = "0.1.0"
__author__ = "Kalshi Trader"

from .config import Config
from .scanner import MarketScanner
from .signals import SignalGenerator, SignalStrength
from .research import ResearchEngine
from .decision import DecisionEngine, TradeAction
from .executor import TradeExecutor
from .monitor import PositionMonitor
from .close import PositionCloser

__all__ = [
    "Config",
    "MarketScanner",
    "SignalGenerator",
    "SignalStrength",
    "ResearchEngine",
    "DecisionEngine",
    "TradeAction",
    "TradeExecutor",
    "PositionMonitor",
    "PositionCloser",
]
