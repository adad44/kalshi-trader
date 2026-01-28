#!/usr/bin/env python3
"""
Kalshi Trading Bot - Main Entry Point
=====================================

Algorithmic trading system for Kalshi prediction markets.

Usage:
    python main.py scan           # Run a market scan
    python main.py cycle          # Run full trading cycle once
    python main.py monitor        # Monitor open positions
    python main.py journal        # View trade journal
    python main.py stats          # View performance statistics
    python main.py backtest       # Run backtest (stub)
    python main.py status         # Show system status

⚠️  WARNING: This system can trade with real money.
    Always verify paper_trading: true in config before running.
"""

import argparse
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent))

from src.config import Config
from src.scanner import MarketScanner
from src.signals import SignalGenerator, SignalStrength
from src.research import ResearchEngine
from src.decision import DecisionEngine, PortfolioState, TradeAction
from src.executor import TradeExecutor, RiskViolation
from src.monitor import PositionMonitor
from src.close import PositionCloser, CloseReason


def setup_logging(verbose: bool = False) -> None:
    """Configure logging."""
    level = logging.DEBUG if verbose else logging.INFO
    
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-8s | %(name)-20s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    
    # Reduce noise from some modules
    logging.getLogger("urllib3").setLevel(logging.WARNING)


def load_config(config_path: str) -> Config:
    """Load and validate configuration."""
    config = Config.load(config_path)
    
    if not config.execution.paper_trading:
        print("\n" + "=" * 60)
        print("🚨 WARNING: LIVE TRADING MODE ENABLED 🚨")
        print("=" * 60)
        print("Real money is at risk. Are you sure? (type 'yes' to continue)")
        response = input("> ").strip().lower()
        if response != "yes":
            print("Aborting.")
            sys.exit(1)
    else:
        print("📝 Paper trading mode active (no real orders)")
    
    return config


def create_portfolio_state(config: Config) -> PortfolioState:
    """Create portfolio state (stub - would load from account)."""
    # In real implementation, would fetch from Kalshi account
    return PortfolioState(
        total_capital=10000.0,  # $10,000 paper capital
        available_capital=10000.0,
        open_positions=0,
        daily_pnl=0.0,
        daily_trades=0,
    )


def cmd_scan(config: Config, args: argparse.Namespace) -> int:
    """Run a market scan."""
    print("\n📡 Running market scan...\n")
    
    scanner = MarketScanner(config)
    result = scanner.scan()
    
    print(f"Scanned: {result.markets_scanned} markets")
    print(f"Matched filters: {len(result.markets_matched)} markets")
    print(f"Opportunities: {len(result.opportunities)} markets")
    
    if result.opportunities:
        print("\n🎯 Top Opportunities:")
        print("-" * 60)
        for market in result.opportunities[:5]:
            print(f"  {market.ticker}")
            print(f"    Title: {market.title}")
            print(f"    YES: {market.yes_price}¢ | Volume: {market.volume:,}")
            print()
    
    if result.errors:
        print("\n⚠️ Errors:")
        for error in result.errors:
            print(f"  - {error}")
    
    return 0 if result.success else 1


