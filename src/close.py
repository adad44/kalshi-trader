"""
Position Closer
===============

CLOSE phase of the trading pipeline.
Handles position exit logic, trade journaling, and performance analytics.
"""

import json
import logging
import sqlite3
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from enum import Enum

from .config import Config
from .executor import Position, TradeExecutor, Order
from .decision import TradeDecision

logger = logging.getLogger(__name__)


class CloseReason(Enum):
    """Reason for closing a position."""
    STOP_LOSS = "stop_loss"
    TAKE_PROFIT = "take_profit"
    TIME_BASED = "time_based"
    SIGNAL_REVERSAL = "signal_reversal"
    MANUAL = "manual"
    MARKET_CLOSE = "market_close"
    RISK_OVERRIDE = "risk_override"


@dataclass
class TradeRecord:
    """
    Complete record of a trade for journaling.
    
    Attributes:
        trade_id: Unique trade identifier
        ticker: Market ticker
        contract_type: YES or NO
        direction: Long or short
        entry_time: When position was opened
        exit_time: When position was closed
        entry_price: Price at entry
        exit_price: Price at exit
        quantity: Number of contracts
        gross_pnl: P&L before fees
        fees: Trading fees
        net_pnl: P&L after fees
        close_reason: Why position was closed
        signal_type: Type of signal that initiated trade
        signal_score: Original signal score
        research_confidence: Research confidence at entry
        lessons: Lessons learned (optional notes)
        metadata: Additional trade metadata
    """
    trade_id: str
    ticker: str
    contract_type: str
    direction: str
    entry_time: datetime
    exit_time: datetime
    entry_price: float
    exit_price: float
    quantity: int
    gross_pnl: float
    fees: float
    net_pnl: float
    close_reason: CloseReason
    signal_type: Optional[str] = None
    signal_score: Optional[float] = None
    research_confidence: Optional[float] = None
    lessons: Optional[str] = None
    metadata: dict = field(default_factory=dict)
    
    @property
    def return_pct(self) -> float:
        """Calculate return percentage."""
        cost = self.quantity * self.entry_price / 100
        return (self.net_pnl / cost * 100) if cost > 0 else 0
    
    @property
    def hold_duration_hours(self) -> float:
        """Calculate position hold duration in hours."""
        return (self.exit_time - self.entry_time).total_seconds() / 3600
    
    @property
    def is_winner(self) -> bool:
        """Check if trade was profitable."""
        return self.net_pnl > 0
    
    def to_dict(self) -> dict:
        """Convert to dictionary for storage."""
        return {
            "trade_id": self.trade_id,
            "ticker": self.ticker,
            "contract_type": self.contract_type,
            "direction": self.direction,
            "entry_time": self.entry_time.isoformat(),
            "exit_time": self.exit_time.isoformat(),
            "entry_price": self.entry_price,
            "exit_price": self.exit_price,
            "quantity": self.quantity,
            "gross_pnl": self.gross_pnl,
            "fees": self.fees,
            "net_pnl": self.net_pnl,
            "return_pct": self.return_pct,
            "hold_duration_hours": self.hold_duration_hours,
            "close_reason": self.close_reason.value,
            "signal_type": self.signal_type,
            "signal_score": self.signal_score,
            "research_confidence": self.research_confidence,
            "lessons": self.lessons,
            "metadata": self.metadata,
        }


@dataclass
class PerformanceStats:
    """
    Aggregated performance statistics.
    
    Attributes:
        period_start: Start of period
        period_end: End of period
        total_trades: Number of trades
        winning_trades: Number of profitable trades
        losing_trades: Number of unprofitable trades
        win_rate: Percentage of winning trades
        total_pnl: Total P&L
        avg_win: Average winning trade
        avg_loss: Average losing trade
        profit_factor: Gross profit / gross loss
        largest_win: Biggest winning trade
        largest_loss: Biggest losing trade
        avg_hold_hours: Average hold duration
        sharpe_ratio: Risk-adjusted returns (approximate)
    """
    period_start: datetime
    period_end: datetime
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    total_pnl: float
    avg_win: float
    avg_loss: float
    profit_factor: float
    largest_win: float
    largest_loss: float
    avg_hold_hours: float
    sharpe_ratio: Optional[float] = None
    
    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "period_start": self.period_start.isoformat(),
            "period_end": self.period_end.isoformat(),
            "total_trades": self.total_trades,
            "winning_trades": self.winning_trades,
            "losing_trades": self.losing_trades,
            "win_rate": f"{self.win_rate:.1%}",
            "total_pnl": f"${self.total_pnl:+.2f}",
            "avg_win": f"${self.avg_win:.2f}",
            "avg_loss": f"${self.avg_loss:.2f}",
            "profit_factor": f"{self.profit_factor:.2f}",
            "largest_win": f"${self.largest_win:.2f}",
            "largest_loss": f"${self.largest_loss:.2f}",
            "avg_hold_hours": f"{self.avg_hold_hours:.1f}h",
        }


