from dataclasses import dataclass
from typing import Callable, Literal

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Criterion:
    code: str
    name: str
    column: str
    kind: Literal["benefit", "cost", "target"]


CRITERIA: tuple[Criterion, ...] = (
    Criterion("C1", "Đóng góp ghi bàn", "ga_per90", "benefit"),
    Criterion("C2", "Mức độ ra sân", "minutes_share", "benefit"),
    Criterion("C3", "Tuổi", "age", "target"),
    Criterion("C4", "Giá trị thị trường", "market_value_in_eur", "cost"),
    Criterion("C5", "Xu hướng giá trị 1 năm", "value_trend_pct", "benefit"),
    Criterion("C6", "Thời hạn hợp đồng còn lại", "contract_years", "cost"),
    Criterion("C7", "Kinh nghiệm quốc tế", "caps", "benefit"),
)
CRITERION_CODES = tuple(c.code for c in CRITERIA)

POSITIONS = {"Attack": "Tiền đạo", "Midfield": "Tiền vệ", "Defender": "Hậu vệ"}
LEAGUES = ("Premier League", "La Liga", "Bundesliga", "Serie A", "Ligue 1")

SAATY_SCALE = tuple([1 / k for k in range(9, 1, -1)] + [1] + list(range(2, 10)))

VALUE_CHANGE_CLIP = (-50.0, 100.0)
STRONG_THRESHOLD = 0.75
WEAK_THRESHOLD = 0.25

DEFAULT_PAIRWISE: dict[str, np.ndarray] = {
    "Attack": np.array([
        [1, 2, 3, 2, 4, 6, 3],
        [1 / 2, 1, 2, 1, 3, 4, 2],
        [1 / 3, 1 / 2, 1, 1, 2, 2, 1],
        [1 / 2, 1, 1, 1, 2, 3, 2],
        [1 / 4, 1 / 3, 1 / 2, 1 / 2, 1, 2, 1],
        [1 / 6, 1 / 4, 1 / 2, 1 / 3, 1 / 2, 1, 1 / 2],
        [1 / 3, 1 / 2, 1, 1 / 2, 1, 2, 1],
    ]),
    "Midfield": np.array([
        [1, 1, 2, 2, 3, 4, 2],
        [1, 1, 2, 2, 3, 4, 2],
        [1 / 2, 1 / 2, 1, 1, 2, 2, 1],
        [1 / 2, 1 / 2, 1, 1, 2, 3, 1],
        [1 / 3, 1 / 3, 1 / 2, 1 / 2, 1, 1, 1 / 2],
        [1 / 4, 1 / 4, 1 / 2, 1 / 3, 1, 1, 1 / 2],
        [1 / 2, 1 / 2, 1, 1, 2, 2, 1],
    ]),
    "Defender": np.array([
        [1, 1 / 5, 1 / 3, 1 / 3, 1, 1, 1 / 3],
        [5, 1, 2, 2, 4, 4, 2],
        [3, 1 / 2, 1, 1, 2, 3, 1],
        [3, 1 / 2, 1, 1, 2, 2, 1],
        [1, 1 / 4, 1 / 2, 1 / 2, 1, 1, 1 / 2],
        [1, 1 / 4, 1 / 3, 1 / 2, 1, 1, 1 / 3],
        [3, 1 / 2, 1, 1, 2, 3, 1],
    ]),
}


@dataclass(frozen=True)
class Request:
    position: str = "Attack"
    sub_positions: tuple[str, ...] = ()
    max_budget_m: float = 50.0
    age_min: float = 18.0
    age_max: float = 32.0
    ideal_age: float = 25.0
    min_minutes: int = 900
    leagues: tuple[str, ...] = ()
    own_club: str | None = None


@dataclass(frozen=True)
class FilterRule:
    label: str
    keep: Callable[[pd.DataFrame, Request], pd.Series]
    # None marks a rule that defines the problem itself (missing price, wrong position, own player), so the
    # relax hint must never propose dropping it.
    relax: str | None = None


def _all_rows(df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=df.index)


FILTER_RULES: tuple[FilterRule, ...] = (
    FilterRule("Có giá trị thị trường", lambda df, r: df["market_value_in_eur"].notna()),
    FilterRule("Vị trí", lambda df, r: df["position"] == r.position),
    FilterRule(
        "Vị trí chi tiết",
        lambda df, r: df["sub_position"].isin(r.sub_positions) if r.sub_positions else _all_rows(df),
        relax="chọn thêm vị trí chi tiết hoặc để trống",
    ),
    FilterRule(
        "Ngân sách", lambda df, r: df["market_value_in_eur"] <= r.max_budget_m * 1e6, relax="tăng ngân sách tối đa"
    ),
    FilterRule("Độ tuổi", lambda df, r: df["age"].between(r.age_min, r.age_max), relax="mở rộng khoảng tuổi"),
    FilterRule("Số phút thi đấu", lambda df, r: df["minutes"] >= r.min_minutes, relax="giảm số phút tối thiểu"),
    FilterRule(
        "Giải đấu",
        lambda df, r: df["league"].isin(r.leagues) if r.leagues else _all_rows(df),
        relax="chọn thêm giải đấu",
    ),
    FilterRule(
        "Không thuộc CLB của bạn",
        lambda df, r: df["current_club_name"] != r.own_club if r.own_club is not None else _all_rows(df),
    ),
)


