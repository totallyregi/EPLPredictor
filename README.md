# EPL Match Predictor

A machine learning system for predicting Premier League match outcomes, featuring web scraping, feature engineering, model training, and a web interface.

## How the live app works (2026 rewrite)

- **No manual pipeline needed.** `backend/app/model.py` (`MatchStore`) fetches the last `EPL_SEASONS_TO_FETCH` seasons from Football-Data.org on startup, caches them in memory and on disk, and refreshes every 3 hours. Render's ephemeral disk is fine.
- **Model:** Dixon-Coles adjusted Poisson. Opponent-adjusted attack/defence ratings, 240-day recency half-life, Bayesian shrinkage (promoted teams start from a weaker prior), home advantage estimated from data.
- **Backtest:** walk-forward on the last 100 matches, exposed at `GET /api/model`.
- **Endpoints:** `GET /api/predictions?matchdays=4` (all upcoming predictions + team form + model info in one call), `POST /api/predict`, `GET /api/history?limit=10`, `GET /api/fixtures/week`, `POST /api/admin/refresh-data` (needs `X-Refresh-Token`).
- **Frontend** API routes are `force-dynamic` (previously Next.js froze them at build time) and show a "waking up" state with auto-retry while Render's free instance boots, instead of fabricated fallback numbers.

## FPL Predictor (`/fpl`)

Its own section of the site: My team, Planner (with a squad builder), Players (with comparison, captain picks, and prices and injuries), Fixtures, Mini-leagues and Accuracy.

My team starts from the line-up last picked on FPL and can be edited: swap, captain, bench order, transfers (with the prices paid) and chips left. Edits stay in the browser and clear at each deadline.

- **Projections** (`backend/app/fpl/projections.py`): expected points for each player over the next five gameweeks, built from playing time, goals, assists, clean sheets, saves, defensive actions, bonus and cards. Team goals and clean sheets (`teams.py`) use the match model fitted to 70% xG and 30% goals, averaged with bookmaker odds for upcoming games (`odds.py`, from Football-Data.co.uk). A start model uses recent minutes, ownership and this week's transfers. Injuries, suspensions, ban risk and loan rules come from FPL.
- **Your team** (`team.py`): rebuilds a squad, selling prices, bank, free transfers and chips from a public team ID. FPL hides transfers until the deadline, so the page lets you add ones you've already made.
- **Advice** (`planner.py`, `optimizer.py`, `advice.py`): a solver plans transfers over five gameweeks, including when to save them, then picks captain, bench and chips. A set of chips about to expire is always scheduled before it is lost, and transfers are planned around it. Mini-league mode tilts player values by up to 10% based on what nearby rivals own.
- **Accuracy** (`evaluate.py`): replays the season using only earlier data. Settings were tuned on 2025/26 and checked on 2026/27. Transfer rules, the scaling of promised gains and the confidence figures (`reasons.py`) come from replaying past decisions.
- **Endpoints:** `GET /api/fpl/overview`, `GET /api/fpl/player/{id}`, `GET /api/fpl/accuracy`, `POST /api/fpl/advice`, `POST /api/fpl/squad`.
- **Each summer:** rebuild last season's player totals and match xG with `python -m backend.scripts.fpl_backtest priors --season 2026-27`, and add any newly promoted club to `TEAM_NAMES` in `projections.py`.
- **Tests:** `python -m unittest discover tests`

## Features

- **Football-Data.org Pipeline**: Pull and process 5 years of EPL match data from API
- **Feature Engineering**: Recent form, head-to-head edge, home advantage, and goal differential
- **Prediction API**: FastAPI endpoint with Poisson-based probabilities and expected scoreline
- **Historical API**: FastAPI endpoint serving processed 5-year history table
- **Frontend Bridge**: Next.js API routes proxy to backend for fixtures, predictions, and history

## Project Structure

```
EPLPredictor/
├── backend/
│   ├── app/
│   │   ├── api/routes/      # FastAPI routes (fixtures, predict, history)
│   │   ├── data/            # Football-Data client + processing logic
│   │   ├── config.py        # Env + path settings
│   │   └── main.py          # FastAPI app entrypoint
│   └── scripts/
│       └── fetch_process_epl_data.py
├── frontend/                # Next.js dashboard app
├── src/                     # Legacy model/feature modules (kept for compatibility)
├── data/
│   ├── raw/                 # Raw API payload snapshots
│   └── processed/           # historical_matches.csv, training_matches.csv
├── models/
└── requirements.txt
```

## Installation

