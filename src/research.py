"""
Research Engine
===============

RESEARCH phase of the trading pipeline.
Provides context analysis using Perplexity AI integration
and market context assessment.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional
from enum import Enum

from .scanner import Market
from .signals import Signal

logger = logging.getLogger(__name__)


class RiskLevel(Enum):
    """Risk assessment level."""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    EXTREME = "extreme"


@dataclass
class ResearchContext:
    """
    Context research results for a market.
    
    Attributes:
        market: The market being researched
        signal: Associated signal (if any)
        summary: AI-generated summary of relevant context
        key_factors: Important factors affecting the market
        sentiment: Overall sentiment assessment
        risk_level: Assessed risk level
        confidence: Confidence in the research (0-1)
        sources: Sources consulted
        generated_at: When research was performed
        raw_response: Raw API response (for debugging)
    """
    market: Market
    signal: Optional[Signal]
    summary: str
    key_factors: list[str]
    sentiment: str
    risk_level: RiskLevel
    confidence: float
    sources: list[str] = field(default_factory=list)
    generated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    raw_response: Optional[dict] = None
    
    def to_dict(self) -> dict:
        """Convert to dictionary for logging."""
        return {
            "ticker": self.market.ticker,
            "summary": self.summary,
            "key_factors": self.key_factors,
            "sentiment": self.sentiment,
            "risk_level": self.risk_level.value,
            "confidence": self.confidence,
            "sources": self.sources,
            "generated_at": self.generated_at.isoformat(),
        }


class PerplexityClient:
    """
    Client for Perplexity AI API.
    
    This is a STUB implementation. Real API calls should be added
    when deploying with actual credentials.
    
    ⚠️  WARNING: This stub returns simulated responses for testing.
    """
    
    def __init__(self, api_key: str = ""):
        """
        Initialize the Perplexity client.
        
        Args:
            api_key: Perplexity API key
        """
        self.api_key = api_key
        self._enabled = bool(api_key)
        
        if not api_key:
            logger.warning("Perplexity API key not provided - research disabled")
    
    def search(self, query: str, focus: str = "internet") -> dict:
        """
        Search using Perplexity AI.
        
        Args:
            query: Search query
            focus: Search focus (internet, news, academic)
            
        Returns:
            Search results dictionary
            
        Note:
            STUB: Returns simulated response
        """
        if not self._enabled:
            logger.info("STUB: Perplexity disabled, returning mock response")
            return self._mock_response(query)
        
        # TODO: Implement real Perplexity API call
        # POST https://api.perplexity.ai/chat/completions
        logger.info("STUB: Real Perplexity API not implemented")
        return self._mock_response(query)
    
    def _mock_response(self, query: str) -> dict:
        """Generate a mock response for testing."""
        return {
            "answer": f"Mock research response for: {query}",
            "sources": [
                "https://example.com/source1",
                "https://example.com/source2",
            ],
            "confidence": 0.7,
        }


class ResearchEngine:
    """
    Performs context research on trading signals.
    
    Uses Perplexity AI to gather relevant information about
    markets and events that might affect trading decisions.
    
    Example:
        engine = ResearchEngine(config)
        context = engine.research(signal)
        if context.risk_level == RiskLevel.EXTREME:
            print("Warning: High risk detected!")
    """
    
    def __init__(self, config):
        """
        Initialize the research engine.
        
        Args:
            config: Configuration object
        """
        self.config = config
        self.perplexity = PerplexityClient(config.api.perplexity_api_key)
        self._cache: dict[str, ResearchContext] = {}
        
        logger.info("ResearchEngine initialized")
    
    def research(
        self,
        signal: Signal,
        force_refresh: bool = False,
    ) -> ResearchContext:
        """
        Research context for a trading signal.
        
        Args:
            signal: Signal to research
            force_refresh: Bypass cache
            
        Returns:
            ResearchContext with gathered information
        """
        market = signal.market
        cache_key = f"{market.ticker}:{signal.signal_type.value}"
        
        # Check cache
        if not force_refresh and cache_key in self._cache:
            cached = self._cache[cache_key]
            age_hours = (datetime.now(timezone.utc) - cached.generated_at).seconds / 3600
            if age_hours < 2:  # Cache valid for 2 hours
                logger.debug(f"Using cached research for {market.ticker}")
                return cached
        
        logger.info(f"Researching context for {market.ticker}")
        
        # Build research query
        query = self._build_query(market, signal)
        
        # Query Perplexity
        response = self.perplexity.search(query)
        
        # Parse and assess
        context = self._parse_response(market, signal, response)
        
        # Cache result
        self._cache[cache_key] = context
        
        return context
    
    def research_market(self, market: Market) -> ResearchContext:
        """
        Research a market without a specific signal.
        
        Args:
            market: Market to research
            
        Returns:
            ResearchContext with gathered information
        """
        logger.info(f"Researching market: {market.ticker}")
        
        query = f"What is the current situation and outlook for: {market.title}? Include recent news and expert opinions."
        response = self.perplexity.search(query)
        
        return self._parse_response(market, None, response)
    
    def _build_query(self, market: Market, signal: Signal) -> str:
        """
        Build a research query for Perplexity.
        
        Args:
            market: Market being researched
            signal: Associated signal
            
        Returns:
            Query string for Perplexity
        """
        base_query = f"""
        Analyze this prediction market for trading:
        
        Market: {market.title}
        Current YES price: {market.yes_price}¢
        Signal type: {signal.signal_type.value}
        Signal direction: {signal.direction.value}
        
        Please provide:
        1. Summary of current situation
        2. Key factors that could affect the outcome
        3. Recent news or developments
        4. Overall risk assessment
        5. Confidence level in current market pricing
        """
        return base_query.strip()
    
    def _parse_response(
        self,
        market: Market,
        signal: Optional[Signal],
        response: dict,
    ) -> ResearchContext:
        """
        Parse Perplexity response into ResearchContext.
        
        Args:
            market: Market being researched
            signal: Associated signal
            response: Raw API response
            
        Returns:
            Parsed ResearchContext
        """
        # Extract key factors (in real implementation, parse from response)
        key_factors = self._extract_key_factors(market, response)
        
        # Assess sentiment
        sentiment = self._assess_sentiment(response)
        
        # Assess risk
        risk_level = self._assess_risk(market, signal, response)
        
        # Calculate confidence
        confidence = response.get("confidence", 0.5)
        
        return ResearchContext(
            market=market,
            signal=signal,
            summary=response.get("answer", "No summary available"),
            key_factors=key_factors,
            sentiment=sentiment,
            risk_level=risk_level,
            confidence=confidence,
            sources=response.get("sources", []),
            raw_response=response,
        )
    
    def _extract_key_factors(self, market: Market, response: dict) -> list[str]:
        """
        Extract key factors from research response.
        
        Args:
            market: Market being researched
            response: API response
            
        Returns:
            List of key factors
        """
        # In real implementation, parse response for key factors
        # For stub, generate based on market type
        factors = []
        
        title_lower = market.title.lower()
        
        if "bitcoin" in title_lower or "btc" in title_lower:
            factors = [
                "Bitcoin price volatility",
                "Crypto market sentiment",
                "Regulatory developments",
                "Institutional adoption trends",
            ]
        elif "election" in title_lower or "president" in title_lower:
            factors = [
                "Polling data trends",
                "Campaign developments",
                "Economic indicators",
                "Media coverage sentiment",
            ]
        else:
            factors = [
                "Recent news developments",
                "Historical patterns",
                "Expert opinions",
                "Market sentiment",
            ]
        
        return factors
    
    def _assess_sentiment(self, response: dict) -> str:
        """
        Assess overall sentiment from response.
        
        Args:
            response: API response
            
        Returns:
            Sentiment string (bullish/bearish/neutral)
        """
        # In real implementation, analyze response content
        # For stub, return neutral
        return "neutral"
    
    def _assess_risk(
        self,
        market: Market,
        signal: Optional[Signal],
        response: dict,
    ) -> RiskLevel:
        """
        Assess risk level based on research.
        
        Args:
            market: Market being researched
            signal: Associated signal
            response: API response
            
        Returns:
            Risk level assessment
        """
        risk_score = 0
        
        # Factor 1: Market volatility (extreme prices = higher risk)
        if market.yes_price < 10 or market.yes_price > 90:
            risk_score += 2
        elif market.yes_price < 20 or market.yes_price > 80:
            risk_score += 1
        
        # Factor 2: Time to close (shorter = higher risk for events)
        if market.close_time:
            hours_to_close = (market.close_time - datetime.now(timezone.utc)).total_seconds() / 3600
            if hours_to_close < 24:
                risk_score += 2
            elif hours_to_close < 72:
                risk_score += 1
        
        # Factor 3: Signal strength (weak signals = higher risk)
        if signal and signal.score < 0.4:
            risk_score += 1
        
        # Factor 4: Low confidence research
        if response.get("confidence", 0.5) < 0.3:
            risk_score += 1
        
        # Map score to risk level
        if risk_score >= 4:
            return RiskLevel.EXTREME
        elif risk_score >= 3:
            return RiskLevel.HIGH
        elif risk_score >= 1:
            return RiskLevel.MEDIUM
        else:
            return RiskLevel.LOW
    
    def get_cached_research(self, ticker: str) -> Optional[ResearchContext]:
        """
        Get cached research for a market.
        
        Args:
            ticker: Market ticker
            
        Returns:
            Cached ResearchContext or None
        """
        for key, context in self._cache.items():
            if key.startswith(ticker):
                return context
        return None
    
    def clear_cache(self) -> int:
        """
        Clear the research cache.
        
        Returns:
            Number of entries cleared
        """
        count = len(self._cache)
        self._cache.clear()
        logger.info(f"Cleared {count} cached research entries")
        return count
