import numpy as np
import pytest

from dss.data import data_catalog, load_players
from dss.knowledge import CRITERIA


@pytest.fixture(scope="module")
def players():
    return load_players()


def test_shape(players):
    assert len(players) == 2684 and players.index.name == "player_id" and players.index.is_unique


def test_imputed_counts(players):
    assert players.imputed.str.contains("hợp đồng").sum() == 290
    assert players.imputed.str.contains("biến động giá").sum() == 213
    assert players.imputed.str.contains("số trận quốc tế").sum() == 332
    assert players.imputed.str.contains("chiều cao").sum() == 36


def test_imputed_is_always_str(players):
    assert players.imputed.map(type).eq(str).all()


def test_raw_columns_unmodified(players):
    assert players.contract_years_left.isna().sum() == 290
    assert players.value_change_1y_pct.isna().sum() == 213


def test_criteria_columns_complete(players):
    for c in CRITERIA:
        # Missing foot stays missing on purpose: an unknown foot must not count as a match.
        expected_nan = {"market_value_in_eur": 121, "foot": 33}.get(c.column, 0)
        assert players[c.column].isna().sum() == expected_nan, c.code


def test_value_trend_clipped(players):
    assert players.value_trend_pct.between(-50, 100).all() and players.value_trend_pct.max() == 100


def test_ga_per90(players):
    assert np.allclose(players.ga_per90, players.goals_per90 + players.assists_per90)


def test_catalog_covers_criteria(players):
    cat = data_catalog(players)
    assert list(cat.columns) == ["Cột", "Ý nghĩa", "Nguồn", "Số giá trị thiếu"]
    assert {c.column for c in CRITERIA} <= set(cat["Cột"])


def test_cards_per90_counts_red_as_two_yellows(players):
    expected = (players.yellow_cards + 2 * players.red_cards) * 90 / players.minutes
    assert np.allclose(players.cards_per90, expected)


def test_apps_2y(players):
    assert (players.apps_2y == players.apps + players.prev_apps).all()


def test_height_filled_with_median(players):
    assert players.height.notna().all()
    filled = players.height_in_cm.isna()
    assert (players.loc[filled, "height"] == players.height_in_cm.median()).all()
