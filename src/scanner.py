"""
Market Scanner
==============

SCAN phase of the trading pipeline.
Monitors Kalshi markets for trading opportunities.
Fetches market data, filters for tradeable opportunities,
and tracks price movements.
"""

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional
from enum import Enum

logger = logging.getLogger(__name__)


class MarketStatus(Enum):
    """Market trading status."""
    ACTIVE = "active"
    CLOSED = "closed"
    SETTLED = "settled"
    SUSPENDED = "suspended"


@dataclass
class Market:
    """
    Represents a Kalshi prediction market.
    
    Attributes:
        ticker: Unique market identifier (e.g., "KXBTC-24JAN15-T50000")
        title: Human-readable market title
        category: Market category (e.g., "Crypto", "Politics")
        status: Current trading status
        yes_price: Current YES price (0-100 cents)
        no_price: Current NO price (0-100 cents)
        volume: Total trading volume
        open_interest: Current open interest
        close_time: When the market closes
        last_updated: Last price update timestamp
    """
    ticker: str
    title: str
    category: str
    status: MarketStatus
    yes_price: float
    no_price: float
    volume: int
    open_interest: int
    close_time: Optional[datetime]
    last_updated: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    
    # Price history for tracking movement
    price_history: list[tuple[datetime, float]] = field(default_factory=list)
    
    @property
    def spread(self) -> float:
        """Calculate bid-ask spread."""
        return abs(100 - self.yes_price - self.no_price)
    
    @property
    def mid_price(self) -> float:
        """Calculate mid-market price."""
        return (self.yes_price + (100 - self.no_price)) / 2
    
    @property
    def is_tradeable(self) -> bool:
        """Check if market is open for trading."""
        return self.status == MarketStatus.ACTIVE
    
    def price_change(self, hours: int = 24) -> Optional[float]:
        """
        Calculate price change over specified hours.
        
        Args:
            hours: Lookback period in hours
            
        Returns:
            Price change as percentage, or None if insufficient data
        """
        if len(self.price_history) < 2:
            return None
        
        cutoff = datetime.now(timezone.utc).timestamp() - (hours * 3600)
        old_prices = [p for t, p in self.price_history if t.timestamp() < cutoff]
        
        if not old_prices:
            return None
        
        old_price = old_prices[-1]
        return ((self.yes_price - old_price) / old_price) * 100 if old_price > 0 else None


@dataclass
class ScanResult:
    """
    Result of a market scan operation.
    
    Attributes:
        timestamp: When the scan was performed
        markets_scanned: Total number of markets checked
        markets_matched: Markets matching filter criteria
        opportunities: Markets identified as potential opportunities
        errors: Any errors encountered during scan
    """
    timestamp: datetime
    markets_scanned: int
    markets_matched: list[Market]
    opportunities: list[Market]
    errors: list[str] = field(default_factory=list)
    
    @property
    def success(self) -> bool:
        """Check if scan completed without critical errors."""
        return len(self.errors) == 0


