"""
Configuration Management
========================

Handles loading, validation, and access to trading bot configuration.
Supports YAML files, environment variables, and runtime overrides.
"""

import os
import logging
from pathlib import Path
from typing import Any, Optional
from dataclasses import dataclass, field
import yaml

logger = logging.getLogger(__name__)


@dataclass
class RiskConfig:
    """Risk management configuration."""
    max_capital_per_trade: float = 0.10
    max_leverage: float = 3.0
    daily_loss_limit: float = 0.20
    max_open_positions: int = 3
    mandatory_stop_loss: float = 0.15
    max_single_loss: float = 0.05


@dataclass
class StrategyConfig:
    """Strategy configuration."""
    scan_interval_hours: int = 4
    monitor_interval_minutes: int = 30
    signal_threshold: str = "MODERATE"
    market_filters: list[str] = field(default_factory=lambda: [".*BTC.*", ".*CRYPTO.*"])
    position_sizing: str = "fixed"
    fixed_fraction: float = 0.05


@dataclass
class ExecutionConfig:
    """Execution configuration."""
    paper_trading: bool = True
    confirm_before_trade: bool = True
    max_retries: int = 3
    retry_delay: float = 2.0
    order_timeout: float = 30.0


@dataclass
class AlertConfig:
    """Alert configuration."""
    console: bool = True
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""


@dataclass
class DatabaseConfig:
    """Database configuration."""
    path: str = "data/trades/trades.db"
    log_retention_days: int = 90


@dataclass
class ApiConfig:
    """API configuration."""
    kalshi_api_key: str = ""
    kalshi_api_secret: str = ""
    perplexity_api_key: str = ""
    kalshi_base_url: str = "https://trading-api.kalshi.com/trade-api/v2"
    kalshi_demo_url: str = "https://demo-api.kalshi.com/trade-api/v2"