def cmd_cycle(config: Config, args: argparse.Namespace) -> int:
    """Run a full trading cycle."""
    print("\n🔄 Running full trading cycle...\n")
    
    # Initialize components
    scanner = MarketScanner(config)
    signals = SignalGenerator(config)
    research = ResearchEngine(config)
    decision = DecisionEngine(config)
    executor = TradeExecutor(config)
    
    portfolio = create_portfolio_state(config)
    
    # SCAN
    print("1️⃣  SCAN: Fetching markets...")
    scan_result = scanner.scan()
    print(f"   Found {len(scan_result.opportunities)} opportunities")
    
    if not scan_result.opportunities:
        print("\n   No opportunities found. Cycle complete.")
        return 0
    
    # SIGNAL
    print("\n2️⃣  SIGNAL: Analyzing patterns...")
    market_signals = signals.analyze(scan_result.opportunities)
    print(f"   Generated {len(market_signals)} signals")
    
    actionable = [s for s in market_signals if s.is_actionable]
    if not actionable:
        print("\n   No actionable signals. Cycle complete.")
        return 0
    
    # Process top signal
    top_signal = actionable[0]
    print(f"\n   Top signal: {top_signal.market.ticker}")
    print(f"   Type: {top_signal.signal_type.value} | Direction: {top_signal.direction.value}")
    print(f"   Strength: {top_signal.strength.value} | Score: {top_signal.score:.2f}")
    
    # RESEARCH
    print("\n3️⃣  RESEARCH: Gathering context...")
    context = research.research(top_signal)
    print(f"   Risk level: {context.risk_level.value}")
    print(f"   Key factors: {', '.join(context.key_factors[:2])}")
    
    # DECIDE
    print("\n4️⃣  DECIDE: Making decision...")
    trade_decision = decision.decide(top_signal, context, portfolio)
    print(f"   Action: {trade_decision.action.value}")
    
    if not trade_decision.is_trade:
        print(f"   Reason: {trade_decision.reason}")
        print("\n   No trade. Cycle complete.")
        return 0
    
    print(f"   Size: {trade_decision.position_size} contracts @ {trade_decision.entry_price}¢")
    print(f"   Value: ${trade_decision.position_value:.2f}")
    print(f"   Stop Loss: {trade_decision.stop_loss:.0f}¢")
    print(f"   Take Profit: {trade_decision.take_profit:.0f}¢")
    print(f"   Confidence: {trade_decision.confidence:.0%}")
    
    # EXECUTE
    print("\n5️⃣  EXECUTE: Placing order...")
    try:
        order = executor.execute(trade_decision, portfolio)
        print(f"   Order ID: {order.order_id}")
        print(f"   Status: {order.status.value}")
        
        if order.is_successful:
            print(f"   ✅ Filled {order.filled_quantity} @ {order.filled_price}¢")
        else:
            print(f"   ❌ Order failed: {order.error_message}")
            
    except RiskViolation as e:
        print(f"   ⛔ Risk violation: {e}")
        return 1
    
    print("\n🏁 Cycle complete!")
    return 0


def cmd_monitor(config: Config, args: argparse.Namespace) -> int:
    """Monitor open positions."""
    print("\n👁️  Monitoring positions...\n")
    
    scanner = MarketScanner(config)
    executor = TradeExecutor(config)
    monitor = PositionMonitor(config, executor, scanner)
    
    # Do a scan first to get current prices
    scanner.scan()
    
    # Run monitor check
    result = monitor.check()
    
    # Show position summary
    summary = monitor.get_position_summary()
    
    print(f"Open positions: {summary['open_positions']}")
    print(f"Total value: ${summary['total_value']:.2f}")
    print(f"Unrealized P&L: ${summary['unrealized_pnl']:+.2f}")
    
    if summary['positions']:
        print("\n📊 Positions:")
        print("-" * 70)
        for p in summary['positions']:
            print(f"  {p['id']}: {p['ticker']}")
            print(f"    {p['type'].upper()} x{p['qty']} | Entry: {p['entry']}¢ | Current: {p['current']}¢")
            print(f"    P&L: ${p['pnl']:+.2f}")
            print()
    
    if result.alerts_generated:
        print("\n🔔 Alerts:")
        for alert in result.alerts_generated:
            print(f"  [{alert.level.value}] {alert.message}")
    
    if result.actions_taken:
        print("\n⚡ Actions taken:")
        for action in result.actions_taken:
            print(f"  - {action}")
    
    return 0


def cmd_journal(config: Config, args: argparse.Namespace) -> int:
    """View trade journal."""
    print("\n📓 Trade Journal\n")
    
    executor = TradeExecutor(config)
    closer = PositionCloser(config, executor)
    
    trades = closer.get_trade_history(limit=args.limit)
    
    if not trades:
        print("No trades recorded yet.")
        return 0
    
    print(f"Showing last {len(trades)} trades:")
    print("-" * 80)
    
    for trade in trades:
        emoji = "✅" if trade.is_winner else "❌"
        print(f"\n{emoji} {trade.trade_id} | {trade.ticker}")
        print(f"   {trade.direction.upper()} {trade.contract_type.upper()} x{trade.quantity}")
        print(f"   Entry: {trade.entry_price}¢ → Exit: {trade.exit_price}¢")
        print(f"   P&L: ${trade.net_pnl:+.2f} ({trade.return_pct:+.1f}%)")
        print(f"   Duration: {trade.hold_duration_hours:.1f}h | Reason: {trade.close_reason.value}")
        if trade.lessons:
            print(f"   📝 Lessons: {trade.lessons}")
    
    return 0


