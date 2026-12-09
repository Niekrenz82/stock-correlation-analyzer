# Stock Correlation Analyzer

A small local website that takes a list of stock tickers and shows:

- **Correlation matrix** of daily returns (heatmap, grouped by theme)
- **Average pairwise correlation** of the whole portfolio, with a Low / Moderate / High risk rating
- **Risk stats** for an equal-weight portfolio: volatility, diversification ratio, effective number of independent bets, max drawdown, period return
- **Most and least correlated pairs**, plus a flag for near-redundant pairs (ρ ≥ 0.80)
- **Main themes** in the portfolio (sector/industry from Yahoo Finance)
- **Diversification suggestions**: themes you don't hold, ranked by how little their ETF proxy (XLE, XLU, GLD, TLT, EEM, …) actually correlated with *your* portfolio over the same window, and how much adding it would lower your average correlation

Price data comes from Yahoo Finance through the free [`yfinance`](https://github.com/ranaroussi/yfinance) library. **No API key or account needed.**

## Requirements

- Python 3.10 or newer ([python.org/downloads](https://www.python.org/downloads/)). On Windows, tick "Add Python to PATH" during install.
- Git
- An internet connection (to download price history)

## Run it locally

### 1. Clone the repo

```bash
git clone https://github.com/Niekrenz82/stock-correlation-analyzer.git
cd stock-correlation-analyzer
```

### 2. Create a virtual environment and install dependencies

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

**Windows (PowerShell)**

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

If PowerShell blocks the activate script, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, or use Command Prompt and run `.venv\Scripts\activate.bat` instead.

### 3. Start the server

```bash
python app.py
```

### 4. Open the site

Go to **http://127.0.0.1:5000** in your browser, type tickers separated by commas or spaces (e.g. `AAPL, MSFT, NVDA, JPM, XOM, KO`), pick a history window and click **Analyze**.

Stop the server with `Ctrl+C`. Next time you only need to activate the virtual environment (step 2, the `activate` line) and run `python app.py`.

## How to read the results

| Metric | Meaning |
| --- | --- |
| Avg correlation | Mean correlation over every pair of holdings. Below 0.3 is well diversified, 0.3 to 0.6 is moderate, above 0.6 means the holdings mostly move as one. |
| Diversification ratio | Weighted average stock volatility ÷ portfolio volatility. 1.0 means no diversification benefit; higher is better. |
| Effective # of bets | Diversification ratio squared: roughly how many independent positions the portfolio behaves like. |
| Correlation with your portfolio (suggestions) | How the theme's ETF moved with your equal-weight portfolio. Near 0 or negative is a strong diversifier. |

Tickers use Yahoo Finance symbols: `BRK-B` (or `BRK.B`), non-US listings with their suffix such as `NOVO-B.CO` or `7203.T`. ETFs work too.

## Project layout

```
app.py            Flask server: serves the page and the /api/analyze endpoint
analysis.py       Data download, correlation, risk stats, themes and suggestions
static/index.html Front end (plain HTML/CSS/JS, no build step)
requirements.txt  Python dependencies
```

## API

```
POST /api/analyze
{"tickers": "AAPL, MSFT, JPM", "period": "1y"}   # period: 6mo, 1y, 2y, 3y, 5y
```

Returns JSON with the matrix, stats, themes and suggestions.

## Troubleshooting

- **"Could not download price data"**: check your internet connection. Yahoo occasionally rate-limits; wait a minute and retry, or run `pip install -U yfinance`.
- **A ticker is skipped**: it isn't a valid Yahoo symbol or has fewer than ~40 trading days of history in the chosen window.
- **Port 5000 already in use** (common on macOS because of AirPlay Receiver): change `port=5000` at the bottom of `app.py` to e.g. `5050` and open that port instead.

Not investment advice. Correlations are historical and change over time, especially in market crashes when they tend to rise.
