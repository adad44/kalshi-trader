"""Tests for configuration management."""

import pytest
import tempfile
import os
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.config import Config, RiskConfig, StrategyConfig


class TestConfig:
    """Tests for Config class."""
    
    def test_default_config(self):
        """Test loading default configuration."""
        config = Config()
        
        assert config.risk.max_capital_per_trade == 0.10
        assert config.risk.max_leverage == 3.0
        assert config.execution.paper_trading is True
    
    def test_hard_limits_enforced(self):
        """Test that hard limits are enforced."""
        # Try to create config with values exceeding hard limits
        risk = RiskConfig(
            max_capital_per_trade=0.50,  # Exceeds 0.25 limit
            max_leverage=10.0,           # Exceeds 5.0 limit
            daily_loss_limit=0.80,       # Exceeds 0.50 limit
        )
        config = Config(risk=risk)
        
        # Should be clamped to absolute maximums
        assert config.risk.max_capital_per_trade == Config.ABSOLUTE_MAX_CAPITAL_PER_TRADE
        assert config.risk.max_leverage == Config.ABSOLUTE_MAX_LEVERAGE
        assert config.risk.daily_loss_limit == Config.ABSOLUTE_MAX_DAILY_LOSS
    
    def test_invalid_values_rejected(self):
        """Test that invalid values raise errors."""
        with pytest.raises(ValueError):
            risk = RiskConfig(max_capital_per_trade=1.5)  # > 1.0 is invalid
            Config(risk=risk)
        
        with pytest.raises(ValueError):
            risk = RiskConfig(max_open_positions=0)  # Must be >= 1
            Config(risk=risk)
    
    def test_invalid_signal_threshold(self):
        """Test that invalid signal threshold raises error."""
        with pytest.raises(ValueError):
            strategy = StrategyConfig(signal_threshold="INVALID")
            Config(strategy=strategy)
    
    def test_load_yaml(self):
        """Test loading from YAML file."""
        yaml_content = """
risk:
  max_capital_per_trade: 0.05
  max_leverage: 2
strategy:
  scan_interval_hours: 6
execution:
  paper_trading: true
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            f.write(yaml_content)
            f.flush()
            
            config = Config.load(f.name)
            
            assert config.risk.max_capital_per_trade == 0.05
            assert config.risk.max_leverage == 2.0
            assert config.strategy.scan_interval_hours == 6
            assert config.execution.paper_trading is True
        
        os.unlink(f.name)
    
    def test_missing_config_uses_defaults(self):
        """Test that missing config file uses defaults."""
        config = Config.load("nonexistent_config.yaml")
        
        assert config.risk.max_capital_per_trade == 0.10
        assert config.execution.paper_trading is True
    
    def test_env_override(self):
        """Test environment variable overrides."""
        os.environ["KALSHI_EXECUTION_PAPER_TRADING"] = "false"
        
        try:
            # This would apply the override
            data = Config._apply_env_overrides({})
            assert data.get("execution", {}).get("paper_trading") is False
        finally:
            del os.environ["KALSHI_EXECUTION_PAPER_TRADING"]
    
    def test_effective_api_url(self):
        """Test getting effective API URL."""
        # Paper trading should use demo URL
        config = Config()
        assert "demo" in config.get_effective_api_url()
        
        # Live trading should use production URL
        from src.config import ExecutionConfig
        config = Config(execution=ExecutionConfig(paper_trading=False))
        assert "demo" not in config.get_effective_api_url()
    
    def test_to_dict_redacts_secrets(self):
        """Test that to_dict redacts API secrets."""
        from src.config import ApiConfig
        config = Config(api=ApiConfig(
            kalshi_api_key="secret_key",
            kalshi_api_secret="secret_secret",
        ))
        
        d = config.to_dict()
        
        assert d["api"]["kalshi_api_key"] == "***"
        assert d["api"]["kalshi_api_secret"] == "***"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
