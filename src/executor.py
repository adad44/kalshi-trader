"""
Trade Executor
==============

EXECUTE phase of the trading pipeline.
Handles order placement with comprehensive risk controls.
All hard limits are enforced at this level.
"""

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Optional
import uuid

from .config import Config
from .decision import TradeDecision, TradeAction, PortfolioState

logger = logging.getLogger(__name__)


class OrderStatus(Enum):
    """Order execution status."""
    PENDING = "pending"
    SUBMITTED = "submitted"
    FILLED = "filled"
    PARTIAL = "partial"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    FAILED = "failed"


class OrderSide(Enum):
    """Order side."""
    BUY = "buy"
    SELL = "sell"


@dataclass
class Order:
    """
    Represents a trading order.
    
    Attributes:
        order_id: Unique order identifier
        ticker: Market ticker
        side: Buy or sell
        contract_type: YES or NO
        quantity: Number of contracts
        limit_price: Limit price in cents
        status: Current order status
        filled_quantity: Contracts filled so far
        filled_price: Average fill price
        created_at: When order was created
        updated_at: Last status update
        kalshi_order_id: Exchange order ID (if submitted)
        error_message: Error details if failed
    """
    order_id: str
    ticker: str
    side: OrderSide
    contract_type: str  # "yes" or "no"
    quantity: int
    limit_price: float
    status: OrderStatus = OrderStatus.PENDING
    filled_quantity: int = 0
    filled_price: Optional[float] = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    kalshi_order_id: Optional[str] = None
    error_message: Optional[str] = None
    
    @property
    def is_complete(self) -> bool:
        """Check if order is in a terminal state."""
        return self.status in [
            OrderStatus.FILLED,
            OrderStatus.CANCELLED,
            OrderStatus.REJECTED,
            OrderStatus.FAILED,
        ]
    
    @property
    def is_successful(self) -> bool:
        """Check if order was successfully filled."""
        return self.status == OrderStatus.FILLED
    
    @property
    def value(self) -> float:
        """Calculate order value in dollars."""
        price = self.filled_price or self.limit_price
        return self.quantity * (price / 100)
    
    def to_dict(self) -> dict:
        """Convert to dictionary for logging."""
        return {
            "order_id": self.order_id,
            "ticker": self.ticker,
            "side": self.side.value,
            "contract_type": self.contract_type,
            "quantity": self.quantity,
            "limit_price": self.limit_price,
            "status": self.status.value,
            "filled_quantity": self.filled_quantity,
            "filled_price": self.filled_price,
            "created_at": self.created_at.isoformat(),
        }


@dataclass
class Position:
    """
    Represents an open position.
    
    Attributes:
        position_id: Unique position identifier
        ticker: Market ticker
        contract_type: YES or NO
        quantity: Number of contracts held
        entry_price: Average entry price
        current_price: Current market price
        stop_loss: Stop loss price
        take_profit: Take profit price
        unrealized_pnl: Current unrealized P&L
        opened_at: When position was opened
    """
    position_id: str
    ticker: str
    contract_type: str
    quantity: int
    entry_price: float
    current_price: float
    stop_loss: Optional[float]
    take_profit: Optional[float]
    unrealized_pnl: float = 0
    opened_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    decision: Optional[TradeDecision] = None
    
    @property
    def value(self) -> float:
        """Calculate current position value."""
        return self.quantity * (self.current_price / 100)
    
    @property
    def cost_basis(self) -> float:
        """Calculate original cost basis."""
        return self.quantity * (self.entry_price / 100)
    
    def update_price(self, new_price: float) -> None:
        """Update current price and recalculate P&L."""
        self.current_price = new_price
        # For YES: profit if price goes up, for NO: profit if price goes down
        if self.contract_type == "yes":
            self.unrealized_pnl = (new_price - self.entry_price) * self.quantity / 100
        else:
            self.unrealized_pnl = (self.entry_price - new_price) * self.quantity / 100


class RiskViolation(Exception):
    """Raised when a trade would violate risk limits."""
    pass


