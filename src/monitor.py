"""
Position Monitor
================

MONITOR phase of the trading pipeline.
Tracks open positions, monitors stop losses, and generates alerts.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional, Callable
from enum import Enum

from .config import Config
from .executor import Position, TradeExecutor
from .scanner import MarketScanner, Market

logger = logging.getLogger(__name__)


class AlertLevel(Enum):
    """Alert severity level."""
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class AlertType(Enum):
    """Type of alert."""
    STOP_LOSS_APPROACHING = "stop_loss_approaching"
    STOP_LOSS_HIT = "stop_loss_hit"
    TAKE_PROFIT_APPROACHING = "take_profit_approaching"
    TAKE_PROFIT_HIT = "take_profit_hit"
    LARGE_MOVE = "large_move"
    POSITION_AGING = "position_aging"
    DAILY_LOSS_WARNING = "daily_loss_warning"
    SYSTEM_ERROR = "system_error"


@dataclass
class Alert:
    """
    An alert notification.
    
    Attributes:
        alert_id: Unique alert identifier
        alert_type: Type of alert
        level: Severity level
        position: Related position (if any)
        message: Human-readable message
        data: Additional alert data
        created_at: When alert was generated
        acknowledged: Whether alert has been seen
    """
    alert_id: str
    alert_type: AlertType
    level: AlertLevel
    position: Optional[Position]
    message: str
    data: dict = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    acknowledged: bool = False
    
    def to_dict(self) -> dict:
        """Convert to dictionary for logging."""
        return {
            "alert_id": self.alert_id,
            "type": self.alert_type.value,
            "level": self.level.value,
            "position_id": self.position.position_id if self.position else None,
            "message": self.message,
            "created_at": self.created_at.isoformat(),
        }


@dataclass
class MonitorResult:
    """
    Result of a monitoring check.
    
    Attributes:
        timestamp: When check was performed
        positions_checked: Number of positions checked
        alerts_generated: New alerts from this check
        actions_taken: Automatic actions taken (e.g., stop loss triggers)
        errors: Any errors during monitoring
    """
    timestamp: datetime
    positions_checked: int
    alerts_generated: list[Alert]
    actions_taken: list[str]
    errors: list[str] = field(default_factory=list)
    
    @property
    def success(self) -> bool:
        """Check if monitoring completed without errors."""
        return len(self.errors) == 0


class PositionMonitor:
    """
    Monitors open positions and generates alerts.
    
    Performs regular checks on positions to:
    - Track P&L
    - Monitor stop losses and take profits
    - Detect unusual price movements
    - Warn about position aging
    
    Example:
        monitor = PositionMonitor(config, executor, scanner)
        result = monitor.check()
        for alert in result.alerts_generated:
            print(f"[{alert.level.value}] {alert.message}")
    """
    
    # Thresholds
    STOP_LOSS_WARNING_PCT = 0.50    # Warn when 50% of the way to SL
    TAKE_PROFIT_WARNING_PCT = 0.80  # Notify when 80% of the way to TP
    LARGE_MOVE_PCT = 0.10           # 10% move in a check interval
    POSITION_AGE_WARNING_HOURS = 72  # Warn if position older than 3 days
    
    def __init__(
        self,
        config: Config,
        executor: TradeExecutor,
        scanner: MarketScanner,
    ):
        """
        Initialize the monitor.
        
        Args:
            config: Configuration object
            executor: Trade executor with positions
            scanner: Market scanner for price updates
        """
        self.config = config
        self.executor = executor
        self.scanner = scanner
        
        self._alerts: list[Alert] = []
        self._alert_counter = 0
        self._last_check: Optional[datetime] = None
        self._alert_handlers: list[Callable[[Alert], None]] = []
        
        # Register console handler by default
        if config.alerts.console:
            self._alert_handlers.append(self._console_alert_handler)
        
        logger.info("PositionMonitor initialized")
    
    def check(self) -> MonitorResult:
        """
        Perform a monitoring check on all positions.
        
        Updates position prices, checks for stop loss/take profit,
        and generates alerts as needed.
        
        Returns:
            MonitorResult with check details
        """
        timestamp = datetime.now(timezone.utc)
        logger.info("Running position monitor check...")
        
        alerts: list[Alert] = []
        actions: list[str] = []
        errors: list[str] = []
        
        positions = self.executor.get_open_positions()
        
        for position in positions:
            try:
                position_alerts, position_actions = self._check_position(position)
                alerts.extend(position_alerts)
                actions.extend(position_actions)
            except Exception as e:
                logger.error(f"Error checking position {position.position_id}: {e}")
                errors.append(f"Position {position.position_id}: {e}")
        
        # Check daily stats
        daily_alerts = self._check_daily_stats()
        alerts.extend(daily_alerts)
        
        # Dispatch alerts
        for alert in alerts:
            self._dispatch_alert(alert)
        
        # Store alerts
        self._alerts.extend(alerts)
        self._last_check = timestamp
        
        result = MonitorResult(
            timestamp=timestamp,
            positions_checked=len(positions),
            alerts_generated=alerts,
            actions_taken=actions,
            errors=errors,
        )
        
        logger.info(
            f"Monitor check complete: {len(positions)} positions, "
            f"{len(alerts)} alerts, {len(actions)} actions"
        )
        
        return result
    
    def _check_position(self, position: Position) -> tuple[list[Alert], list[str]]:
        """
        Check a single position.
        
        Args:
            position: Position to check
            
        Returns:
            Tuple of (alerts, actions taken)
        """
        alerts: list[Alert] = []
        actions: list[str] = []
        
        # Update price from scanner
        market = self.scanner.get_cached_market(position.ticker)
        if market:
            new_price = market.yes_price if position.contract_type == "yes" else market.no_price
            old_price = position.current_price
            position.update_price(new_price)
            
            # Check for large move
            if old_price > 0:
                move_pct = abs(new_price - old_price) / old_price
                if move_pct >= self.LARGE_MOVE_PCT:
                    alert = self._create_alert(
                        AlertType.LARGE_MOVE,
                        AlertLevel.WARNING,
                        position,
                        f"Large price move: {old_price:.0f}¢ → {new_price:.0f}¢ ({move_pct:.1%})",
                        {"old_price": old_price, "new_price": new_price, "move_pct": move_pct},
                    )
                    alerts.append(alert)
        
        # Check stop loss
        if position.stop_loss:
            sl_alerts, sl_actions = self._check_stop_loss(position)
            alerts.extend(sl_alerts)
            actions.extend(sl_actions)
        
        # Check take profit
        if position.take_profit:
            tp_alerts = self._check_take_profit(position)
            alerts.extend(tp_alerts)
        
        # Check position age
        age_alerts = self._check_position_age(position)
        alerts.extend(age_alerts)
        
        return alerts, actions
    
    def _check_stop_loss(self, position: Position) -> tuple[list[Alert], list[str]]:
        """
        Check if position is approaching or has hit stop loss.
        
        Args:
            position: Position to check
            
        Returns:
            Tuple of (alerts, actions taken)
        """
        alerts: list[Alert] = []
        actions: list[str] = []
        
        if position.stop_loss is None:
            return alerts, actions
        
        # Calculate distance to stop loss
        if position.contract_type == "yes":
            # For YES: stop loss hit when price falls below SL
            sl_distance = position.current_price - position.stop_loss
            sl_range = position.entry_price - position.stop_loss
            sl_hit = position.current_price <= position.stop_loss
        else:
            # For NO: stop loss hit when price rises above SL
            sl_distance = position.stop_loss - position.current_price
            sl_range = position.stop_loss - position.entry_price
            sl_hit = position.current_price >= position.stop_loss
        
        if sl_hit:
            # Stop loss hit - should close position
            alert = self._create_alert(
                AlertType.STOP_LOSS_HIT,
                AlertLevel.CRITICAL,
                position,
                f"🛑 STOP LOSS HIT: {position.ticker} @ {position.current_price}¢ (SL: {position.stop_loss}¢)",
                {"current_price": position.current_price, "stop_loss": position.stop_loss},
            )
            alerts.append(alert)
            
            # Trigger automatic close
            self.executor.close_position(position.position_id, reason="stop_loss_hit")
            actions.append(f"Closed {position.position_id} due to stop loss")
            
        elif sl_range > 0:
            # Check if approaching stop loss
            sl_progress = 1 - (sl_distance / sl_range) if sl_range > 0 else 0
            if sl_progress >= self.STOP_LOSS_WARNING_PCT:
                alert = self._create_alert(
                    AlertType.STOP_LOSS_APPROACHING,
                    AlertLevel.WARNING,
                    position,
                    f"⚠️ Approaching stop loss: {position.ticker} @ {position.current_price}¢ "
                    f"({sl_progress:.0%} to SL at {position.stop_loss}¢)",
                    {"current_price": position.current_price, "stop_loss": position.stop_loss, "progress": sl_progress},
                )
                alerts.append(alert)
        
        return alerts, actions
    
    def _check_take_profit(self, position: Position) -> list[Alert]:
        """
        Check if position is approaching or has hit take profit.
        
        Args:
            position: Position to check
            
        Returns:
            List of alerts
        """
        alerts: list[Alert] = []
        
        if position.take_profit is None:
            return alerts
        
        # Calculate distance to take profit
        if position.contract_type == "yes":
            # For YES: take profit hit when price rises above TP
            tp_distance = position.take_profit - position.current_price
            tp_range = position.take_profit - position.entry_price
            tp_hit = position.current_price >= position.take_profit
        else:
            # For NO: take profit hit when price falls below TP
            tp_distance = position.current_price - position.take_profit
            tp_range = position.entry_price - position.take_profit
            tp_hit = position.current_price <= position.take_profit
        
        if tp_hit:
            alert = self._create_alert(
                AlertType.TAKE_PROFIT_HIT,
                AlertLevel.INFO,
                position,
                f"🎯 TAKE PROFIT HIT: {position.ticker} @ {position.current_price}¢ (TP: {position.take_profit}¢)",
                {"current_price": position.current_price, "take_profit": position.take_profit},
            )
            alerts.append(alert)
            
        elif tp_range > 0:
            # Check if approaching take profit
            tp_progress = 1 - (tp_distance / tp_range) if tp_range > 0 else 0
            if tp_progress >= self.TAKE_PROFIT_WARNING_PCT:
                alert = self._create_alert(
                    AlertType.TAKE_PROFIT_APPROACHING,
                    AlertLevel.INFO,
                    position,
                    f"📈 Approaching take profit: {position.ticker} @ {position.current_price}¢ "
                    f"({tp_progress:.0%} to TP at {position.take_profit}¢)",
                    {"current_price": position.current_price, "take_profit": position.take_profit, "progress": tp_progress},
                )
                alerts.append(alert)
        
        return alerts
    
    def _check_position_age(self, position: Position) -> list[Alert]:
        """
        Check if position is getting old.
        
        Args:
            position: Position to check
            
        Returns:
            List of alerts
        """
        alerts: list[Alert] = []
        
        age_hours = (datetime.now(timezone.utc) - position.opened_at).total_seconds() / 3600
        
        if age_hours >= self.POSITION_AGE_WARNING_HOURS:
            alert = self._create_alert(
                AlertType.POSITION_AGING,
                AlertLevel.INFO,
                position,
                f"📅 Position aging: {position.ticker} open for {age_hours:.0f} hours",
                {"age_hours": age_hours},
            )
            alerts.append(alert)
        
        return alerts
    
    def _check_daily_stats(self) -> list[Alert]:
        """
        Check daily statistics for warnings.
        
        Returns:
            List of alerts
        """
        alerts: list[Alert] = []
        
        stats = self.executor.get_daily_stats()
        
        # Warning at 50% of daily loss limit
        if stats["pnl"] < 0:
            # Get rough portfolio value (in real implementation, would track this)
            warning_threshold = self.config.risk.daily_loss_limit * 0.5
            
            # Create alert if losing significantly
            if abs(stats["pnl"]) > 100:  # $100 loss threshold for alert
                alert = self._create_alert(
                    AlertType.DAILY_LOSS_WARNING,
                    AlertLevel.WARNING,
                    None,
                    f"💸 Daily loss warning: ${abs(stats['pnl']):.2f} loss today across {stats['trades']} trades",
                    stats,
                )
                alerts.append(alert)
        
        return alerts
    
    def _create_alert(
        self,
        alert_type: AlertType,
        level: AlertLevel,
        position: Optional[Position],
        message: str,
        data: dict,
    ) -> Alert:
        """
        Create a new alert.
        
        Args:
            alert_type: Type of alert
            level: Severity level
            position: Related position
            message: Alert message
            data: Additional data
            
        Returns:
            New Alert object
        """
        self._alert_counter += 1
        alert_id = f"ALERT-{self._alert_counter:04d}"
        
        return Alert(
            alert_id=alert_id,
            alert_type=alert_type,
            level=level,
            position=position,
            message=message,
            data=data,
        )
    
    def _dispatch_alert(self, alert: Alert) -> None:
        """
        Dispatch an alert to all registered handlers.
        
        Args:
            alert: Alert to dispatch
        """
        for handler in self._alert_handlers:
            try:
                handler(alert)
            except Exception as e:
                logger.error(f"Alert handler error: {e}")
    
    def _console_alert_handler(self, alert: Alert) -> None:
        """
        Handle alert by printing to console.
        
        Args:
            alert: Alert to handle
        """
        level_prefix = {
            AlertLevel.INFO: "ℹ️ ",
            AlertLevel.WARNING: "⚠️ ",
            AlertLevel.CRITICAL: "🚨",
        }
        
        prefix = level_prefix.get(alert.level, "")
        logger.info(f"{prefix} {alert.message}")
    
    def add_alert_handler(self, handler: Callable[[Alert], None]) -> None:
        """
        Add a custom alert handler.
        
        Args:
            handler: Callable that receives Alert objects
        """
        self._alert_handlers.append(handler)
    
    def get_alerts(
        self,
        level: Optional[AlertLevel] = None,
        limit: int = 50,
    ) -> list[Alert]:
        """
        Get recent alerts.
        
        Args:
            level: Filter by level (optional)
            limit: Maximum alerts to return
            
        Returns:
            List of alerts, newest first
        """
        alerts = self._alerts
        
        if level:
            alerts = [a for a in alerts if a.level == level]
        
        return sorted(alerts[-limit:], key=lambda a: a.created_at, reverse=True)
    
    def acknowledge_alert(self, alert_id: str) -> bool:
        """
        Mark an alert as acknowledged.
        
        Args:
            alert_id: Alert to acknowledge
            
        Returns:
            True if alert was found and acknowledged
        """
        for alert in self._alerts:
            if alert.alert_id == alert_id:
                alert.acknowledged = True
                return True
        return False
    
    def get_position_summary(self) -> dict:
        """
        Get a summary of all positions.
        
        Returns:
            Dictionary with position summary
        """
        positions = self.executor.get_open_positions()
        
        total_value = sum(p.value for p in positions)
        total_pnl = sum(p.unrealized_pnl for p in positions)
        
        return {
            "open_positions": len(positions),
            "total_value": total_value,
            "unrealized_pnl": total_pnl,
            "positions": [
                {
                    "id": p.position_id,
                    "ticker": p.ticker,
                    "type": p.contract_type,
                    "qty": p.quantity,
                    "entry": p.entry_price,
                    "current": p.current_price,
                    "pnl": p.unrealized_pnl,
                }
                for p in positions
            ],
        }