class TradeJournal:
    """
    Persistent storage for trade records.
    
    Uses SQLite for trade history and JSON for detailed logs.
    """
    
    def __init__(self, db_path: str):
        """
        Initialize the journal.
        
        Args:
            db_path: Path to SQLite database
        """
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        
        self._init_db()
        
        logger.info(f"TradeJournal initialized at {db_path}")
    
    def _init_db(self) -> None:
        """Initialize database schema."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS trades (
                    trade_id TEXT PRIMARY KEY,
                    ticker TEXT NOT NULL,
                    contract_type TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    entry_time TEXT NOT NULL,
                    exit_time TEXT NOT NULL,
                    entry_price REAL NOT NULL,
                    exit_price REAL NOT NULL,
                    quantity INTEGER NOT NULL,
                    gross_pnl REAL NOT NULL,
                    fees REAL NOT NULL,
                    net_pnl REAL NOT NULL,
                    close_reason TEXT NOT NULL,
                    signal_type TEXT,
                    signal_score REAL,
                    research_confidence REAL,
                    lessons TEXT,
                    metadata TEXT
                )
            """)
            
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_trades_exit_time 
                ON trades(exit_time)
            """)
            
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_trades_ticker 
                ON trades(ticker)
            """)
    
    def record_trade(self, trade: TradeRecord) -> None:
        """
        Record a completed trade.
        
        Args:
            trade: Trade record to store
        """
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                INSERT INTO trades (
                    trade_id, ticker, contract_type, direction,
                    entry_time, exit_time, entry_price, exit_price,
                    quantity, gross_pnl, fees, net_pnl, close_reason,
                    signal_type, signal_score, research_confidence,
                    lessons, metadata
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                trade.trade_id,
                trade.ticker,
                trade.contract_type,
                trade.direction,
                trade.entry_time.isoformat(),
                trade.exit_time.isoformat(),
                trade.entry_price,
                trade.exit_price,
                trade.quantity,
                trade.gross_pnl,
                trade.fees,
                trade.net_pnl,
                trade.close_reason.value,
                trade.signal_type,
                trade.signal_score,
                trade.research_confidence,
                trade.lessons,
                json.dumps(trade.metadata),
            ))
        
        logger.info(f"Recorded trade {trade.trade_id}: {trade.ticker} P&L ${trade.net_pnl:+.2f}")
    
    def get_trades(
        self,
        limit: int = 100,
        ticker: Optional[str] = None,
        since: Optional[datetime] = None,
    ) -> list[TradeRecord]:
        """
        Retrieve trade records.
        
        Args:
            limit: Maximum records to return
            ticker: Filter by ticker (optional)
            since: Filter by exit time (optional)
            
        Returns:
            List of trade records
        """
        query = "SELECT * FROM trades WHERE 1=1"
        params = []
        
        if ticker:
            query += " AND ticker = ?"
            params.append(ticker)
        
        if since:
            query += " AND exit_time >= ?"
            params.append(since.isoformat())
        
        query += " ORDER BY exit_time DESC LIMIT ?"
        params.append(limit)
        
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(query, params).fetchall()
        
        return [self._row_to_trade(row) for row in rows]
    
    def _row_to_trade(self, row: sqlite3.Row) -> TradeRecord:
        """Convert database row to TradeRecord."""
        return TradeRecord(
            trade_id=row["trade_id"],
            ticker=row["ticker"],
            contract_type=row["contract_type"],
            direction=row["direction"],
            entry_time=datetime.fromisoformat(row["entry_time"]),
            exit_time=datetime.fromisoformat(row["exit_time"]),
            entry_price=row["entry_price"],
            exit_price=row["exit_price"],
            quantity=row["quantity"],
            gross_pnl=row["gross_pnl"],
            fees=row["fees"],
            net_pnl=row["net_pnl"],
            close_reason=CloseReason(row["close_reason"]),
            signal_type=row["signal_type"],
            signal_score=row["signal_score"],
            research_confidence=row["research_confidence"],
            lessons=row["lessons"],
            metadata=json.loads(row["metadata"]) if row["metadata"] else {},
        )
    
    def get_stats(
        self,
        since: Optional[datetime] = None,
        until: Optional[datetime] = None,
    ) -> PerformanceStats:
        """
        Calculate performance statistics.
        
        Args:
            since: Start of period (optional)
            until: End of period (optional)
            
        Returns:
            PerformanceStats object
        """
        trades = self.get_trades(limit=10000, since=since)
        
        if until:
            trades = [t for t in trades if t.exit_time <= until]
        
        if not trades:
            now = datetime.now(timezone.utc)
            return PerformanceStats(
                period_start=since or now,
                period_end=until or now,
                total_trades=0,
                winning_trades=0,
                losing_trades=0,
                win_rate=0,
                total_pnl=0,
                avg_win=0,
                avg_loss=0,
                profit_factor=0,
                largest_win=0,
                largest_loss=0,
                avg_hold_hours=0,
            )
        
        winners = [t for t in trades if t.is_winner]
        losers = [t for t in trades if not t.is_winner]
        
        total_pnl = sum(t.net_pnl for t in trades)
        gross_profit = sum(t.net_pnl for t in winners)
        gross_loss = abs(sum(t.net_pnl for t in losers))
        
        return PerformanceStats(
            period_start=min(t.entry_time for t in trades),
            period_end=max(t.exit_time for t in trades),
            total_trades=len(trades),
            winning_trades=len(winners),
            losing_trades=len(losers),
            win_rate=len(winners) / len(trades) if trades else 0,
            total_pnl=total_pnl,
            avg_win=gross_profit / len(winners) if winners else 0,
            avg_loss=gross_loss / len(losers) if losers else 0,
            profit_factor=gross_profit / gross_loss if gross_loss > 0 else float('inf'),
            largest_win=max(t.net_pnl for t in winners) if winners else 0,
            largest_loss=min(t.net_pnl for t in losers) if losers else 0,
            avg_hold_hours=sum(t.hold_duration_hours for t in trades) / len(trades),
        )


