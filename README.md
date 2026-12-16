# Transfer DSS

Rule-based decision support system for choosing transfer targets in Europe's big-5 leagues.

## Data

The source is the Transfermarkt dataset on Kaggle, [davidcariboo/player-scores](https://www.kaggle.com/datasets/davidcariboo/player-scores) (CC0).
It is current to 6 July 2026, so the latest full season is 2025/26.

```bash
./scripts/download.sh                       # raw CSVs -> data/raw (needs kaggle CLI + credentials, ~305 MB)
uv run python scripts/build_dataset.py      # -> data/processed/players_big5.csv
```

`data/processed/players_big5.csv` has one row per player who played at least one minute in the Premier League, La Liga, Bundesliga, Serie A or Ligue 1 in 2025/26.

| Column group | Columns |
|---|---|
| Profile | `name`, `age` (on 2026-07-01), `country_of_citizenship`, `position`, `sub_position`, `foot`, `height_in_cm`, `international_caps` |
| Club | `league`, `club` (where the player played most league minutes in 2025/26), `current_club_name` (as of July 2026) |
| Contract | `contract_expiration_date`, `contract_years_left` |
| Value | `market_value_in_eur`, `market_value_1y_ago_eur`, `value_change_1y_pct`, `highest_market_value_in_eur` |
| League stats 2025/26 | `apps`, `minutes`, `minutes_share` (share of all league minutes), `goals`, `assists`, `goals_per90`, `assists_per90`, `yellow_cards`, `red_cards` |
| League stats 2024/25 | `prev_apps`, `prev_minutes`, `prev_goals`, `prev_assists` |

Known limits: league matches only (no cups or Europe), no goalkeeper stats such as clean sheets, and about 11% of players have no contract date.