class KalshiApiClient:
    """
    Client for interacting with Kalshi API.
    
    This is a STUB implementation. Real API calls should be added
    when deploying with actual credentials.
    
    ⚠️  WARNING: This stub returns simulated data for testing.
    """
    
    def __init__(self, api_key: str = "", api_secret: str = "", base_url: str = ""):
        """
        Initialize the API client.
        
        Args:
            api_key: Kalshi API key
            api_secret: Kalshi API secret
            base_url: API base URL
        """
        self.api_key = api_key
        self.api_secret = api_secret
        self.base_url = base_url
        self._authenticated = False
        
        if not api_key or not api_secret:
            logger.warning("API credentials not provided - using stub mode")
    
    def authenticate(self) -> bool:
        """
        Authenticate with the Kalshi API.
        
        Returns:
            True if authentication successful
            
        Note:
            STUB: Always returns True in test mode
        """
        if not self.api_key:
            logger.info("STUB MODE: Simulating authentication")
            self._authenticated = True
            return True
        
        # TODO: Implement real authentication
        # POST /login with API credentials
        logger.info("STUB: Real authentication not implemented")
        self._authenticated = True
        return True
    
    def get_markets(
        self,
        status: Optional[str] = "active",
        category: Optional[str] = None,
        limit: int = 100,
    ) -> list[dict]:
        """
        Fetch markets from Kalshi API.
        
        Args:
            status: Filter by market status
            category: Filter by category
            limit: Maximum number of markets to return
            
        Returns:
            List of market data dictionaries
            
        Note:
            STUB: Returns simulated market data
        """
        logger.info(f"STUB: Fetching markets (status={status}, limit={limit})")
        
        # Simulated market data for testing
        stub_markets = [
            {
                "ticker": "KXBTC-24DEC31-T100000",
                "title": "Will Bitcoin exceed $100,000 by Dec 31, 2024?",
                "category": "Crypto",
                "status": "active",
                "yes_price": 65,
                "no_price": 35,
                "volume": 125000,
                "open_interest": 45000,
                "close_time": "2024-12-31T23:59:59Z",
            },
            {
                "ticker": "KXBTC-24DEC31-T150000",
                "title": "Will Bitcoin exceed $150,000 by Dec 31, 2024?",
                "category": "Crypto",
                "status": "active",
                "yes_price": 22,
                "no_price": 78,
                "volume": 89000,
                "open_interest": 32000,
                "close_time": "2024-12-31T23:59:59Z",
            },
            {
                "ticker": "KXETH-24DEC31-T5000",
                "title": "Will Ethereum exceed $5,000 by Dec 31, 2024?",
                "category": "Crypto",
                "status": "active",
                "yes_price": 45,
                "no_price": 55,
                "volume": 67000,
                "open_interest": 28000,
                "close_time": "2024-12-31T23:59:59Z",
            },
            {
                "ticker": "KXPOLITICS-24NOV-DEM",
                "title": "Will Democrats win the 2024 Presidential Election?",
                "category": "Politics",
                "status": "active",
                "yes_price": 48,
                "no_price": 52,
                "volume": 2500000,
                "open_interest": 850000,
                "close_time": "2024-11-05T23:59:59Z",
            },
        ]
        
        return stub_markets[:limit]
    
    def get_market_history(
        self,
        ticker: str,
        hours: int = 24,
    ) -> list[dict]:
        """
        Fetch price history for a market.
        
        Args:
            ticker: Market ticker
            hours: Hours of history to fetch
            
        Returns:
            List of historical price points
            
        Note:
            STUB: Returns simulated history
        """
        logger.info(f"STUB: Fetching history for {ticker}")
        
        # Simulated price history
        now = datetime.now(timezone.utc)
        return [
            {"timestamp": now.isoformat(), "yes_price": 65},
            {"timestamp": (now.replace(hour=now.hour - 1)).isoformat(), "yes_price": 64},
            {"timestamp": (now.replace(hour=now.hour - 2)).isoformat(), "yes_price": 63},
        ]