class Config:
    """
    Central configuration manager for the trading bot.
    
    Loads configuration from YAML files with environment variable overrides.
    Validates all risk parameters to ensure safety limits are respected.
    
    Example:
        config = Config.load("config/default.yaml")
        max_trade = config.risk.max_capital_per_trade
    """
    
    # HARD LIMITS - These cannot be overridden
    ABSOLUTE_MAX_CAPITAL_PER_TRADE = 0.25  # 25% absolute max
    ABSOLUTE_MAX_LEVERAGE = 5.0
    ABSOLUTE_MAX_DAILY_LOSS = 0.50  # 50% absolute max
    
    def __init__(
        self,
        risk: Optional[RiskConfig] = None,
        strategy: Optional[StrategyConfig] = None,
        execution: Optional[ExecutionConfig] = None,
        alerts: Optional[AlertConfig] = None,
        database: Optional[DatabaseConfig] = None,
        api: Optional[ApiConfig] = None,
    ):
        """
        Initialize configuration with optional overrides.
        
        Args:
            risk: Risk management settings
            strategy: Trading strategy settings
            execution: Order execution settings
            alerts: Alert system settings
            database: Database settings
            api: API credentials and endpoints
        """
        self.risk = risk or RiskConfig()
        self.strategy = strategy or StrategyConfig()
        self.execution = execution or ExecutionConfig()
        self.alerts = alerts or AlertConfig()
        self.database = database or DatabaseConfig()
        self.api = api or ApiConfig()
        
        self._validate()
    
    def _validate(self) -> None:
        """
        Validate configuration values and enforce hard limits.
        
        Raises:
            ValueError: If any configuration violates safety limits
        """
        # Enforce absolute limits
        if self.risk.max_capital_per_trade > self.ABSOLUTE_MAX_CAPITAL_PER_TRADE:
            logger.warning(
                f"max_capital_per_trade {self.risk.max_capital_per_trade} exceeds "
                f"absolute limit {self.ABSOLUTE_MAX_CAPITAL_PER_TRADE}, clamping"
            )
            self.risk.max_capital_per_trade = self.ABSOLUTE_MAX_CAPITAL_PER_TRADE
        
        if self.risk.max_leverage > self.ABSOLUTE_MAX_LEVERAGE:
            logger.warning(
                f"max_leverage {self.risk.max_leverage} exceeds "
                f"absolute limit {self.ABSOLUTE_MAX_LEVERAGE}, clamping"
            )
            self.risk.max_leverage = self.ABSOLUTE_MAX_LEVERAGE
        
        if self.risk.daily_loss_limit > self.ABSOLUTE_MAX_DAILY_LOSS:
            logger.warning(
                f"daily_loss_limit {self.risk.daily_loss_limit} exceeds "
                f"absolute limit {self.ABSOLUTE_MAX_DAILY_LOSS}, clamping"
            )
            self.risk.daily_loss_limit = self.ABSOLUTE_MAX_DAILY_LOSS
        
        # Validate ranges
        if not 0 < self.risk.max_capital_per_trade <= 1:
            raise ValueError("max_capital_per_trade must be between 0 and 1")
        
        if not 0 < self.risk.mandatory_stop_loss <= 1:
            raise ValueError("mandatory_stop_loss must be between 0 and 1")
        
        if self.risk.max_open_positions < 1:
            raise ValueError("max_open_positions must be at least 1")
        
        if self.strategy.signal_threshold not in ["WEAK", "MODERATE", "STRONG"]:
            raise ValueError("signal_threshold must be WEAK, MODERATE, or STRONG")
        
        logger.info("Configuration validated successfully")
    
    @classmethod
    def load(cls, config_path: str = "config/default.yaml") -> "Config":
        """
        Load configuration from a YAML file.
        
        Environment variables can override config values using the pattern:
        KALSHI_<SECTION>_<KEY> (e.g., KALSHI_RISK_MAX_LEVERAGE=2)
        
        Args:
            config_path: Path to the YAML configuration file
            
        Returns:
            Initialized Config object
            
        Raises:
            FileNotFoundError: If config file doesn't exist
            yaml.YAMLError: If config file is invalid YAML
        """
        path = Path(config_path)
        
        if not path.exists():
            logger.warning(f"Config file {config_path} not found, using defaults")
            return cls()
        
        with open(path) as f:
            data = yaml.safe_load(f) or {}
        
        logger.info(f"Loaded configuration from {config_path}")
        
        # Apply environment variable overrides
        data = cls._apply_env_overrides(data)
        
        # Build config objects
        risk = RiskConfig(**data.get("risk", {}))
        strategy_data = data.get("strategy", {})
        strategy = StrategyConfig(
            scan_interval_hours=strategy_data.get("scan_interval_hours", 4),
            monitor_interval_minutes=strategy_data.get("monitor_interval_minutes", 30),
            signal_threshold=strategy_data.get("signal_threshold", "MODERATE"),
            market_filters=strategy_data.get("market_filters", [".*BTC.*"]),
            position_sizing=strategy_data.get("position_sizing", "fixed"),
            fixed_fraction=strategy_data.get("fixed_fraction", 0.05),
        )
        execution = ExecutionConfig(**data.get("execution", {}))
        alerts = AlertConfig(**data.get("alerts", {}))
        database = DatabaseConfig(**data.get("database", {}))
        api = ApiConfig(**data.get("api", {}))
        
        return cls(
            risk=risk,
            strategy=strategy,
            execution=execution,
            alerts=alerts,
            database=database,
            api=api,
        )
    
    @staticmethod
    def _apply_env_overrides(data: dict[str, Any]) -> dict[str, Any]:
        """
        Apply environment variable overrides to configuration.
        
        Pattern: KALSHI_<SECTION>_<KEY>=value
        Example: KALSHI_EXECUTION_PAPER_TRADING=false
        
        Args:
            data: Configuration dictionary
            
        Returns:
            Updated configuration dictionary
        """
        env_prefix = "KALSHI_"
        
        for key, value in os.environ.items():
            if not key.startswith(env_prefix):
                continue
            
            parts = key[len(env_prefix):].lower().split("_", 1)
            if len(parts) != 2:
                continue
            
            section, param = parts
            
            if section not in data:
                data[section] = {}
            
            # Type conversion
            if value.lower() in ("true", "false"):
                value = value.lower() == "true"
            elif value.replace(".", "").isdigit():
                value = float(value) if "." in value else int(value)
            
            data[section][param] = value
            logger.debug(f"Environment override: {section}.{param} = {value}")
        
        return data
    
    def get_effective_api_url(self) -> str:
        """
        Get the effective API URL based on paper trading mode.
        
        Returns:
            Demo URL if paper trading, production URL otherwise
        """
        if self.execution.paper_trading:
            return self.api.kalshi_demo_url
        return self.api.kalshi_base_url
    
    def to_dict(self) -> dict[str, Any]:
        """
        Convert configuration to a dictionary.
        
        Note: API secrets are redacted for safety.
        
        Returns:
            Configuration as a dictionary with secrets redacted
        """
        from dataclasses import asdict
        
        result = {
            "risk": asdict(self.risk),
            "strategy": asdict(self.strategy),
            "execution": asdict(self.execution),
            "alerts": asdict(self.alerts),
            "database": asdict(self.database),
            "api": {
                **asdict(self.api),
                "kalshi_api_key": "***" if self.api.kalshi_api_key else "",
                "kalshi_api_secret": "***" if self.api.kalshi_api_secret else "",
                "perplexity_api_key": "***" if self.api.perplexity_api_key else "",
            },
        }
        return result
    
    def __repr__(self) -> str:
        return f"Config(paper_trading={self.execution.paper_trading}, max_positions={self.risk.max_open_positions})"
