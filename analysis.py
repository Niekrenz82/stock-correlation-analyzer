"""Correlation, risk and theme analysis for a list of stock tickers.

Price data comes from Yahoo Finance via the free `yfinance` library (no API key).
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

import numpy as np
import pandas as pd
import yfinance as yf

log = logging.getLogger(__name__)

TRADING_DAYS = 252
VALID_PERIODS = {"6mo", "1y", "2y", "3y", "5y"}

# --------------------------------------------------------------------------
# Themes: each has an ETF proxy used to measure how it moves vs. the portfolio
# --------------------------------------------------------------------------
THEMES: dict[str, dict] = {
    "Technology": {"etf": "XLK", "examples": ["MSFT", "AAPL", "ORCL", "CRM"]},
    "Communication Services": {"etf": "XLC", "examples": ["GOOGL", "META", "NFLX", "DIS"]},
    "Consumer Discretionary": {"etf": "XLY", "examples": ["AMZN", "HD", "MCD", "NKE"]},
    "Consumer Staples": {"etf": "XLP", "examples": ["PG", "KO", "COST", "WMT"]},
    "Healthcare": {"etf": "XLV", "examples": ["JNJ", "UNH", "LLY", "ABBV"]},
    "Financials": {"etf": "XLF", "examples": ["JPM", "BRK-B", "V", "GS"]},
    "Industrials": {"etf": "XLI", "examples": ["CAT", "GE", "UNP", "HON"]},
    "Energy": {"etf": "XLE", "examples": ["XOM", "CVX", "COP", "SLB"]},
    "Utilities": {"etf": "XLU", "examples": ["NEE", "DUK", "SO", "D"]},
    "Real Estate": {"etf": "XLRE", "examples": ["PLD", "AMT", "O", "SPG"]},
    "Materials": {"etf": "XLB", "examples": ["LIN", "FCX", "NEM", "SHW"]},
    "Gold & Precious Metals": {"etf": "GLD", "examples": ["GLD", "NEM", "GOLD", "WPM"]},
    "Long-term Treasuries": {"etf": "TLT", "examples": ["TLT", "IEF", "GOVT"]},
    "Emerging Markets": {"etf": "EEM", "examples": ["EEM", "TSM", "BABA", "INFY"]},
    "International Developed": {"etf": "EFA", "examples": ["EFA", "ASML", "NVO", "TM"]},
    "Small Caps": {"etf": "IWM", "examples": ["IWM", "VB", "IJR"]},
    "Commodities": {"etf": "DBC", "examples": ["DBC", "PDBC", "USO"]},
}

# yfinance sector names -> our theme names
SECTOR_TO_THEME = {
    "Technology": "Technology",
    "Communication Services": "Communication Services",
    "Consumer Cyclical": "Consumer Discretionary",
    "Consumer Defensive": "Consumer Staples",
    "Healthcare": "Healthcare",
    "Financial Services": "Financials",
    "Industrials": "Industrials",
    "Energy": "Energy",
    "Utilities": "Utilities",
    "Real Estate": "Real Estate",
    "Basic Materials": "Materials",
}

# Offline fallback for popular tickers, used if Yahoo's profile lookup fails or is rate limited.
FALLBACK_PROFILES = {
    "AAPL": ("Technology", "Consumer Electronics"), "MSFT": ("Technology", "Software"),
    "NVDA": ("Technology", "Semiconductors"), "AMD": ("Technology", "Semiconductors"),
    "AVGO": ("Technology", "Semiconductors"), "INTC": ("Technology", "Semiconductors"),
    "TSM": ("Technology", "Semiconductors"), "QCOM": ("Technology", "Semiconductors"),
    "ORCL": ("Technology", "Software"), "CRM": ("Technology", "Software"),
    "ADBE": ("Technology", "Software"), "PLTR": ("Technology", "Software"),
    "GOOGL": ("Communication Services", "Internet Content"), "GOOG": ("Communication Services", "Internet Content"),
    "META": ("Communication Services", "Internet Content"), "NFLX": ("Communication Services", "Entertainment"),
    "DIS": ("Communication Services", "Entertainment"), "AMZN": ("Consumer Cyclical", "Internet Retail"),
    "TSLA": ("Consumer Cyclical", "Auto Manufacturers"), "HD": ("Consumer Cyclical", "Home Improvement"),
    "MCD": ("Consumer Cyclical", "Restaurants"), "NKE": ("Consumer Cyclical", "Footwear"),
    "SBUX": ("Consumer Cyclical", "Restaurants"), "PG": ("Consumer Defensive", "Household Products"),
    "KO": ("Consumer Defensive", "Beverages"), "PEP": ("Consumer Defensive", "Beverages"),
    "COST": ("Consumer Defensive", "Discount Stores"), "WMT": ("Consumer Defensive", "Discount Stores"),
    "JNJ": ("Healthcare", "Drug Manufacturers"), "UNH": ("Healthcare", "Healthcare Plans"),
    "LLY": ("Healthcare", "Drug Manufacturers"), "PFE": ("Healthcare", "Drug Manufacturers"),
    "ABBV": ("Healthcare", "Drug Manufacturers"), "MRK": ("Healthcare", "Drug Manufacturers"),
    "JPM": ("Financial Services", "Banks"), "BAC": ("Financial Services", "Banks"),
    "GS": ("Financial Services", "Capital Markets"), "MS": ("Financial Services", "Capital Markets"),
    "V": ("Financial Services", "Credit Services"), "MA": ("Financial Services", "Credit Services"),
    "BRK-B": ("Financial Services", "Insurance"), "CAT": ("Industrials", "Farm & Heavy Machinery"),
    "GE": ("Industrials", "Aerospace & Defense"), "BA": ("Industrials", "Aerospace & Defense"),
    "UNP": ("Industrials", "Railroads"), "HON": ("Industrials", "Conglomerates"),
    "XOM": ("Energy", "Oil & Gas"), "CVX": ("Energy", "Oil & Gas"), "COP": ("Energy", "Oil & Gas"),
    "NEE": ("Utilities", "Utilities"), "DUK": ("Utilities", "Utilities"),
    "PLD": ("Real Estate", "REITs"), "AMT": ("Real Estate", "REITs"), "O": ("Real Estate", "REITs"),
    "LIN": ("Basic Materials", "Specialty Chemicals"), "FCX": ("Basic Materials", "Copper"),
    "NEM": ("Basic Materials", "Gold"),
}
# Non-sector ETFs map straight to a theme
ETF_THEMES = {
    "GLD": "Gold & Precious Metals", "IAU": "Gold & Precious Metals", "SLV": "Gold & Precious Metals",
    "TLT": "Long-term Treasuries", "IEF": "Long-term Treasuries", "BND": "Long-term Treasuries",
    "EEM": "Emerging Markets", "VWO": "Emerging Markets", "EFA": "International Developed",
    "VEA": "International Developed", "IWM": "Small Caps", "DBC": "Commodities",
    "XLK": "Technology", "XLC": "Communication Services", "XLY": "Consumer Discretionary",
    "XLP": "Consumer Staples", "XLV": "Healthcare", "XLF": "Financials", "XLI": "Industrials",
    "XLE": "Energy", "XLU": "Utilities", "XLRE": "Real Estate", "XLB": "Materials",
}


class AnalysisError(ValueError):
    """Raised for user-facing problems (bad tickers, not enough data)."""


# --------------------------------------------------------------------------
# Data fetching
# --------------------------------------------------------------------------
def fetch_prices(tickers: list[str], period: str) -> pd.DataFrame:
    """Daily adjusted close prices, one column per ticker, in a single batched request."""
    data = yf.download(
        tickers, period=period, interval="1d", auto_adjust=True,
        progress=False, threads=True, group_by="column",
    )
    if data is None or data.empty:
        return pd.DataFrame()
    close = data["Close"] if isinstance(data.columns, pd.MultiIndex) else data[["Close"]]
    if not isinstance(close, pd.DataFrame):
        close = close.to_frame()
    if close.shape[1] == 1 and len(tickers) == 1:
        close.columns = tickers
    return close


@lru_cache(maxsize=512)
def get_profile(ticker: str) -> tuple[str, str, str]:
    """(name, theme, industry) for a ticker. Cached for the life of the server."""
    if ticker in ETF_THEMES:
        return ticker, ETF_THEMES[ticker], "ETF"
    name, sector, industry = ticker, None, None
    try:
        info = yf.Ticker(ticker).info or {}
        name = info.get("shortName") or info.get("longName") or ticker
        sector, industry = info.get("sector"), info.get("industry")
        if not sector and info.get("quoteType") == "ETF":
            return name, "Diversified / ETF", "ETF"
    except Exception as exc:  # network errors, rate limits
        log.warning("profile lookup failed for %s: %s", ticker, exc)
    if not sector and ticker in FALLBACK_PROFILES:
        sector, industry = FALLBACK_PROFILES[ticker]
    theme = SECTOR_TO_THEME.get(sector or "", "Other / Unknown")
    return name, theme, industry or "Unknown"


# --------------------------------------------------------------------------
# Analysis
# --------------------------------------------------------------------------
def avg_pairwise(corr: pd.DataFrame) -> float:
    vals = corr.values[np.triu_indices_from(corr.values, k=1)]
    return float(np.nanmean(vals)) if vals.size else float("nan")


def risk_level(avg_corr: float) -> dict:
    if avg_corr >= 0.6:
        return {"level": "High", "color": "#e5484d",
                "text": "Holdings move closely together; diversification benefit is limited and drawdowns will tend to hit everything at once."}
    if avg_corr >= 0.3:
        return {"level": "Moderate", "color": "#f5a524",
                "text": "Some diversification, but a shared market or sector factor drives much of the portfolio."}
    return {"level": "Low", "color": "#30a46c",
            "text": "Holdings move fairly independently, so the portfolio is well diversified on a correlation basis."}


def analyze(raw_tickers: list[str], period: str = "1y") -> dict:
    tickers = list(dict.fromkeys(t.strip().upper().replace(".", "-") for t in raw_tickers if t.strip()))
    if len(tickers) < 2:
        raise AnalysisError("Enter at least two ticker symbols.")
    if len(tickers) > 50:
        raise AnalysisError("Please use 50 tickers or fewer.")
    if period not in VALID_PERIODS:
        period = "1y"

    proxies = [THEMES[t]["etf"] for t in THEMES]
    prices = fetch_prices(sorted(set(tickers) | set(proxies)), period)
    if prices.empty:
        raise AnalysisError("Could not download price data. Check your internet connection and try again.")

    # Validate user tickers: need real price history
    min_obs = 40
    valid, invalid = [], []
    for t in tickers:
        if t in prices.columns and prices[t].count() >= min_obs:
            valid.append(t)
        else:
            invalid.append(t)
    if len(valid) < 2:
        raise AnalysisError(f"Need at least two tickers with price history. Not found / too little data: {', '.join(invalid)}")

    port_prices = prices[valid].dropna(how="all").ffill(limit=3).dropna()
    returns = port_prices.pct_change().dropna()
    if len(returns) < min_obs:
        raise AnalysisError("Too few overlapping trading days between these tickers. Try a longer period or remove recently listed stocks.")

    # Profiles (parallel network calls, cached)
    with ThreadPoolExecutor(max_workers=8) as pool:
        profiles = dict(zip(valid, pool.map(get_profile, valid)))

    # Order the matrix by theme so related stocks sit next to each other
    valid.sort(key=lambda t: (profiles[t][1], t))
    returns = returns[valid]
    corr = returns.corr()
    avg_corr = avg_pairwise(corr)

    # Equal-weight portfolio statistics
    weights = np.full(len(valid), 1 / len(valid))
    vols = returns.std() * np.sqrt(TRADING_DAYS)
    port_ret = returns.mean(axis=1)
    port_vol = float(port_ret.std() * np.sqrt(TRADING_DAYS))
    div_ratio = float((weights @ vols.values) / port_vol) if port_vol > 0 else float("nan")
    cum = (1 + port_ret).cumprod()
    max_dd = float((cum / cum.cummax() - 1).min())
    total_return = float(cum.iloc[-1] - 1)

    # Pairs
    pairs = []
    for i in range(len(valid)):
        for j in range(i + 1, len(valid)):
            pairs.append({"a": valid[i], "b": valid[j], "corr": round(float(corr.iat[i, j]), 3)})
    pairs.sort(key=lambda p: p["corr"], reverse=True)

    # Per-stock stats
    stocks = []
    for t in valid:
        others = corr.loc[t].drop(t)
        name, theme, industry = profiles[t]
        stocks.append({
            "ticker": t, "name": name, "theme": theme, "industry": industry,
            "avg_corr": round(float(others.mean()), 3),
            "volatility": round(float(vols[t]), 3),
            "return": round(float(port_prices[t].iloc[-1] / port_prices[t].iloc[0] - 1), 3),
        })

    # Themes held
    theme_counts: dict[str, list[str]] = {}
    for s in stocks:
        theme_counts.setdefault(s["theme"], []).append(s["ticker"])
    held_themes = sorted(
        ({"theme": k, "tickers": v, "share": round(len(v) / len(valid), 3)} for k, v in theme_counts.items()),
        key=lambda x: -x["share"],
    )

    # Within-theme vs cross-theme correlation (are the themes real clusters?)
    within, across = [], []
    for p in pairs:
        (within if profiles[p["a"]][1] == profiles[p["b"]][1] else across).append(p["corr"])

    suggestions = suggest_themes(prices, returns, port_ret, set(theme_counts), avg_corr)

    return {
        "period": period,
        "start": str(returns.index[0].date()),
        "end": str(returns.index[-1].date()),
        "observations": int(len(returns)),
        "tickers": valid,
        "invalid": invalid,
        "matrix": [[round(float(x), 3) for x in row] for row in corr.values],
        "avg_corr": round(avg_corr, 3),
        "risk": risk_level(avg_corr),
        "portfolio": {
            "volatility": round(port_vol, 3),
            "avg_stock_volatility": round(float(weights @ vols.values), 3),
            "diversification_ratio": round(div_ratio, 2),
            "effective_bets": round(div_ratio ** 2, 1),
            "max_drawdown": round(max_dd, 3),
            "total_return": round(total_return, 3),
        },
        "stocks": stocks,
        "top_pairs": pairs[:5],
        "bottom_pairs": pairs[::-1][:5],
        "redundant_pairs": [p for p in pairs if p["corr"] >= 0.8],
        "themes": held_themes,
        "within_theme_corr": round(float(np.mean(within)), 3) if within else None,
        "cross_theme_corr": round(float(np.mean(across)), 3) if across else None,
        "suggestions": suggestions,
    }


def suggest_themes(prices, returns, port_ret, held, avg_corr, top_n=6) -> list[dict]:
    """Rank themes the portfolio lacks by how little their ETF proxy correlates with it."""
    out = []
    for theme, meta in THEMES.items():
        etf = meta["etf"]
        if theme in held or etf not in prices.columns:
            continue
        etf_ret = prices[etf].pct_change()
        joined = pd.concat([port_ret.rename("p"), etf_ret.rename("e"), returns], axis=1, join="inner").dropna()
        if len(joined) < 40:
            continue
        corr_to_port = float(joined["p"].corr(joined["e"]))
        # What would the average pairwise correlation become if this ETF were added as one more holding?
        new_corr = avg_pairwise(joined.drop(columns="p").corr())
        out.append({
            "theme": theme, "etf": etf, "examples": meta["examples"],
            "corr_to_portfolio": round(corr_to_port, 3),
            "new_avg_corr": round(new_corr, 3),
            "avg_corr_change": round(new_corr - avg_corr, 3),
        })
    out.sort(key=lambda s: s["corr_to_portfolio"])
    return out[:top_n]