class MarketScanner:
    """
    Scans Kalshi markets for trading opportunities.
    
    The scanner fetches market data, applies filters, and identifies
    markets that match the configured criteria for potential trades.
    
    Example:
        scanner = MarketScanner(config)
        result = scanner.scan()
        for market in result.opportunities:
            print(f"Opportunity: {market.title} @ {market.yes_price}¢")
    """
    
    def __init__(self, config):
        """
        Initialize the scanner.
        
        Args:
            config: Configuration object
        """
        self.config = config
        self.api = KalshiApiClient(
            api_key=config.api.kalshi_api_key,
            api_secret=config.api.kalshi_api_secret,
            base_url=config.get_effective_api_url(),
        )
        self._last_scan: Optional[ScanResult] = None
        self._market_cache: dict[str, Market] = {}
        
        logger.info("MarketScanner initialized")
    
    def scan(self, force_refresh: bool = False) -> ScanResult:
        """
        Perform a market scan.
        
        Fetches all active markets, applies configured filters,
        and identifies potential trading opportunities.
        
        Args:
            force_refresh: Bypass cache and fetch fresh data
            
        Returns:
            ScanResult containing matched markets and opportunities
        """
        logger.info("Starting market scan...")
        timestamp = datetime.now(timezone.utc)
        errors: list[str] = []
        
        # Authenticate if needed
        if not self.api._authenticated:
            if not self.api.authenticate():
                errors.append("Authentication failed")
                return ScanResult(
                    timestamp=timestamp,
                    markets_scanned=0,
                    markets_matched=[],
                    opportunities=[],
                    errors=errors,
                )
        
        # Fetch markets
        try:
            raw_markets = self.api.get_markets(status="active")
            logger.info(f"Fetched {len(raw_markets)} markets")
        except Exception as e:
            logger.error(f"Failed to fetch markets: {e}")
            errors.append(str(e))
            return ScanResult(
                timestamp=timestamp,
                markets_scanned=0,
                markets_matched=[],
                opportunities=[],
                errors=errors,
            )
        
        # Parse and filter markets
        markets: list[Market] = []
        matched: list[Market] = []
        
        for raw in raw_markets:
            try:
                market = self._parse_market(raw)
                markets.append(market)
                
                # Apply filters
                if self._matches_filters(market):
                    matched.append(market)
                    self._market_cache[market.ticker] = market
                    
            except Exception as e:
                logger.warning(f"Failed to parse market: {e}")
                errors.append(f"Parse error: {e}")
        
        # Identify opportunities
        opportunities = self._identify_opportunities(matched)
        
        result = ScanResult(
            timestamp=timestamp,
            markets_scanned=len(markets),
            markets_matched=matched,
            opportunities=opportunities,
            errors=errors,
        )
        
        self._last_scan = result
        
        logger.info(
            f"Scan complete: {len(markets)} scanned, {len(matched)} matched, "
            f"{len(opportunities)} opportunities"
        )
        
        return result
    
    def _parse_market(self, raw: dict) -> Market:
        """
        Parse raw API response into Market object.
        
        Args:
            raw: Raw market data from API
            
        Returns:
            Parsed Market object
        """
        close_time = None
        if raw.get("close_time"):
            close_time = datetime.fromisoformat(raw["close_time"].replace("Z", "+00:00"))
        
        return Market(
            ticker=raw["ticker"],
            title=raw["title"],
            category=raw.get("category", "Unknown"),
            status=MarketStatus(raw.get("status", "active")),
            yes_price=raw["yes_price"],
            no_price=raw["no_price"],
            volume=raw.get("volume", 0),
            open_interest=raw.get("open_interest", 0),
            close_time=close_time,
        )
    
    def _matches_filters(self, market: Market) -> bool:
        """
        Check if market matches configured filters.
        
        Args:
            market: Market to check
            
        Returns:
            True if market matches all filters
        """
        if not market.is_tradeable:
            return False
        
        # Check market filters (regex patterns)
        filters = self.config.strategy.market_filters
        if filters:
            combined = f"{market.ticker} {market.title} {market.category}"
            if not any(re.search(f, combined, re.IGNORECASE) for f in filters):
                return False
        
        return True
    
    def _identify_opportunities(self, markets: list[Market]) -> list[Market]:
        """
        Identify trading opportunities from matched markets.
        
        An opportunity is a market with:
        - Sufficient volume and liquidity
        - Reasonable spread
        - Recent price movement indicating potential
        
        Args:
            markets: Pre-filtered markets
            
        Returns:
            Markets identified as opportunities
        """
        opportunities = []
        
        for market in markets:
            score = self._score_opportunity(market)
            if score >= 0.5:  # Minimum opportunity score
                opportunities.append(market)
                logger.debug(f"Opportunity: {market.ticker} (score={score:.2f})")
        
        # Sort by score (highest first)
        opportunities.sort(
            key=lambda m: self._score_opportunity(m),
            reverse=True,
        )
        
        return opportunities
    
    def _score_opportunity(self, market: Market) -> float:
        """
        Score a market's opportunity potential (0-1).
        
        Factors:
        - Volume (higher = better liquidity)
        - Spread (lower = better)
        - Price (avoid extreme prices near 0 or 100)
        
        Args:
            market: Market to score
            
        Returns:
            Opportunity score between 0 and 1
        """
        score = 0.0
        
        # Volume score (0-0.3)
        if market.volume > 100000:
            score += 0.3
        elif market.volume > 50000:
            score += 0.2
        elif market.volume > 10000:
            score += 0.1
        
        # Spread score (0-0.3)
        if market.spread < 2:
            score += 0.3
        elif market.spread < 5:
            score += 0.2
        elif market.spread < 10:
            score += 0.1
        
        # Price score - prefer mid-range prices (0-0.4)
        mid = market.mid_price
        if 30 <= mid <= 70:
            score += 0.4
        elif 20 <= mid <= 80:
            score += 0.3
        elif 10 <= mid <= 90:
            score += 0.2
        else:
            score += 0.1
        
        return min(score, 1.0)
    
    def get_cached_market(self, ticker: str) -> Optional[Market]:
        """
        Get a market from the cache.
        
        Args:
            ticker: Market ticker
            
        Returns:
            Cached Market object or None
        """
        return self._market_cache.get(ticker)
    
    def get_last_scan(self) -> Optional[ScanResult]:
        """
        Get the result of the last scan.
        
        Returns:
            Last ScanResult or None if no scan performed
        """
        return self._last_scan
