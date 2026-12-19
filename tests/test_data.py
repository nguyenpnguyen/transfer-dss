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


def test_imputed_is_always_str(players):
    assert players.imputed.map(type).eq(str).all()


def test_raw_columns_unmodified(players):
    assert players.contract_years_left.isna().sum() == 290
    assert players.value_change_1y_pct.isna().sum() == 213


def test_criteria_columns_complete(players):
    for c in CRITERIA:
        expected_nan = 121 if c.column == "market_value_in_eur" else 0
        assert players[c.column].isna().sum() == expected_nan, c.code


def test_value_trend_clipped(players):
    assert players.value_trend_pct.between(-50, 100).all() and players.value_trend_pct.max() == 100


def test_ga_per90(players):
    assert np.allclose(players.ga_per90, players.goals_per90 + players.assists_per90)


def test_catalog_covers_criteria(players):
    cat = data_catalog(players)
    assert list(cat.columns) == ["Cột", "Ý nghĩa", "Nguồn", "Số giá trị thiếu"]
    assert {c.column for c in CRITERIA} <= set(cat["Cột"])