def cmd_stats(config: Config, args: argparse.Namespace) -> int:
    """View performance statistics."""
    print("\n📈 Performance Statistics\n")
    
    executor = TradeExecutor(config)
    closer = PositionCloser(config, executor)
    
    stats = closer.get_performance_stats(days=args.days)
    
    print(f"Period: {stats.period_start.date()} to {stats.period_end.date()}")
    print("-" * 40)
    print(f"Total Trades:     {stats.total_trades}")
    print(f"Win Rate:         {stats.win_rate:.1%} ({stats.winning_trades}W / {stats.losing_trades}L)")
    print(f"Total P&L:        ${stats.total_pnl:+.2f}")
    print(f"Average Win:      ${stats.avg_win:.2f}")
    print(f"Average Loss:     ${stats.avg_loss:.2f}")
    print(f"Profit Factor:    {stats.profit_factor:.2f}")
    print(f"Largest Win:      ${stats.largest_win:.2f}")
    print(f"Largest Loss:     ${stats.largest_loss:.2f}")
    print(f"Avg Hold Time:    {stats.avg_hold_hours:.1f} hours")
    
    return 0


def cmd_backtest(config: Config, args: argparse.Namespace) -> int:
    """Run backtest (stub)."""
    print("\n🧪 Backtest (STUB)\n")
    print(f"Backtesting last {args.days} days...")
    print("\n⚠️ Backtest is not yet implemented.")
    print("This would simulate trading using historical data.")
    print("\nImplementation TODO:")
    print("  1. Fetch historical market data")
    print("  2. Replay signals through decision engine")
    print("  3. Simulate order execution")
    print("  4. Calculate hypothetical performance")
    
    return 0


def cmd_status(config: Config, args: argparse.Namespace) -> int:
    """Show system status."""
    print("\n📊 System Status\n")
    
    import os
    
    # Config status
    print("Configuration:")
    print(f"  Mode: {'📝 PAPER' if config.execution.paper_trading else '💰 LIVE'}")
    print(f"  Max capital/trade: {config.risk.max_capital_per_trade:.0%}")
    print(f"  Max positions: {config.risk.max_open_positions}")
    print(f"  Daily loss limit: {config.risk.daily_loss_limit:.0%}")
    print(f"  Signal threshold: {config.strategy.signal_threshold}")
    
    # API status
    print("\nAPI Configuration:")
    print(f"  Kalshi API: {'✅ Configured' if config.api.kalshi_api_key else '❌ Not configured'}")
    print(f"  Perplexity API: {'✅ Configured' if config.api.perplexity_api_key else '❌ Not configured'}")
    
    # Kill switch
    print("\nSafety:")
    kill_switch = os.path.exists("/tmp/kalshi-stop")
    print(f"  Kill switch: {'🛑 ACTIVE' if kill_switch else '✅ Inactive'}")
    
    # Database
    db_path = Path(config.database.path)
    print(f"\nDatabase:")
    print(f"  Path: {db_path}")
    print(f"  Exists: {'✅ Yes' if db_path.exists() else '❌ No'}")
    
    return 0


def main() -> int:
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Kalshi Trading Bot",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py scan              # Scan for opportunities
  python main.py cycle             # Run one trading cycle
  python main.py monitor           # Check positions
  python main.py journal --limit 10  # View last 10 trades
  python main.py stats --days 7    # Last 7 days performance
        """,
    )
    
    parser.add_argument(
        "-c", "--config",
        default="config/default.yaml",
        help="Path to config file",
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Enable verbose logging",
    )
    
    subparsers = parser.add_subparsers(dest="command", help="Command to run")
    
    # scan
    scan_parser = subparsers.add_parser("scan", help="Run market scan")
    
    # cycle
    cycle_parser = subparsers.add_parser("cycle", help="Run full trading cycle")
    
    # monitor
    monitor_parser = subparsers.add_parser("monitor", help="Monitor positions")
    
    # journal
    journal_parser = subparsers.add_parser("journal", help="View trade journal")
    journal_parser.add_argument("--limit", type=int, default=20, help="Max trades to show")
    
    # stats
    stats_parser = subparsers.add_parser("stats", help="View performance stats")
    stats_parser.add_argument("--days", type=int, default=30, help="Days to analyze")
    
    # backtest
    backtest_parser = subparsers.add_parser("backtest", help="Run backtest (stub)")
    backtest_parser.add_argument("--days", type=int, default=30, help="Days to backtest")
    
    # status
    status_parser = subparsers.add_parser("status", help="Show system status")
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return 0
    
    setup_logging(args.verbose)
    
    try:
        config = load_config(args.config)
    except Exception as e:
        print(f"Error loading config: {e}")
        return 1
    
    commands = {
        "scan": cmd_scan,
        "cycle": cmd_cycle,
        "monitor": cmd_monitor,
        "journal": cmd_journal,
        "stats": cmd_stats,
        "backtest": cmd_backtest,
        "status": cmd_status,
    }
    
    return commands[args.command](config, args)


if __name__ == "__main__":
    sys.exit(main())