def apply_filters(players: pd.DataFrame, request: Request) -> tuple[pd.DataFrame, pd.DataFrame]:
    current = players
    rows = []
    for rule in FILTER_RULES:
        before = len(current)
        current = current[rule.keep(current, request)]
        rows.append({"Luật": rule.label, "Còn lại": len(current), "Bị loại": before - len(current)})
    return current, pd.DataFrame(rows, columns=["Luật", "Còn lại", "Bị loại"])


@dataclass(frozen=True)
class Relaxation:
    remaining: int
    rule: FilterRule | None
    recovered: int


def suggest_relaxation(players: pd.DataFrame, request: Request) -> Relaxation:
    # The funnel's biggest remover is almost always "Vị trí" (it drops two whole positions), which is the club's
    # need, not a knob. Asking "how many come back if only this rule is dropped?" points at the real bottleneck.
    # Every rule is row-wise, so the conjunction over the full table equals the sequential funnel.
    masks = [rule.keep(players, request).to_numpy(dtype=bool) for rule in FILTER_RULES]
    remaining = int(np.logical_and.reduce(masks).sum())
    best, best_count = None, remaining
    for i, rule in enumerate(FILTER_RULES):
        if rule.relax is None:
            continue
        count = int(np.logical_and.reduce(masks[:i] + masks[i + 1:]).sum())
        if count > best_count:
            best, best_count = rule, count
    return Relaxation(remaining, best, best_count)


def relax_hint(players: pd.DataFrame, request: Request) -> str:
    s = suggest_relaxation(players, request)
    head = f"Chỉ còn {s.remaining} ứng viên — cần ít nhất 2."
    if s.rule is None:
        return (
            f"{head} Nới lỏng riêng một điều kiện nào cũng không có thêm ứng viên: "
            "hãy nới lỏng nhiều điều kiện cùng lúc hoặc chọn vị trí khác."
        )
    hint = (
        f"{head} Hãy nới lỏng luật «{s.rule.label}» ({s.rule.relax}): "
        f"nếu chỉ bỏ luật này thì có {s.recovered} ứng viên."
    )
    if s.recovered < 2:
        hint += " Cần nới lỏng thêm điều kiện khác."
    return hint


@dataclass(frozen=True)
class InsightRule:
    message: str
    applies: Callable[[pd.Series], bool]


# NaN compares False in every rule below, so missing data never fires an insight.
def _club_changed(row: pd.Series) -> bool:
    return bool(pd.notna(row["club"]) and pd.notna(row["current_club_name"])
                and row["club"] != row["current_club_name"])


INSIGHT_RULES: tuple[InsightRule, ...] = (
    InsightRule("Hết hợp đồng, có thể ký tự do", lambda r: r["contract_years_left"] <= 0),
    InsightRule("Hợp đồng sắp hết: lợi thế khi đàm phán giá", lambda r: 0 < r["contract_years_left"] <= 1),
    InsightRule("Đang lên giá nhanh: nên hành động sớm", lambda r: r["value_change_1y_pct"] >= 30),
    InsightRule(
        "Giá giảm mạnh: kiểm tra nguyên nhân (chấn thương, phong độ)",
        lambda r: r["value_change_1y_pct"] <= -30,
    ),
    InsightRule("Rủi ro giảm phong độ, giá trị bán lại thấp", lambda r: r["age"] >= 31),
    InsightRule("Tiềm năng phát triển, cần thời gian", lambda r: r["age"] <= 21),
    InsightRule("Ít được ra sân ở CLB", lambda r: r["minutes_share"] < 0.5),
    InsightRule("Mới bứt phá mùa này, phong độ cần kiểm chứng thêm", lambda r: r["prev_minutes"] < 900),
    InsightRule("Đã chuyển CLB sau mùa giải 2025/26", _club_changed),
)


@dataclass(frozen=True)
class Explanation:
    strengths: list[str]
    weaknesses: list[str]
    notes: list[str]


def explain(row: pd.Series) -> Explanation:
    strengths = [c.name for c in CRITERIA if row[f"r_{c.code}"] >= STRONG_THRESHOLD]
    weaknesses = [c.name for c in CRITERIA if row[f"r_{c.code}"] <= WEAK_THRESHOLD]
    notes = [rule.message for rule in INSIGHT_RULES if rule.applies(row)]
    if row["imputed"]:
        notes.append(f"Thiếu dữ liệu {row['imputed']}, đã điền giá trị mặc định")
    return Explanation(strengths, weaknesses, notes)