class TradeExecutor:
    """
    Executes trades with comprehensive risk controls.
    
    All risk limits are enforced here as a final safety layer.
    The executor will REJECT any trade that violates hard limits.
    
    ⚠️  WARNING: This is a STUB implementation for paper trading.
    Real API calls must be implemented before live trading.
    
    Example:
        executor = TradeExecutor(config)
        order = executor.execute(decision, portfolio)
        if order.is_successful:
            print(f"Filled at {order.filled_price}¢")
    """
    
    # HARD LIMITS - Cannot be overridden
    ABSOLUTE_MAX_POSITION_SIZE = 0.25      # 25% of capital max
    ABSOLUTE_MAX_POSITIONS = 10
    ABSOLUTE_MAX_DAILY_LOSS = 0.50         # 50% daily loss = stop trading
    
    def __init__(self, config: Config):
        """
        Initialize the executor.
        
        Args:
            config: Configuration object
        """
        self.config = config
        self.paper_trading = config.execution.paper_trading
        self._orders: dict[str, Order] = {}
        self._positions: dict[str, Position] = {}
        self._daily_stats = {
            "trades": 0,
            "pnl": 0.0,
            "date": datetime.now(timezone.utc).date(),
        }
        
        if self.paper_trading:
            logger.warning("⚠️  PAPER TRADING MODE - No real orders will be placed")
        else:
            logger.warning("🚨 LIVE TRADING MODE - Real money at risk!")
        
        logger.info("TradeExecutor initialized")
    
    def execute(
        self,
        decision: TradeDecision,
        portfolio: PortfolioState,
    ) -> Order:
        """
        Execute a trading decision.
        
        Performs all risk checks before placing an order.
        
        Args:
            decision: Trade decision to execute
            portfolio: Current portfolio state
            
        Returns:
            Order object with execution result
            
        Raises:
            RiskViolation: If trade would violate risk limits
        """
        if not decision.is_trade:
            raise ValueError("Cannot execute non-trade decision")
        
        logger.info(f"Executing trade: {decision.action.value} on {decision.market.ticker}")
        
        # Reset daily stats if new day
        self._reset_daily_stats_if_needed()
        
        # Run all risk checks
        self._pre_trade_checks(decision, portfolio)
        
        # Build order
        order = self._build_order(decision)
        
        # Confirm if required
        if self.config.execution.confirm_before_trade:
            if not self._confirm_trade(order, decision):
                order.status = OrderStatus.CANCELLED
                order.error_message = "User cancelled"
                self._orders[order.order_id] = order
                return order
        
        # Place order
        if self.paper_trading:
            order = self._simulate_order(order)
        else:
            order = self._place_real_order(order)
        
        # Track order
        self._orders[order.order_id] = order
        
        # Create position if filled
        if order.is_successful:
            self._create_position(order, decision)
            self._daily_stats["trades"] += 1
        
        return order
    
    def _pre_trade_checks(
        self,
        decision: TradeDecision,
        portfolio: PortfolioState,
    ) -> None:
        """
        Run all pre-trade risk checks.
        
        Args:
            decision: Trade decision
            portfolio: Portfolio state
            
        Raises:
            RiskViolation: If any check fails
        """
        logger.debug("Running pre-trade checks...")
        
        # Check 1: Kill switch
        import os
        if os.path.exists("/tmp/kalshi-stop"):
            raise RiskViolation("Kill switch active - trading halted")
        
        # Check 2: Position size limit (hard limit)
        position_pct = decision.position_value / portfolio.total_capital
        if position_pct > self.ABSOLUTE_MAX_POSITION_SIZE:
            raise RiskViolation(
                f"Position size {position_pct:.1%} exceeds absolute max "
                f"{self.ABSOLUTE_MAX_POSITION_SIZE:.1%}"
            )
        
        # Check 3: Max positions (hard limit)
        open_count = len([p for p in self._positions.values()])
        if open_count >= self.ABSOLUTE_MAX_POSITIONS:
            raise RiskViolation(
                f"Already at max positions ({open_count}/{self.ABSOLUTE_MAX_POSITIONS})"
            )
        
        # Check 4: Config position limit
        if open_count >= self.config.risk.max_open_positions:
            raise RiskViolation(
                f"At configured max positions ({open_count}/{self.config.risk.max_open_positions})"
            )
        
        # Check 5: Daily loss limit (hard limit)
        daily_loss_pct = abs(min(0, self._daily_stats["pnl"])) / portfolio.total_capital
        if daily_loss_pct >= self.ABSOLUTE_MAX_DAILY_LOSS:
            raise RiskViolation(
                f"Daily loss {daily_loss_pct:.1%} exceeds absolute max "
                f"{self.ABSOLUTE_MAX_DAILY_LOSS:.1%}"
            )
        
        # Check 6: Config daily loss limit
        if daily_loss_pct >= self.config.risk.daily_loss_limit:
            raise RiskViolation(
                f"Daily loss {daily_loss_pct:.1%} exceeds configured limit "
                f"{self.config.risk.daily_loss_limit:.1%}"
            )
        
        # Check 7: Mandatory stop loss
        if decision.stop_loss is None:
            raise RiskViolation("Trade must have a stop loss")
        
        # Check 8: Available capital
        if decision.position_value > portfolio.available_capital:
            raise RiskViolation(
                f"Insufficient capital: need ${decision.position_value:.2f}, "
                f"have ${portfolio.available_capital:.2f}"
            )
        
        # Check 9: Minimum position size
        if decision.position_size < 1:
            raise RiskViolation("Position size must be at least 1 contract")
        
        logger.debug("All pre-trade checks passed")
    
    def _build_order(self, decision: TradeDecision) -> Order:
        """
        Build an order from a trade decision.
        
        Args:
            decision: Trade decision
            
        Returns:
            Order object
        """
        order_id = str(uuid.uuid4())[:8]
        
        if decision.action == TradeAction.BUY_YES:
            contract_type = "yes"
        else:  # BUY_NO
            contract_type = "no"
        
        return Order(
            order_id=order_id,
            ticker=decision.market.ticker,
            side=OrderSide.BUY,
            contract_type=contract_type,
            quantity=decision.position_size,
            limit_price=decision.entry_price,
        )
    
    def _confirm_trade(self, order: Order, decision: TradeDecision) -> bool:
        """
        Confirm trade with user (in paper trading, always confirms).
        
        Args:
            order: Order to confirm
            decision: Trade decision
            
        Returns:
            True if confirmed
        """
        if self.paper_trading:
            logger.info(
                f"[PAPER] Auto-confirming: {order.side.value} {order.quantity} "
                f"{order.contract_type.upper()} @ {order.limit_price}¢"
            )
            return True
        
        # In live mode, would prompt for confirmation
        # For now, always confirm in stub
        logger.warning("Live trade confirmation not implemented - auto-confirming")
        return True
    
    def _simulate_order(self, order: Order) -> Order:
        """
        Simulate order execution for paper trading.
        
        Args:
            order: Order to simulate
            
        Returns:
            Updated order with simulated fill
        """
        logger.info(f"[PAPER] Simulating order {order.order_id}")
        
        # Simulate network delay
        time.sleep(0.1)
        
        # Simulate fill (always succeeds in paper trading)
        order.status = OrderStatus.FILLED
        order.filled_quantity = order.quantity
        order.filled_price = order.limit_price
        order.kalshi_order_id = f"PAPER-{order.order_id}"
        order.updated_at = datetime.now(timezone.utc)
        
        logger.info(
            f"[PAPER] Order filled: {order.quantity} contracts @ {order.filled_price}¢"
        )
        
        return order
    
    def _place_real_order(self, order: Order) -> Order:
        """
        Place a real order on Kalshi.
        
        ⚠️  STUB: This is not implemented. Do not use for real trading
        without implementing actual API calls.
        
        Args:
            order: Order to place
            
        Returns:
            Updated order
        """
        logger.error("Real order placement not implemented!")
        order.status = OrderStatus.FAILED
        order.error_message = "Real trading not implemented"
        return order
    
    def _create_position(self, order: Order, decision: TradeDecision) -> Position:
        """
        Create a position from a filled order.
        
        Args:
            order: Filled order
            decision: Original trade decision
            
        Returns:
            New Position object
        """
        position_id = f"POS-{order.order_id}"
        
        position = Position(
            position_id=position_id,
            ticker=order.ticker,
            contract_type=order.contract_type,
            quantity=order.filled_quantity,
            entry_price=order.filled_price,
            current_price=order.filled_price,
            stop_loss=decision.stop_loss,
            take_profit=decision.take_profit,
            decision=decision,
        )
        
        self._positions[position_id] = position
        
        logger.info(f"Created position {position_id}")
        
        return position
    
    def _reset_daily_stats_if_needed(self) -> None:
        """Reset daily stats if it's a new day."""
        today = datetime.now(timezone.utc).date()
        if self._daily_stats["date"] != today:
            logger.info("New trading day - resetting daily stats")
            self._daily_stats = {
                "trades": 0,
                "pnl": 0.0,
                "date": today,
            }
    
    def get_order(self, order_id: str) -> Optional[Order]:
        """
        Get an order by ID.
        
        Args:
            order_id: Order identifier
            
        Returns:
            Order or None
        """
        return self._orders.get(order_id)
    
    def get_position(self, position_id: str) -> Optional[Position]:
        """
        Get a position by ID.
        
        Args:
            position_id: Position identifier
            
        Returns:
            Position or None
        """
        return self._positions.get(position_id)
    
    def get_open_positions(self) -> list[Position]:
        """
        Get all open positions.
        
        Returns:
            List of open positions
        """
        return list(self._positions.values())
    
    def close_position(self, position_id: str, reason: str = "manual") -> Optional[Order]:
        """
        Close an open position.
        
        Args:
            position_id: Position to close
            reason: Reason for closing
            
        Returns:
            Closing order or None
        """
        position = self._positions.get(position_id)
        if not position:
            logger.warning(f"Position {position_id} not found")
            return None
        
        logger.info(f"Closing position {position_id}: {reason}")
        
        # Create closing order (sell what we bought)
        order_id = str(uuid.uuid4())[:8]
        order = Order(
            order_id=order_id,
            ticker=position.ticker,
            side=OrderSide.SELL,
            contract_type=position.contract_type,
            quantity=position.quantity,
            limit_price=position.current_price,
        )
        
        # Execute
        if self.paper_trading:
            order = self._simulate_order(order)
        else:
            order = self._place_real_order(order)
        
        if order.is_successful:
            # Calculate realized P&L
            realized_pnl = position.unrealized_pnl
            self._daily_stats["pnl"] += realized_pnl
            
            # Remove position
            del self._positions[position_id]
            
            logger.info(
                f"Position closed: P&L ${realized_pnl:+.2f} "
                f"(daily P&L: ${self._daily_stats['pnl']:+.2f})"
            )
        
        self._orders[order.order_id] = order
        return order
    
    def get_daily_stats(self) -> dict:
        """
        Get daily trading statistics.
        
        Returns:
            Dictionary with daily stats
        """
        self._reset_daily_stats_if_needed()
        return self._daily_stats.copy()
