from pathlib import Path

import pandas as pd

from dss.knowledge import CRITERIA, VALUE_CHANGE_CLIP

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "data/processed/players_big5.csv"

_RAW_SOURCE = "Transfermarkt (Kaggle davidcariboo/player-scores)"

# (cột, ý nghĩa, nguồn); nguồn None nghĩa là cột gốc của CSV.
_CATALOG = (
    ("goals_per90", "Bàn thắng mỗi 90 phút (giải VĐQG 2025/26)", None),
    ("assists_per90", "Kiến tạo mỗi 90 phút (giải VĐQG 2025/26)", None),
    ("ga_per90", "Bàn thắng + kiến tạo mỗi 90 phút", "Tính từ goals_per90 + assists_per90"),
    ("cards_per90", "Thẻ phạt mỗi 90 phút, thẻ đỏ tính bằng 2 thẻ vàng",
     "Tính từ yellow_cards, red_cards, minutes"),
    ("minutes", "Tổng số phút thi đấu mùa 2025/26", None),
    ("minutes_share", "Tỷ lệ số phút thi đấu của cầu thủ trong mùa", None),
    ("prev_minutes", "Số phút thi đấu mùa 2024/25", None),
    ("apps_2y", "Số trận đã chơi trong 2 mùa 2024/25 và 2025/26", "Tính từ apps + prev_apps"),
    ("age", "Tuổi tính đến 01/07/2026", None),
    ("height_in_cm", "Chiều cao (cm, gốc)", None),
    ("height", "Chiều cao (cm), thiếu thì thay bằng trung vị", "Tính từ height_in_cm"),
    ("foot", "Chân thuận (left, right, both); thiếu thì coi là không khớp yêu cầu", None),
    ("market_value_in_eur", "Giá trị thị trường hiện tại, đơn vị euro", None),
    ("value_change_1y_pct", "Phần trăm thay đổi giá trị thị trường sau 1 năm (gốc)", None),
    ("value_trend_pct", "Xu hướng giá trị 1 năm, chặn trong [-50, 100], thiếu thì bằng 0",
     "Tính từ value_change_1y_pct"),
    ("contract_years_left", "Số năm hợp đồng còn lại (gốc)", None),
    ("contract_years", "Số năm hợp đồng còn lại, thiếu thì thay bằng trung vị", "Tính từ contract_years_left"),
    ("international_caps", "Số trận khoác áo đội tuyển quốc gia (gốc)", None),
    ("caps", "Số trận khoác áo đội tuyển quốc gia, thiếu thì bằng 0", "Tính từ international_caps"),
    ("position", "Vị trí thi đấu chính (Attack, Midfield, Defender)", None),
    ("sub_position", "Vị trí chi tiết", None),
    ("league", "Giải đấu mà cầu thủ thi đấu mùa 2025/26", None),
    ("club", "Câu lạc bộ cầu thủ chơi nhiều phút nhất mùa 2025/26", None),
    ("current_club_name", "Câu lạc bộ hiện tại (tháng 7/2026)", None),
    ("imputed", "Các trường bị thiếu đã được điền giá trị thay thế",
     "Tính từ contract_years_left, value_change_1y_pct, international_caps, height_in_cm"),
)


def load_players(path: Path = DATA_PATH) -> pd.DataFrame:
    df = pd.read_csv(path).set_index("player_id")
    df["ga_per90"] = df["goals_per90"] + df["assists_per90"]
    df["value_trend_pct"] = df["value_change_1y_pct"].clip(*VALUE_CHANGE_CLIP).fillna(0)
    df["contract_years"] = df["contract_years_left"].fillna(df["contract_years_left"].median())
    df["caps"] = df["international_caps"].fillna(0)
    df["cards_per90"] = (df["yellow_cards"] + 2 * df["red_cards"]) * 90 / df["minutes"]
    df["apps_2y"] = df["apps"] + df["prev_apps"]
    df["height"] = df["height_in_cm"].fillna(df["height_in_cm"].median())

    # str luôn luôn (không NaN) vì explain() kiểm tra truthiness trực tiếp.
    labels = (
        (df["contract_years_left"].isna(), "hợp đồng"),
        (df["value_change_1y_pct"].isna(), "biến động giá"),
        (df["international_caps"].isna(), "số trận quốc tế"),
        (df["height_in_cm"].isna(), "chiều cao"),
    )
    df["imputed"] = [
        "; ".join(label for (mask, label) in labels if mask.iloc[i])
        for i in range(len(df))
    ]
    return df


def data_catalog(players: pd.DataFrame) -> pd.DataFrame:
    used = {c.column for c in CRITERIA}
    rows = []
    for column, meaning, source in _CATALOG:
        if column not in players.columns:
            continue
        rows.append({
            "Cột": column,
            "Ý nghĩa": meaning,
            "Nguồn": source or _RAW_SOURCE,
            "Số giá trị thiếu": int(players[column].isna().sum()),
        })
    missing = used - {r["Cột"] for r in rows}
    assert not missing, f"catalog thiếu cột tiêu chí: {missing}"
    return pd.DataFrame(rows, columns=["Cột", "Ý nghĩa", "Nguồn", "Số giá trị thiếu"])
