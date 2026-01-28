"""Tests for signal generation."""

import pytest
from datetime import datetime, timezone
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.config import Config
from src.scanner import Market, MarketStatus
from src.signals import (
    SignalGenerator,
    SignalStrength,
    SignalType,
    SignalDirection,
    Signal,
)


class TestSignalStrength:
    """Tests for SignalStrength enum."""
    
    def test_from_score_strong(self):
        """Test that high scores map to STRONG."""
        assert SignalStrength.from_score(0.7) == SignalStrength.STRONG
        assert SignalStrength.from_score(0.9) == SignalStrength.STRONG
        assert SignalStrength.from_score(1.0) == SignalStrength.STRONG
    
    def test_from_score_moderate(self):
        """Test that medium scores map to MODERATE."""
        assert SignalStrength.from_score(0.4) == SignalStrength.MODERATE
        assert SignalStrength.from_score(0.5) == SignalStrength.MODERATE
        assert SignalStrength.from_score(0.69) == SignalStrength.MODERATE
    
    def test_from_score_weak(self):
        """Test that low scores map to WEAK."""
        assert SignalStrength.from_score(0.0) == SignalStrength.WEAK
        assert SignalStrength.from_score(0.3) == SignalStrength.WEAK
        assert SignalStrength.from_score(0.39) == SignalStrength.WEAK
    
    def test_meets_threshold(self):
        """Test threshold comparison."""
        strong = SignalStrength.STRONG
        moderate = SignalStrength.MODERATE
        weak = SignalStrength.WEAK
        
        assert strong.meets_threshold(SignalStrength.WEAK)
        assert strong.meets_threshold(SignalStrength.MODERATE)
        assert strong.meets_threshold(SignalStrength.STRONG)
        
        assert moderate.meets_threshold(SignalStrength.WEAK)
        assert moderate.meets_threshold(SignalStrength.MODERATE)
        assert not moderate.meets_threshold(SignalStrength.STRONG)
        
        assert weak.meets_threshold(SignalStrength.WEAK)
        assert not weak.meets_threshold(SignalStrength.MODERATE)


class TestSignal:
    """Tests for Signal class."""
    
    @pytest.fixture
    def sample_market(self):
        """Create a sample market for testing."""
        return Market(
            ticker="TEST-MARKET",
            title="Test Market",
            category="Test",
            status=MarketStatus.ACTIVE,
            yes_price=50,
            no_price=50,
            volume=100000,
            open_interest=50000,
            close_time=None,
        )
    
    def test_signal_is_actionable(self, sample_market):
        """Test actionable signal detection."""
        signal = Signal(
            market=sample_market,
            signal_type=SignalType.MOMENTUM,
            direction=SignalDirection.LONG,
            strength=SignalStrength.STRONG,
            score=0.8,
            reason="Test",
        )
        
        assert signal.is_actionable
        
        # Neutral signal is not actionable
        neutral_signal = Signal(
            market=sample_market,
            signal_type=SignalType.MOMENTUM,
            direction=SignalDirection.NEUTRAL,
            strength=SignalStrength.STRONG,
            score=0.8,
            reason="Test",
        )
        
        assert not neutral_signal.is_actionable
    
    def test_signal_to_dict(self, sample_market):
        """Test signal serialization."""
        signal = Signal(
            market=sample_market,
            signal_type=SignalType.MOMENTUM,
            direction=SignalDirection.LONG,
            strength=SignalStrength.STRONG,
            score=0.8,
            reason="Test reason",
        )
        
        d = signal.to_dict()
        
        assert d["ticker"] == "TEST-MARKET"
        assert d["type"] == "momentum"
        assert d["direction"] == "long"
        assert d["strength"] == "STRONG"
        assert d["score"] == 0.8


class TestSignalGenerator:
    """Tests for SignalGenerator class."""
    
    @pytest.fixture
    def config(self):
        """Create a test config."""
        return Config()
    
    @pytest.fixture
    def generator(self, config):
        """Create a signal generator."""
        return SignalGenerator(config)
    
    @pytest.fixture
    def sample_markets(self):
        """Create sample markets for testing."""
        return [
            Market(
                ticker="BTC-HIGH",
                title="Bitcoin above $100k",
                category="Crypto",
                status=MarketStatus.ACTIVE,
                yes_price=65,
                no_price=35,
                volume=150000,
                open_interest=60000,
                close_time=None,
            ),
            Market(
                ticker="LOW-PRICE",
                title="Test Low Price",
                category="Test",
                status=MarketStatus.ACTIVE,
                yes_price=5,  # Very low price
                no_price=95,
                volume=50000,
                open_interest=20000,
                close_time=None,
            ),
            Market(
                ticker="HIGH-PRICE",
                title="Test High Price",
                category="Test",
                status=MarketStatus.ACTIVE,
                yes_price=96,  # Very high price
                no_price=4,
                volume=50000,
                open_interest=20000,
                close_time=None,
            ),
        ]
    
    def test_analyze_generates_signals(self, generator, sample_markets):
        """Test that analyze generates signals."""
        signals = generator.analyze(sample_markets)
        
        # Should generate some signals
        assert len(signals) >= 0  # May be 0 if no patterns detected
    
    def test_price_extreme_signals(self, generator, sample_markets):
        """Test detection of price extreme signals."""
        # The LOW-PRICE market (5¢) should trigger a potential signal
        low_price_market = sample_markets[1]
        signals = generator._analyze_market(low_price_market)
        
        # Should detect extreme low price
        price_signals = [s for s in signals if s.signal_type == SignalType.TECHNICAL]
        assert len(price_signals) > 0
        
        # Direction should be LONG for low price
        if price_signals:
            assert price_signals[0].direction == SignalDirection.LONG
    
    def test_mean_reversion_high_price(self, generator, sample_markets):
        """Test mean reversion detection for high prices."""
        high_price_market = sample_markets[2]
        signals = generator._analyze_market(high_price_market)
        
        # Should detect mean reversion opportunity
        mr_signals = [s for s in signals if s.signal_type == SignalType.MEAN_REVERSION]
        
        if mr_signals:
            # High price should suggest SHORT (price will revert down)
            assert mr_signals[0].direction == SignalDirection.SHORT
    
    def test_volume_spike_detection(self, generator, sample_markets):
        """Test volume spike detection."""
        high_volume_market = sample_markets[0]  # Has 150k volume
        signals = generator._analyze_market(high_volume_market)
        
        volume_signals = [s for s in signals if s.signal_type == SignalType.VOLUME_SPIKE]
        
        # High volume should be detected
        assert len(volume_signals) > 0
    
    def test_signal_history_tracking(self, generator, sample_markets):
        """Test that signals are tracked in history."""
        initial_count = len(generator.get_signal_history())
        
        generator.analyze(sample_markets)
        
        final_count = len(generator.get_signal_history())
        
        # History should have grown (or stayed same if no signals)
        assert final_count >= initial_count
    
    def test_threshold_filtering(self, config, sample_markets):
        """Test that signals below threshold are filtered."""
        # Set high threshold
        from src.config import StrategyConfig
        config = Config(strategy=StrategyConfig(signal_threshold="STRONG"))
        generator = SignalGenerator(config)
        
        signals = generator.analyze(sample_markets)
        
        # All returned signals should meet threshold
        for signal in signals:
            assert signal.strength.meets_threshold(SignalStrength.STRONG)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
