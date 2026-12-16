"""Build the player table for the transfer DSS from the raw Transfermarkt CSVs.

One row per player who played in a big-5 league in SEASON (Transfermarkt season = start year,
so 2025 = 2025/26). Output: data/processed/players_big5.csv
"""

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW, OUT = ROOT / "data/raw", ROOT / "data/processed"
LEAGUES = {"GB1": "Premier League", "ES1": "La Liga", "L1": "Bundesliga", "IT1": "Serie A", "FR1": "Ligue 1"}
SEASON = 2025
REF_DATE = pd.Timestamp(f"{SEASON + 1}-07-01")  # start of the next transfer window


def season_stats(apps: pd.DataFrame, season: int, prefix: str) -> pd.DataFrame:
    s = apps[apps.season == season]
    agg = s.groupby("player_id").agg(
        apps=("game_id", "count"),
        minutes=("minutes_played", "sum"),
        goals=("goals", "sum"),
        assists=("assists", "sum"),
        yellow_cards=("yellow_cards", "sum"),
        red_cards=("red_cards", "sum"),
    )
    # League = the big-5 league where the player played most minutes; club likewise.
    main = s.sort_values("minutes_played").groupby(["player_id", "competition_id", "player_club_id"]).minutes_played.sum()
    main = main.reset_index().sort_values("minutes_played").groupby("player_id").last()
    agg["league_id"] = main.competition_id
    agg["club_id"] = main.player_club_id
    return agg.add_prefix(prefix)


def build() -> pd.DataFrame:
    games = pd.read_csv(RAW / "games.csv", usecols=["game_id", "season", "competition_id"])
    games = games[games.competition_id.isin(LEAGUES)]
    apps = pd.read_csv(RAW / "appearances.csv").merge(games[["game_id", "season"]], on="game_id")

    cur = season_stats(apps, SEASON, "")
    prev = season_stats(apps, SEASON - 1, "prev_")[["prev_apps", "prev_minutes", "prev_goals", "prev_assists"]]

    players = pd.read_csv(
        RAW / "players.csv",
        parse_dates=["date_of_birth", "contract_expiration_date"],
        usecols=[
            "player_id", "name", "date_of_birth", "country_of_citizenship", "position", "sub_position", "foot",
            "height_in_cm", "contract_expiration_date", "current_club_name", "current_club_domestic_competition_id",
            "market_value_in_eur", "highest_market_value_in_eur", "international_caps",
        ],
    ).set_index("player_id")

    # Market value one year before REF_DATE, to measure the trend.
    vals = pd.read_csv(RAW / "player_valuations.csv", usecols=["player_id", "date", "market_value_in_eur"], parse_dates=["date"])
    vals = vals[vals.date <= REF_DATE - pd.DateOffset(years=1)].sort_values("date").groupby("player_id").last()

    clubs = pd.read_csv(RAW / "clubs.csv", usecols=["club_id", "name"]).set_index("club_id").name

    df = cur.join(prev).join(players, how="inner").join(vals.market_value_in_eur.rename("market_value_1y_ago_eur"))
    df["league"] = df.league_id.map(LEAGUES)
    df["club"] = df.club_id.map(clubs)
    df["age"] = ((REF_DATE - df.date_of_birth).dt.days / 365.25).round(1)
    df["contract_years_left"] = ((df.contract_expiration_date - REF_DATE).dt.days / 365.25).round(1)
    df["matches_in_league"] = df.league_id.map({"L1": 34, "FR1": 34}).fillna(38)
    df["minutes_share"] = (df.minutes / (df.matches_in_league * 90)).round(3)
    per90 = df.minutes.where(df.minutes > 0) / 90
    df["goals_per90"] = (df.goals / per90).round(3)
    df["assists_per90"] = (df.assists / per90).round(3)
    df["value_change_1y_pct"] = ((df.market_value_in_eur / df.market_value_1y_ago_eur - 1) * 100).round(1)
    df[["prev_apps", "prev_minutes", "prev_goals", "prev_assists"]] = (
        df[["prev_apps", "prev_minutes", "prev_goals", "prev_assists"]].fillna(0).astype(int)
    )

    cols = [
        "name", "age", "date_of_birth", "country_of_citizenship", "position", "sub_position", "foot", "height_in_cm",
        "league", "club", "current_club_name", "current_club_domestic_competition_id",
        "contract_expiration_date", "contract_years_left",
        "market_value_in_eur", "market_value_1y_ago_eur", "value_change_1y_pct", "highest_market_value_in_eur",
        "international_caps",
        "apps", "minutes", "minutes_share", "goals", "assists", "goals_per90", "assists_per90",
        "yellow_cards", "red_cards",
        "prev_apps", "prev_minutes", "prev_goals", "prev_assists",
    ]
    return df[cols].sort_values("market_value_in_eur", ascending=False)


if __name__ == "__main__":
    df = build()
    assert df.index.is_unique and df.league.notna().all()
    assert set(df.league) == set(LEAGUES.values())
    assert (df.minutes_share <= 1.2).all(), "minutes share above 100%: check league match counts"
    OUT.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT / "players_big5.csv", index_label="player_id")
    print(f"{len(df)} players -> {OUT / 'players_big5.csv'}")
    print(df.league.value_counts().to_string())