1. Clone the repository:
```bash
git clone <repository-url>
cd EPLPredictor
```

2. Create a virtual environment:
```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

3. Install dependencies:
```bash
pip install -r requirements.txt
```

## Environment Variables

Copy `.env.example` to `.env` and fill values:

```bash
cp .env.example .env
```

Required:

- `FOOTBALL_DATA_API_KEY`: API key from Football-Data.org
- `BACKEND_API_URL`: URL the Next.js routes use to reach FastAPI (default `http://localhost:8000`)
- `NEXT_PUBLIC_BASE_URL`: Base URL for frontend app self-calls (default `http://localhost:3000`)

## Usage

### 1) Fetch + Process EPL Data (5 years)

```bash
python -m backend.scripts.fetch_process_epl_data --seasons 5
```

Optional:

```bash
python -m backend.scripts.fetch_process_epl_data --seasons 5 --output-dir data/exports --force-refresh
```

This writes:
- `data/raw/football_data_raw_matches.json`
- `data/processed/historical_matches.csv`
- `data/processed/training_matches.csv`

### 2) Run FastAPI Backend

```bash
uvicorn backend.app.main:app --reload --port 8000
```

Available backend endpoints:
- `GET /health`
- `GET /api/fixtures/week` (live API fixtures from today to season end)
- `GET /api/fixtures/season` (alias)
- `POST /api/predict`
- `GET /api/history?years=5`
- `POST /api/admin/refresh-data` (protected refresh endpoint)

### 3) Run Next.js Frontend

```bash
cd frontend
npm install
npm run dev
```

Frontend API routes:
- `GET /api/fixtures` (proxies to backend fixtures)
- `POST /api/predict` (proxies to backend prediction)
- `GET /api/predictions` (batches fixture predictions)
- `GET /api/history` (proxies to backend history)

### Refresh processed data (manual or scheduled)

Set `REFRESH_API_TOKEN` on backend, then call:

```bash
curl -X POST "https://<your-backend-domain>/api/admin/refresh-data" \
  -H "Content-Type: application/json" \
  -H "x-refresh-token: <your-refresh-token>" \
  -d '{"seasons": 5, "force_refresh": true}'
```

This regenerates:
- `data/processed/historical_matches.csv`
- `data/processed/training_matches.csv`

### Command-Line Interface

#### Scrape Match Data
```bash
python -m src scrape --years 2022 2021 --output data/raw/matches.csv
```

#### Train Model
```bash
python -m src train --data data/raw/matches.csv --output models/model.joblib
```

#### Predict Match
```bash
python -m src predict "Arsenal" "Liverpool" --model models/model.joblib --data data/raw/matches.csv
```

### Python API

```python
from src import scraping, features, model, predict

# Scrape data
matches_df = scraping.scrape_all_seasons([2022, 2021])
scraping.save_matches(matches_df, "data/raw/matches.csv")

# Engineer features
processed_df, X, y = features.prepare_features(matches_df)

# Train model
train_df, test_df = model.split_by_date(processed_df, '2022-01-01')
X_train = X.loc[train_df.index]
y_train = y.loc[train_df.index]
X_test = X.loc[test_df.index]
y_test = y.loc[test_df.index]

trained_model, metrics = model.train_and_evaluate(
    X_train, y_train, X_test, y_test,
    save_path="models/model.joblib"
)

# Make predictions
result = predict.predict_match(
    trained_model, "Arsenal", "Liverpool", processed_df
)
print(f"Predicted: {result['predicted']}")
print(f"Probabilities: Home {result['home_win_prob']:.2%}, "
      f"Draw {result['draw_prob']:.2%}, Away {result['away_win_prob']:.2%}")
```

### Jupyter Notebooks

See `notebooks/scraping.ipynb` and `notebooks/prediction.ipynb` for interactive examples.

## Features Used for Prediction

- **Venue**: Home vs Away (encoded)
- **Opponent**: Opponent team (encoded)
- **Temporal**: Hour of match, day of week
- **Rolling Averages** (3-match window):
  - Goals for/against
  - Shots, shots on target
  - Shot distance
  - Free kicks, penalties

## Model Performance

The default Random Forest model typically achieves:
- Accuracy: ~60-65%
- Precision: ~45-50%
- Recall: ~30-40%

Note: These metrics are for binary classification (win vs not-win). Draw predictions use heuristics.

## Data Sources

Primary source is [Football-Data.org](https://www.football-data.org/) via REST API.

## License

MIT License

## Contributing

Contributions are welcome! Please open an issue or submit a pull request.

