"""
Decision Engine
===============

DECIDE phase of the trading pipeline.
Makes trading decisions based on signals, research, and risk analysis.
Implements position sizing using Kelly criterion or fixed fraction.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from .scanner import Market
from .signals import Signal, SignalStrength, SignalDirection
from .research import ResearchContext, RiskLevel

logger = logging.getLogger(__name__)


class TradeAction(Enum):
    """Possible trading actions."""
    BUY_YES = "buy_yes"     # Go long (buy YES contracts)
    BUY_NO = "buy_no"       # Go short (buy NO contracts)
    WAIT = "wait"           # No action
    SKIP = "skip"           # Skip due to risk/override


@dataclass
class TradeDecision:
    """
    A trading decision with full context.
    
    Attributes:
        market: Target market
        action: Recommended action
        signal: Underlying signal
        research: Research context
        position_size: Recommended position size (contracts)
        position_value: Recommended position value ($)
        entry_price: Target entry price
        stop_loss: Stop loss price
        take_profit: Take profit price
        confidence: Decision confidence (0-1)
        reason: Human-readable explanation
        override_reason: If action was overridden, why
        created_at: When decision was made
    """
    market: Market
    action: TradeAction
    signal: Optional[Signal]
    research: Optional[ResearchContext]
    position_size: int
    position_value: float
    entry_price: float
    stop_loss: Optional[float]
    take_profit: Optional[float]
    confidence: float
    reason: str
    override_reason: Optional[str] = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    
    @property
    def is_trade(self) -> bool:
        """Check if this decision recommends trading."""
        return self.action in [TradeAction.BUY_YES, TradeAction.BUY_NO]
    
    @property
    def is_long(self) -> bool:
        """Check if this is a long position."""
        return self.action == TradeAction.BUY_YES
    
    def to_dict(self) -> dict:
        """Convert to dictionary for logging."""
        return {
            "ticker": self.market.ticker,
            "action": self.action.value,
            "position_size": self.position_size,
            "position_value": self.position_value,
            "entry_price": self.entry_price,
            "stop_loss": self.stop_loss,
            "take_profit": self.take_profit,
            "confidence": self.confidence,
            "reason": self.reason,
            "override_reason": self.override_reason,
            "created_at": self.created_at.isoformat(),
        }


@dataclass
class PortfolioState:
    """
    Current state of the portfolio.
    
    Used for position sizing and risk management decisions.
    """
    total_capital: float
    available_capital: float
    open_positions: int
    daily_pnl: float
    daily_trades: int
    
    @property
    def capital_deployed(self) -> float:
        """Calculate deployed capital."""
        return self.total_capital - self.available_capital
    
    @property
    def deployment_ratio(self) -> float:
        """Calculate capital deployment ratio."""
        if self.total_capital == 0:
            return 0
        return self.capital_deployed / self.total_capital


class DecisionEngine:
    """
    Makes trading decisions based on signals and research.
    
    The engine evaluates signals, applies research context,
    checks risk limits, and determines optimal position sizing.
    
    Example:
        engine = DecisionEngine(config)
        decision = engine.decide(signal, research, portfolio)
        if decision.is_trade:
            executor.execute(decision)
    """
    
    def __init__(self, config):
        """
        Initialize the decision engine.
        
        Args:
            config: Configuration object
        """
        self.config = config
        self._decision_history: list[TradeDecision] = []
        
        logger.info("DecisionEngine initialized")
    
    def decide(
        self,
        signal: Signal,
        research: Optional[ResearchContext],
        portfolio: PortfolioState,
    ) -> TradeDecision:
        """
        Make a trading decision based on signal and context.
        
        Args:
            signal: Trading signal to evaluate
            research: Research context (optional)
            portfolio: Current portfolio state
            
        Returns:
            TradeDecision with recommended action
        """
        market = signal.market
        logger.info(f"Evaluating decision for {market.ticker}")
        
        # Check for overrides first
        override = self._check_overrides(signal, research, portfolio)
        if override:
            return self._create_skip_decision(market, signal, override)
        
        # Determine action based on signal direction
        if signal.direction == SignalDirection.LONG:
            action = TradeAction.BUY_YES
            entry_price = market.yes_price
        elif signal.direction == SignalDirection.SHORT:
            action = TradeAction.BUY_NO
            entry_price = market.no_price
        else:
            return self._create_wait_decision(market, signal, "Neutral signal direction")
        
        # Calculate position size
        position_value, position_size = self._calculate_position_size(
            signal, research, portfolio, entry_price
        )
        
        if position_size == 0:
            return self._create_wait_decision(market, signal, "Position size too small")
        
        # Calculate stop loss and take profit
        stop_loss = self._calculate_stop_loss(entry_price, action)
        take_profit = self._calculate_take_profit(entry_price, action)
        
        # Calculate confidence
        confidence = self._calculate_confidence(signal, research)
        
        # Build reason
        reason = self._build_reason(signal, research, confidence)
        
        decision = TradeDecision(
            market=market,
            action=action,
            signal=signal,
            research=research,
            position_size=position_size,
            position_value=position_value,
            entry_price=entry_price,
            stop_loss=stop_loss,
            take_profit=take_profit,
            confidence=confidence,
            reason=reason,
        )
        
        self._decision_history.append(decision)
        
        logger.info(
            f"Decision: {action.value} {position_size} @ {entry_price}¢ "
            f"(confidence={confidence:.2f})"
        )
        
        return decision
    
    def _check_overrides(
        self,
        signal: Signal,
        research: Optional[ResearchContext],
        portfolio: PortfolioState,
    ) -> Optional[str]:
        """
        Check for conditions that override normal trading.
        
        Args:
            signal: Trading signal
            research: Research context
            portfolio: Portfolio state
            
        Returns:
            Override reason or None
        """
        # Check kill switch
        import os
        if os.path.exists("/tmp/kalshi-stop"):
            return "Kill switch active (/tmp/kalshi-stop exists)"
        
        # Check daily loss limit
        if portfolio.total_capital > 0:
            daily_loss_pct = abs(min(0, portfolio.daily_pnl)) / portfolio.total_capital
            if daily_loss_pct >= self.config.risk.daily_loss_limit:
                return f"Daily loss limit reached ({daily_loss_pct:.1%})"
        
        # Check max open positions
        if portfolio.open_positions >= self.config.risk.max_open_positions:
            return f"Max open positions reached ({portfolio.open_positions})"
        
        # Check extreme risk from research
        if research and research.risk_level == RiskLevel.EXTREME:
            return f"Research indicates extreme risk"
        
        # Check signal strength
        min_strength = SignalStrength[self.config.strategy.signal_threshold]
        if not signal.strength.meets_threshold(min_strength):
            return f"Signal too weak ({signal.strength.value} < {min_strength.value})"
        
        # Check expired signal
        if signal.is_expired:
            return "Signal has expired"
        
        return None
    
    def _calculate_position_size(
        self,
        signal: Signal,
        research: Optional[ResearchContext],
        portfolio: PortfolioState,
        entry_price: float,
    ) -> tuple[float, int]:
        """
        Calculate optimal position size.
        
        Uses Kelly criterion or fixed fraction based on config.
        
        Args:
            signal: Trading signal
            research: Research context
            portfolio: Portfolio state
            entry_price: Entry price in cents
            
        Returns:
            Tuple of (position_value, position_size)
        """
        method = self.config.strategy.position_sizing
        
        if method == "kelly":
            fraction = self._kelly_fraction(signal, research)
        else:  # fixed
            fraction = self.config.strategy.fixed_fraction
        
        # Apply max capital per trade limit
        max_fraction = self.config.risk.max_capital_per_trade
        fraction = min(fraction, max_fraction)
        
        # Calculate position value
        position_value = portfolio.available_capital * fraction
        
        # Calculate number of contracts (price is in cents, value in dollars)
        price_dollars = entry_price / 100
        position_size = int(position_value / price_dollars)
        
        # Recalculate actual value
        actual_value = position_size * price_dollars
        
        logger.debug(
            f"Position sizing: {method} fraction={fraction:.2%}, "
            f"value=${actual_value:.2f}, size={position_size}"
        )
        
        return actual_value, position_size
    
    def _kelly_fraction(
        self,
        signal: Signal,
        research: Optional[ResearchContext],
    ) -> float:
        """
        Calculate Kelly criterion fraction.
        
        Kelly = (p * b - q) / b
        where p = win probability, q = 1-p, b = win/loss ratio
        
        Args:
            signal: Trading signal
            research: Research context
            
        Returns:
            Optimal fraction to bet
        """
        # Estimate win probability from signal and research
        p = self._estimate_win_probability(signal, research)
        q = 1 - p
        
        # For binary prediction markets, b ≈ 1 (risk/reward roughly equal)
        # Adjusted for actual odds based on price
        price = signal.market.yes_price / 100  # Convert to probability
        
        if signal.direction == SignalDirection.LONG:
            b = (1 - price) / price  # Win ratio for YES bet
        else:
            b = price / (1 - price)  # Win ratio for NO bet
        
        kelly = (p * b - q) / b if b > 0 else 0
        
        # Use fractional Kelly (half) for safety
        kelly = max(0, kelly) * 0.5
        
        return min(kelly, 0.25)  # Cap at 25%
    
    def _estimate_win_probability(
        self,
        signal: Signal,
        research: Optional[ResearchContext],
    ) -> float:
        """
        Estimate probability of winning the trade.
        
        Args:
            signal: Trading signal
            research: Research context
            
        Returns:
            Estimated win probability (0-1)
        """
        # Base probability from signal score
        base_prob = 0.5 + (signal.score - 0.5) * 0.3  # Scale signal impact
        
        # Adjust for research confidence
        if research:
            research_adj = (research.confidence - 0.5) * 0.1
            base_prob += research_adj
        
        # Adjust for signal strength
        if signal.strength == SignalStrength.STRONG:
            base_prob += 0.05
        elif signal.strength == SignalStrength.WEAK:
            base_prob -= 0.05
        
        return max(0.1, min(0.9, base_prob))
    
    def _calculate_stop_loss(
        self,
        entry_price: float,
        action: TradeAction,
    ) -> float:
        """
        Calculate stop loss price.
        
        Args:
            entry_price: Entry price in cents
            action: Trade action
            
        Returns:
            Stop loss price in cents
        """
        stop_pct = self.config.risk.mandatory_stop_loss
        
        if action == TradeAction.BUY_YES:
            # For long, stop loss is below entry
            stop_loss = entry_price * (1 - stop_pct)
        else:
            # For short (buying NO), stop loss is above entry
            # But since NO price moves opposite to YES, we add
            stop_loss = entry_price * (1 + stop_pct)
        
        return max(1, min(99, stop_loss))  # Keep within valid range
    
    def _calculate_take_profit(
        self,
        entry_price: float,
        action: TradeAction,
    ) -> float:
        """
        Calculate take profit price.
        
        Uses 2:1 reward/risk ratio.
        
        Args:
            entry_price: Entry price in cents
            action: Trade action
            
        Returns:
            Take profit price in cents
        """
        stop_pct = self.config.risk.mandatory_stop_loss
        tp_pct = stop_pct * 2  # 2:1 reward/risk
        
        if action == TradeAction.BUY_YES:
            take_profit = entry_price * (1 + tp_pct)
        else:
            take_profit = entry_price * (1 - tp_pct)
        
        return max(1, min(99, take_profit))
    
    def _calculate_confidence(
        self,
        signal: Signal,
        research: Optional[ResearchContext],
    ) -> float:
        """
        Calculate overall decision confidence.
        
        Args:
            signal: Trading signal
            research: Research context
            
        Returns:
            Confidence score (0-1)
        """
        # Start with signal score
        confidence = signal.score * 0.6
        
        # Add research contribution
        if research:
            confidence += research.confidence * 0.3
            
            # Penalty for high risk
            if research.risk_level == RiskLevel.HIGH:
                confidence *= 0.8
            elif research.risk_level == RiskLevel.EXTREME:
                confidence *= 0.5
        else:
            confidence += 0.15  # Default research contribution
        
        # Boost for strong signals
        if signal.strength == SignalStrength.STRONG:
            confidence += 0.1
        
        return min(1.0, confidence)
    
    def _build_reason(
        self,
        signal: Signal,
        research: Optional[ResearchContext],
        confidence: float,
    ) -> str:
        """
        Build human-readable reason for the decision.
        
        Args:
            signal: Trading signal
            research: Research context
            confidence: Decision confidence
            
        Returns:
            Explanation string
        """
        parts = [signal.reason]
        
        if research:
            if research.key_factors:
                parts.append(f"Key factors: {', '.join(research.key_factors[:2])}")
            parts.append(f"Risk level: {research.risk_level.value}")
        
        parts.append(f"Confidence: {confidence:.0%}")
        
        return ". ".join(parts)
    
    def _create_wait_decision(
        self,
        market: Market,
        signal: Signal,
        reason: str,
    ) -> TradeDecision:
        """Create a WAIT decision."""
        return TradeDecision(
            market=market,
            action=TradeAction.WAIT,
            signal=signal,
            research=None,
            position_size=0,
            position_value=0,
            entry_price=0,
            stop_loss=None,
            take_profit=None,
            confidence=0,
            reason=reason,
        )
    
    def _create_skip_decision(
        self,
        market: Market,
        signal: Signal,
        override_reason: str,
    ) -> TradeDecision:
        """Create a SKIP decision due to override."""
        return TradeDecision(
            market=market,
            action=TradeAction.SKIP,
            signal=signal,
            research=None,
            position_size=0,
            position_value=0,
            entry_price=0,
            stop_loss=None,
            take_profit=None,
            confidence=0,
            reason=f"Skipped: {override_reason}",
            override_reason=override_reason,
        )
    
    def get_decision_history(self, limit: int = 50) -> list[TradeDecision]:
        """
        Get recent decision history.
        
        Args:
            limit: Maximum decisions to return
            
        Returns:
            Recent decisions, newest first
        """
        return sorted(
            self._decision_history[-limit:],
            key=lambda d: d.created_at,
            reverse=True,
        )