class PositionCloser:
    """
    Handles position exit logic and journaling.
    
    The closer determines when and how to exit positions,
    creates trade records, and logs lessons learned.
    
    Example:
        closer = PositionCloser(config, executor)
        record = closer.close(position, CloseReason.TAKE_PROFIT)
        print(f"Closed with P&L: ${record.net_pnl:.2f}")
    """
    
    # Estimated fee per contract (Kalshi has various fee structures)
    FEE_PER_CONTRACT = 0.01  # $0.01 per contract (placeholder)
    
    def __init__(self, config: Config, executor: TradeExecutor):
        """
        Initialize the closer.
        
        Args:
            config: Configuration object
            executor: Trade executor
        """
        self.config = config
        self.executor = executor
        self.journal = TradeJournal(config.database.path)
        
        logger.info("PositionCloser initialized")
    
    def close(
        self,
        position: Position,
        reason: CloseReason,
        exit_price: Optional[float] = None,
        lessons: Optional[str] = None,
    ) -> Optional[TradeRecord]:
        """
        Close a position and record the trade.
        
        Args:
            position: Position to close
            reason: Reason for closing
            exit_price: Override exit price (uses current if not provided)
            lessons: Lessons learned (optional)
            
        Returns:
            TradeRecord or None if close failed
        """
        logger.info(f"Closing position {position.position_id}: {reason.value}")
        
        # Use provided exit price or current price
        actual_exit_price = exit_price or position.current_price
        
        # Calculate P&L
        gross_pnl = self._calculate_pnl(position, actual_exit_price)
        fees = self._calculate_fees(position)
        net_pnl = gross_pnl - fees
        
        # Execute the close
        order = self.executor.close_position(position.position_id, reason=reason.value)
        
        if order is None or not order.is_successful:
            logger.error(f"Failed to close position {position.position_id}")
            return None
        
        # Create trade record
        record = self._create_trade_record(
            position=position,
            exit_price=actual_exit_price,
            gross_pnl=gross_pnl,
            fees=fees,
            net_pnl=net_pnl,
            reason=reason,
            lessons=lessons,
        )
        
        # Record in journal
        self.journal.record_trade(record)
        
        # Log JSON for detailed analysis
        self._log_trade_json(record)
        
        logger.info(
            f"Position closed: {position.ticker} "
            f"P&L ${net_pnl:+.2f} ({record.return_pct:+.1f}%) "
            f"Duration: {record.hold_duration_hours:.1f}h"
        )
        
        return record
    
    def _calculate_pnl(self, position: Position, exit_price: float) -> float:
        """
        Calculate gross P&L for a position.
        
        Args:
            position: Position to calculate for
            exit_price: Exit price in cents
            
        Returns:
            Gross P&L in dollars
        """
        if position.contract_type == "yes":
            # Long YES: profit when price goes up
            pnl = (exit_price - position.entry_price) * position.quantity / 100
        else:
            # Long NO: profit when YES price goes down
            # NO value = 100 - YES price
            # But we track position in NO terms, so if we bought NO cheap and it's now worth more:
            pnl = (exit_price - position.entry_price) * position.quantity / 100
        
        return pnl
    
    def _calculate_fees(self, position: Position) -> float:
        """
        Calculate trading fees.
        
        Args:
            position: Position to calculate for
            
        Returns:
            Total fees in dollars
        """
        # Entry + exit, per contract
        return self.FEE_PER_CONTRACT * position.quantity * 2
    
    def _create_trade_record(
        self,
        position: Position,
        exit_price: float,
        gross_pnl: float,
        fees: float,
        net_pnl: float,
        reason: CloseReason,
        lessons: Optional[str],
    ) -> TradeRecord:
        """
        Create a trade record from a closed position.
        
        Args:
            position: Closed position
            exit_price: Final exit price
            gross_pnl: Gross P&L
            fees: Trading fees
            net_pnl: Net P&L
            reason: Close reason
            lessons: Lessons learned
            
        Returns:
            TradeRecord object
        """
        # Extract info from original decision if available
        signal_type = None
        signal_score = None
        research_confidence = None
        
        if position.decision:
            if position.decision.signal:
                signal_type = position.decision.signal.signal_type.value
                signal_score = position.decision.signal.score
            if position.decision.research:
                research_confidence = position.decision.research.confidence
        
        return TradeRecord(
            trade_id=position.position_id.replace("POS-", "TRD-"),
            ticker=position.ticker,
            contract_type=position.contract_type,
            direction="long" if position.contract_type in ["yes", "no"] else "unknown",
            entry_time=position.opened_at,
            exit_time=datetime.now(timezone.utc),
            entry_price=position.entry_price,
            exit_price=exit_price,
            quantity=position.quantity,
            gross_pnl=gross_pnl,
            fees=fees,
            net_pnl=net_pnl,
            close_reason=reason,
            signal_type=signal_type,
            signal_score=signal_score,
            research_confidence=research_confidence,
            lessons=lessons,
            metadata={
                "stop_loss": position.stop_loss,
                "take_profit": position.take_profit,
            },
        )
    
    def _log_trade_json(self, record: TradeRecord) -> None:
        """
        Write detailed trade log as JSON.
        
        Args:
            record: Trade record to log
        """
        log_dir = Path(self.config.database.path).parent / "json_logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        
        log_file = log_dir / f"{record.trade_id}.json"
        
        with open(log_file, "w") as f:
            json.dump(record.to_dict(), f, indent=2)
        
        logger.debug(f"Trade JSON logged to {log_file}")
    
    def should_close(
        self,
        position: Position,
        current_price: float,
    ) -> tuple[bool, Optional[CloseReason]]:
        """
        Determine if a position should be closed.
        
        Args:
            position: Position to evaluate
            current_price: Current market price
            
        Returns:
            Tuple of (should_close, reason)
        """
        # Check stop loss
        if position.stop_loss:
            if position.contract_type == "yes" and current_price <= position.stop_loss:
                return True, CloseReason.STOP_LOSS
            if position.contract_type == "no" and current_price >= position.stop_loss:
                return True, CloseReason.STOP_LOSS
        
        # Check take profit
        if position.take_profit:
            if position.contract_type == "yes" and current_price >= position.take_profit:
                return True, CloseReason.TAKE_PROFIT
            if position.contract_type == "no" and current_price <= position.take_profit:
                return True, CloseReason.TAKE_PROFIT
        
        # Time-based exit (e.g., close if held too long)
        hold_hours = (datetime.now(timezone.utc) - position.opened_at).total_seconds() / 3600
        if hold_hours > 168:  # 1 week
            return True, CloseReason.TIME_BASED
        
        return False, None
    
    def get_trade_history(self, limit: int = 50) -> list[TradeRecord]:
        """
        Get recent trade history.
        
        Args:
            limit: Maximum trades to return
            
        Returns:
            List of trade records
        """
        return self.journal.get_trades(limit=limit)
    
    def get_performance_stats(
        self,
        days: int = 30,
    ) -> PerformanceStats:
        """
        Get performance statistics.
        
        Args:
            days: Number of days to analyze
            
        Returns:
            PerformanceStats object
        """
        from datetime import timedelta
        since = datetime.now(timezone.utc) - timedelta(days=days)
        return self.journal.get_stats(since=since)
    
    def add_lessons(self, trade_id: str, lessons: str) -> bool:
        """
        Add lessons learned to a trade record.
        
        Args:
            trade_id: Trade to update
            lessons: Lessons text
            
        Returns:
            True if updated successfully
        """
        with sqlite3.connect(self.journal.db_path) as conn:
            result = conn.execute(
                "UPDATE trades SET lessons = ? WHERE trade_id = ?",
                (lessons, trade_id),
            )
            return result.rowcount > 0
