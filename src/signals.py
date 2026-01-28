"""
Signal Generator
================

SIGNAL phase of the trading pipeline.
Analyzes market data to generate trading signals.
Detects patterns like momentum, mean reversion, and breakouts.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from .scanner import Market

logger = logging.getLogger(__name__)


class SignalStrength(Enum):
    """Signal strength classification."""
    WEAK = "WEAK"
    MODERATE = "MODERATE"
    STRONG = "STRONG"
    
    @classmethod
    def from_score(cls, score: float) -> "SignalStrength":
        """
        Convert a numerical score to signal strength.
        
        Args:
            score: Score between 0 and 1
            
        Returns:
            Corresponding SignalStrength
        """
        if score >= 0.7:
            return cls.STRONG
        elif score >= 0.4:
            return cls.MODERATE
        else:
            return cls.WEAK
    
    def meets_threshold(self, threshold: "SignalStrength") -> bool:
        """
        Check if this signal meets a minimum threshold.
        
        Args:
            threshold: Minimum required strength
            
        Returns:
            True if this signal meets or exceeds threshold
        """
        order = [SignalStrength.WEAK, SignalStrength.MODERATE, SignalStrength.STRONG]
        return order.index(self) >= order.index(threshold)


class SignalType(Enum):
    """Type of trading signal."""
    MOMENTUM = "momentum"           # Price trending strongly
    MEAN_REVERSION = "mean_reversion"  # Price likely to revert
    BREAKOUT = "breakout"           # Breaking through support/resistance
    VOLUME_SPIKE = "volume_spike"   # Unusual volume activity
    NEWS_CATALYST = "news_catalyst"  # External event driving price
    TECHNICAL = "technical"         # General technical pattern


class SignalDirection(Enum):
    """Direction of the signal."""
    LONG = "long"    # Expect YES price to increase
    SHORT = "short"  # Expect YES price to decrease
    NEUTRAL = "neutral"


@dataclass
class Signal:
    """
    Represents a trading signal.
    
    Attributes:
        market: The market this signal applies to
        signal_type: Type of signal detected
        direction: Suggested trade direction
        strength: Signal strength classification
        score: Numerical confidence score (0-1)
        reason: Human-readable explanation
        generated_at: When signal was generated
        expires_at: When signal becomes stale
        metadata: Additional signal-specific data
    """
    market: Market
    signal_type: SignalType
    direction: SignalDirection
    strength: SignalStrength
    score: float
    reason: str
    generated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    expires_at: Optional[datetime] = None
    metadata: dict = field(default_factory=dict)
    
    @property
    def is_expired(self) -> bool:
        """Check if signal has expired."""
        if self.expires_at is None:
            return False
        return datetime.now(timezone.utc) > self.expires_at
    
    @property
    def is_actionable(self) -> bool:
        """Check if signal is actionable (not expired, has direction)."""
        return (
            not self.is_expired
            and self.direction != SignalDirection.NEUTRAL
        )
    
    def to_dict(self) -> dict:
        """Convert signal to dictionary for logging."""
        return {
            "ticker": self.market.ticker,
            "type": self.signal_type.value,
            "direction": self.direction.value,
            "strength": self.strength.value,
            "score": self.score,
            "reason": self.reason,
            "generated_at": self.generated_at.isoformat(),
            "metadata": self.metadata,
        }


class SignalGenerator:
    """
    Generates trading signals from market data.
    
    Analyzes markets using multiple strategies:
    - Momentum detection
    - Mean reversion identification
    - Breakout patterns
    - Volume analysis
    
    Example:
        generator = SignalGenerator(config)
        signals = generator.analyze(markets)
        strong_signals = [s for s in signals if s.strength == SignalStrength.STRONG]
    """
    
    # Thresholds for signal detection
    MOMENTUM_THRESHOLD = 5.0      # % price change for momentum
    VOLUME_SPIKE_MULTIPLIER = 2.0  # x average volume
    EXTREME_PRICE_LOW = 10        # Below this = potential mean reversion
    EXTREME_PRICE_HIGH = 90       # Above this = potential mean reversion
    
    def __init__(self, config):
        """
        Initialize the signal generator.
        
        Args:
            config: Configuration object
        """
        self.config = config
        self.signal_threshold = SignalStrength[config.strategy.signal_threshold]
        self._signal_history: list[Signal] = []
        
        logger.info(f"SignalGenerator initialized (threshold={self.signal_threshold.value})")
    
    def analyze(self, markets: list[Market]) -> list[Signal]:
        """
        Analyze markets and generate signals.
        
        Runs all signal detection strategies and returns
        signals that meet the configured threshold.
        
        Args:
            markets: List of markets to analyze
            
        Returns:
            List of generated signals
        """
        signals: list[Signal] = []
        
        for market in markets:
            market_signals = self._analyze_market(market)
            
            # Filter by threshold
            filtered = [
                s for s in market_signals
                if s.strength.meets_threshold(self.signal_threshold)
            ]
            
            signals.extend(filtered)
        
        # Sort by score (highest first)
        signals.sort(key=lambda s: s.score, reverse=True)
        
        # Track history
        self._signal_history.extend(signals)
        
        logger.info(f"Generated {len(signals)} signals from {len(markets)} markets")
        
        return signals
    
    def _analyze_market(self, market: Market) -> list[Signal]:
        """
        Run all signal strategies on a single market.
        
        Args:
            market: Market to analyze
            
        Returns:
            List of signals for this market
        """
        signals = []
        
        # Run each strategy
        if signal := self._check_momentum(market):
            signals.append(signal)
        
        if signal := self._check_mean_reversion(market):
            signals.append(signal)
        
        if signal := self._check_volume_spike(market):
            signals.append(signal)
        
        if signal := self._check_price_extremes(market):
            signals.append(signal)
        
        return signals
    
    def _check_momentum(self, market: Market) -> Optional[Signal]:
        """
        Check for momentum signal.
        
        Momentum is detected when price has moved significantly
        in one direction, suggesting continuation.
        
        Args:
            market: Market to check
            
        Returns:
            Momentum signal or None
        """
        price_change = market.price_change(hours=24)
        
        if price_change is None:
            return None
        
        if abs(price_change) < self.MOMENTUM_THRESHOLD:
            return None
        
        # Determine direction and strength
        if price_change > 0:
            direction = SignalDirection.LONG
            reason = f"Price up {price_change:.1f}% in 24h, momentum continuation"
        else:
            direction = SignalDirection.SHORT
            reason = f"Price down {abs(price_change):.1f}% in 24h, momentum continuation"
        
        # Score based on magnitude of change
        score = min(abs(price_change) / 20, 1.0)  # 20% = max score
        
        return Signal(
            market=market,
            signal_type=SignalType.MOMENTUM,
            direction=direction,
            strength=SignalStrength.from_score(score),
            score=score,
            reason=reason,
            metadata={"price_change_24h": price_change},
        )
    
    def _check_mean_reversion(self, market: Market) -> Optional[Signal]:
        """
        Check for mean reversion signal.
        
        Mean reversion is suggested when price has moved far from
        typical range and may snap back.
        
        Args:
            market: Market to check
            
        Returns:
            Mean reversion signal or None
        """
        price = market.yes_price
        
        # Look for extreme prices that might revert
        if price > self.EXTREME_PRICE_HIGH:
            direction = SignalDirection.SHORT
            score = (price - self.EXTREME_PRICE_HIGH) / (100 - self.EXTREME_PRICE_HIGH)
            reason = f"Price at {price}¢, potential reversion from extreme high"
        elif price < self.EXTREME_PRICE_LOW:
            direction = SignalDirection.LONG
            score = (self.EXTREME_PRICE_LOW - price) / self.EXTREME_PRICE_LOW
            reason = f"Price at {price}¢, potential reversion from extreme low"
        else:
            return None
        
        # Mean reversion signals are inherently risky, cap score
        score = min(score * 0.8, 0.8)
        
        return Signal(
            market=market,
            signal_type=SignalType.MEAN_REVERSION,
            direction=direction,
            strength=SignalStrength.from_score(score),
            score=score,
            reason=reason,
            metadata={"current_price": price},
        )
    
    def _check_volume_spike(self, market: Market) -> Optional[Signal]:
        """
        Check for volume spike signal.
        
        Unusual volume often precedes price movement.
        Direction is inferred from recent price trend.
        
        Args:
            market: Market to check
            
        Returns:
            Volume spike signal or None
        """
        # In real implementation, compare to historical average
        # For stub, use absolute threshold
        if market.volume < 100000:
            return None
        
        # Volume is high - check price trend for direction
        price_change = market.price_change(hours=4)
        
        if price_change is None:
            direction = SignalDirection.NEUTRAL
            reason = f"High volume ({market.volume:,}), direction unclear"
            score = 0.3
        elif price_change > 0:
            direction = SignalDirection.LONG
            reason = f"Volume spike ({market.volume:,}) with upward price movement"
            score = 0.5
        else:
            direction = SignalDirection.SHORT
            reason = f"Volume spike ({market.volume:,}) with downward price movement"
            score = 0.5
        
        return Signal(
            market=market,
            signal_type=SignalType.VOLUME_SPIKE,
            direction=direction,
            strength=SignalStrength.from_score(score),
            score=score,
            reason=reason,
            metadata={"volume": market.volume},
        )
    
    def _check_price_extremes(self, market: Market) -> Optional[Signal]:
        """
        Check for extreme price opportunities.
        
        Very low or high prices may indicate mispricing
        or high-conviction bets.
        
        Args:
            market: Market to check
            
        Returns:
            Price extreme signal or None
        """
        price = market.yes_price
        
        # Only flag very extreme prices
        if 5 <= price <= 95:
            return None
        
        if price < 5:
            direction = SignalDirection.LONG
            score = (5 - price) / 5 * 0.6  # Cap at 0.6
            reason = f"Very low price ({price}¢) - potential asymmetric opportunity"
        else:  # price > 95
            direction = SignalDirection.SHORT
            score = (price - 95) / 5 * 0.6
            reason = f"Very high price ({price}¢) - potential asymmetric opportunity"
        
        return Signal(
            market=market,
            signal_type=SignalType.TECHNICAL,
            direction=direction,
            strength=SignalStrength.from_score(score),
            score=score,
            reason=reason,
            metadata={"extreme_price": price},
        )
    
    def get_signal_history(self, limit: int = 50) -> list[Signal]:
        """
        Get recent signal history.
        
        Args:
            limit: Maximum signals to return
            
        Returns:
            Recent signals, newest first
        """
        return sorted(
            self._signal_history[-limit:],
            key=lambda s: s.generated_at,
            reverse=True,
        )
    
    def clear_expired_signals(self) -> int:
        """
        Remove expired signals from history.
        
        Returns:
            Number of signals removed
        """
        before = len(self._signal_history)
        self._signal_history = [s for s in self._signal_history if not s.is_expired]
        removed = before - len(self._signal_history)
        
        if removed > 0:
            logger.info(f"Cleared {removed} expired signals")
        
        return removed
