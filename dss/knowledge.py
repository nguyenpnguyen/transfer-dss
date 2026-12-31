from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Callable, Literal

import numpy as np
import pandas as pd

POSITIONS = {"Attack": "Tiền đạo", "Midfield": "Tiền vệ", "Defender": "Hậu vệ"}
LEAGUES = ("Premier League", "La Liga", "Bundesliga", "Serie A", "Ligue 1")
FEET = {"left": "Trái", "right": "Phải"}

SAATY_SCALE = tuple([1 / k for k in range(9, 1, -1)] + [1] + list(range(2, 10)))


def nearest_saaty(value: float) -> float:
    return min(SAATY_SCALE, key=lambda s: abs(np.log(s / value)))

VALUE_CHANGE_CLIP = (-50.0, 100.0)
STRONG_THRESHOLD = 0.75
WEAK_THRESHOLD = 0.25
# Per-90 numbers from a handful of minutes are noise, so this is a data-quality floor, not a preference.
MIN_MINUTES = 450


@dataclass(frozen=True)
class Request:
    position: str = "Attack"
    budget_m: float = 40.0
    own_club: str | None = None
    sub_positions: tuple[str, ...] = ()
    foot: str | None = None
    height: float | None = None
    cap_budget: bool = False
    age_range: tuple[float, float] | None = None
    leagues: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        if not self.budget_m > 0:
            raise ValueError("Ngân sách phải lớn hơn 0")

    @property
    def has_profile(self) -> bool:
        return bool(self.sub_positions) or self.foot is not None or self.height is not None


@dataclass(frozen=True)
class Goal:
    code: str
    name: str
    description: str


GOALS: tuple[Goal, ...] = (
    Goal("M1", "Hiệu quả ngay", "Cần người đá chính được ngay mùa tới"),
    Goal("M2", "Đầu tư dài hạn", "Cầu thủ trẻ, đang lên giá, bán lại được"),
    Goal("M3", "Tiết kiệm chi phí", "Chi phí thấp so với ngân sách, dễ đàm phán"),
    Goal("M4", "Kinh nghiệm", "Bản lĩnh, nhiều trận đã chơi"),
    Goal("M5", "Đúng hồ sơ", "Khớp vị trí chi tiết, chân thuận, chiều cao mong muốn"),
)
GOAL_CODES = tuple(g.code for g in GOALS)
GOAL_NAME = {g.code: g.name for g in GOALS}

Kind = Literal["benefit", "cost", "target", "budget", "match"]
Raw = Callable[[pd.DataFrame, Request], pd.Series]


@dataclass(frozen=True)
class Criterion:
    code: str
    name: str
    goal: str
    kind: Kind
    column: str
    source: str
    positions: tuple[str, ...] = tuple(POSITIONS)
    needs: Callable[[Request], bool] = field(default=lambda r: True)
    value: Raw | None = None
    centre: Callable[[Request], float] | None = None

    def available(self, request: Request) -> bool:
        return request.position in self.positions and self.needs(request)

    def raw(self, df: pd.DataFrame, request: Request) -> pd.Series:
        if self.value is not None:
            return self.value(df, request).astype(float)
        return df[self.column].astype(float)

    def target(self, request: Request) -> float | None:
        return None if self.centre is None else self.centre(request)


def _foot_match(df: pd.DataFrame, r: Request) -> pd.Series:
    # A two-footed player satisfies either requirement; an unknown foot satisfies none.
    return df["foot"].isin([r.foot, "both"])


CRITERIA: tuple[Criterion, ...] = (
    Criterion("C1", "Bàn thắng + kiến tạo/90'", "M1", "benefit", "ga_per90", "Bàn thắng + kiến tạo mỗi 90 phút",
              positions=("Attack", "Midfield")),
    Criterion("C2", "Kỷ luật (thẻ/90')", "M1", "cost", "cards_per90", "(thẻ vàng + 2 × thẻ đỏ) mỗi 90 phút",
              positions=("Defender",)),
    Criterion("C3", "Tỷ lệ đá chính", "M1", "benefit", "minutes_share", "Tỷ lệ số phút được ra sân trong mùa"),
    Criterion("C4", "Số phút mùa trước", "M1", "benefit", "prev_minutes", "Số phút thi đấu mùa 2024/25"),
    Criterion("C5", "Độ trẻ", "M2", "cost", "age", "Tuổi (càng trẻ càng tốt)"),
    Criterion("C6", "Xu hướng giá trị 1 năm", "M2", "benefit", "value_trend_pct", "% thay đổi giá trị sau 1 năm"),
    Criterion("C7", "Giá so với ngân sách", "M3", "budget", "market_value_in_eur", "Giá trị thị trường / ngân sách",
              value=lambda df, r: df["market_value_in_eur"] / (r.budget_m * 1e6)),
    Criterion("C8", "Hợp đồng còn lại", "M3", "cost", "contract_years", "Số năm hợp đồng còn lại (ngắn thì rẻ hơn)"),
    Criterion("C9", "Số trận đội tuyển", "M4", "benefit", "caps", "Số trận khoác áo đội tuyển quốc gia"),
    Criterion("C10", "Số trận 2 mùa", "M4", "benefit", "apps_2y", "Số trận đã chơi trong 2 mùa gần nhất"),
    Criterion("C11", "Đúng vị trí chi tiết", "M5", "match", "sub_position", "1 nếu đúng vị trí chi tiết đã chọn",
              needs=lambda r: bool(r.sub_positions),
              value=lambda df, r: df["sub_position"].isin(r.sub_positions)),
    Criterion("C12", "Đúng chân thuận", "M5", "match", "foot", "1 nếu chân thuận đúng yêu cầu hoặc thuận hai chân",
              needs=lambda r: r.foot is not None, value=_foot_match),
    Criterion("C13", "Chiều cao", "M5", "target", "height", "Càng gần chiều cao mong muốn càng tốt",
              needs=lambda r: r.height is not None, centre=lambda r: r.height),
)
CRITERION_CODES = tuple(c.code for c in CRITERIA)
_BY_CODE = {c.code: c for c in CRITERIA}


def criterion(code: str) -> Criterion:
    return _BY_CODE[code]


def criteria_for(goal: str, request: Request) -> tuple[Criterion, ...]:
    return tuple(c for c in CRITERIA if c.goal == goal and c.available(request))


def goal_available(goal: str, request: Request) -> bool:
    return bool(criteria_for(goal, request))


@dataclass(frozen=True)
class Constraint:
    label: str
    condition: str
    keep: Callable[[pd.DataFrame, Request], pd.Series]
    system: bool
    active: Callable[[Request], bool] = field(default=lambda r: True)
    relax: str | None = None


CONSTRAINTS: tuple[Constraint, ...] = (
    Constraint("Có giá trị thị trường", "Cầu thủ có dữ liệu giá trị thị trường",
               lambda df, r: df["market_value_in_eur"].notna(), system=True),
    Constraint("Đúng vị trí cần tìm", "Vị trí chính trùng vị trí CLB cần bổ sung",
               lambda df, r: df["position"] == r.position, system=True),
    Constraint("Không thuộc CLB của bạn", "CLB hiện tại khác CLB của người dùng",
               lambda df, r: df["current_club_name"] != r.own_club, system=True,
               active=lambda r: r.own_club is not None),
    Constraint("Đủ số phút", f"Số phút thi đấu mùa 2025/26 ≥ {MIN_MINUTES} để chỉ số /90' đáng tin",
               lambda df, r: df["minutes"] >= MIN_MINUTES, system=True),
    Constraint("Không vượt ngân sách", "Giá trị thị trường ≤ ngân sách",
               lambda df, r: df["market_value_in_eur"] <= r.budget_m * 1e6, system=False,
               active=lambda r: r.cap_budget, relax="bỏ ràng buộc hoặc tăng ngân sách"),
    Constraint("Khoảng tuổi", "Tuổi nằm trong khoảng người dùng chọn",
               lambda df, r: df["age"].between(*r.age_range), system=False,
               active=lambda r: r.age_range is not None, relax="mở rộng khoảng tuổi"),
    Constraint("Giải đấu", "Thi đấu ở các giải người dùng chọn",
               lambda df, r: df["league"].isin(r.leagues), system=False,
               active=lambda r: r.leagues is not None, relax="chọn thêm giải đấu"),
)


def active_constraints(request: Request) -> tuple[Constraint, ...]:
    return tuple(c for c in CONSTRAINTS if c.active(request))


FUNNEL_COLUMNS = ["Ràng buộc", "Loại", "Còn lại", "Bị loại"]


def apply_constraints(players: pd.DataFrame, request: Request) -> tuple[pd.DataFrame, pd.DataFrame]:
    current = players
    rows = []
    for rule in active_constraints(request):
        before = len(current)
        current = current[rule.keep(current, request)]
        rows.append({"Ràng buộc": rule.label, "Loại": "Hệ thống" if rule.system else "Người dùng",
                     "Còn lại": len(current), "Bị loại": before - len(current)})
    return current, pd.DataFrame(rows, columns=FUNNEL_COLUMNS)


@dataclass(frozen=True)
class Relaxation:
    remaining: int
    rule: Constraint | None
    recovered: int


def suggest_relaxation(players: pd.DataFrame, request: Request) -> Relaxation:
    # "How many come back if only this constraint is dropped?" points at the real bottleneck; system rules define
    # the problem itself and are never offered. Every rule is row-wise, so the conjunction equals the funnel.
    rules = active_constraints(request)
    masks = [rule.keep(players, request).to_numpy(dtype=bool) for rule in rules]
    remaining = int(np.logical_and.reduce(masks).sum())
    best, best_count = None, remaining
    for i, rule in enumerate(rules):
        if rule.system:
            continue
        count = int(np.logical_and.reduce(masks[:i] + masks[i + 1:]).sum())
        if count > best_count:
            best, best_count = rule, count
    return Relaxation(remaining, best, best_count)


def relax_hint(players: pd.DataFrame, request: Request) -> str:
    s = suggest_relaxation(players, request)
    head = f"Chỉ còn {s.remaining} ứng viên — cần ít nhất 2."
    if s.rule is None:
        return (f"{head} Bỏ riêng một ràng buộc nào của bạn cũng không có thêm ứng viên: "
                "hãy nới lỏng nhiều điều kiện cùng lúc hoặc chọn vị trí khác.")
    hint = (f"{head} Hãy nới lỏng ràng buộc «{s.rule.label}» ({s.rule.relax}): "
            f"nếu chỉ bỏ ràng buộc này thì có {s.recovered} ứng viên.")
    if s.recovered < 2:
        hint += " Cần nới lỏng thêm điều kiện khác."
    return hint


def squad_of(players: pd.DataFrame, request: Request) -> pd.DataFrame | None:
    if request.own_club is None:
        return None
    return players[(players["current_club_name"] == request.own_club) & (players["position"] == request.position)]


@dataclass(frozen=True)
class Situation:
    request: Request
    squad: pd.DataFrame | None
    median_price_m: float

    @property
    def has_squad(self) -> bool:
        return self.squad is not None

    @property
    def squad_size(self) -> int:
        return 0 if self.squad is None else len(self.squad)

    @property
    def mean_age(self) -> float:
        return float("nan") if not self.squad_size else float(self.squad["age"].mean())

    @property
    def expiring(self) -> int:
        return 0 if self.squad is None else int((self.squad["contract_years_left"] <= 1).sum())


def situation(players: pd.DataFrame, request: Request) -> Situation:
    feasible = players
    for rule in CONSTRAINTS:
        if rule.system and rule.active(request):
            feasible = feasible[rule.keep(feasible, request)]
    return Situation(request, squad_of(players, request), float(feasible["market_value_in_eur"].median()) / 1e6)


@dataclass(frozen=True)
class SuggestionRule:
    code: str
    goal: str
    condition: str
    applies: Callable[[Situation], bool]
    reason: Callable[[Situation], str]


THIN_SQUAD = 2
OLD_SQUAD_AGE = 28
YOUNG_SQUAD_AGE = 24

# NaN compares False, so an empty squad or a position with no feasible candidates never fires an age/price rule.
SUGGESTION_RULES: tuple[SuggestionRule, ...] = (
    SuggestionRule(
        "G1", "M1", f"Có CLB, và đội có ≤ {THIN_SQUAD} cầu thủ ở vị trí này hoặc có người hết hợp đồng trong ≤ 1 năm",
        lambda s: s.has_squad and (s.squad_size <= THIN_SQUAD or s.expiring > 0),
        lambda s: (f"Đội bạn có {s.squad_size} cầu thủ ở vị trí này, {s.expiring} người hết hợp đồng trong ≤ 1 năm: "
                   "cần người đá được ngay"),
    ),
    SuggestionRule(
        "G2", "M2", f"Có CLB, tuổi trung bình ở vị trí này ≥ {OLD_SQUAD_AGE}",
        lambda s: s.has_squad and s.mean_age >= OLD_SQUAD_AGE,
        lambda s: f"Tuổi trung bình ở vị trí này là {s.mean_age:.1f}: nên đầu tư cầu thủ trẻ",
    ),
    SuggestionRule(
        "G3", "M3", "Ngân sách < giá trung vị của các ứng viên",
        lambda s: s.request.budget_m < s.median_price_m,
        lambda s: (f"Ngân sách {s.request.budget_m:g} tr€ thấp hơn giá trung vị ứng viên "
                   f"({s.median_price_m:.1f} tr€): nên ưu tiên chi phí"),
    ),
    SuggestionRule(
        "G4", "M4", f"Có CLB, tuổi trung bình ở vị trí này ≤ {YOUNG_SQUAD_AGE}",
        lambda s: s.has_squad and s.mean_age <= YOUNG_SQUAD_AGE,
        lambda s: f"Tuổi trung bình ở vị trí này chỉ {s.mean_age:.1f}: đội cần thêm kinh nghiệm",
    ),
    SuggestionRule(
        "G5", "M5", "Người dùng có nêu hồ sơ mong muốn (vị trí chi tiết, chân thuận hoặc chiều cao)",
        lambda s: s.request.has_profile,
        lambda s: "Bạn đã nêu hồ sơ cầu thủ cần tìm",
    ),
)


def suggest_goals(sit: Situation) -> dict[str, str]:
    return {rule.goal: rule.reason(sit) for rule in SUGGESTION_RULES if rule.applies(sit)}


@dataclass(frozen=True)
class InsightRule:
    message: str
    condition: str
    applies: Callable[[pd.Series], bool]


# NaN compares False in every rule below, so missing data never fires an insight.
def _club_changed(row: pd.Series) -> bool:
    return bool(pd.notna(row["club"]) and pd.notna(row["current_club_name"])
                and row["club"] != row["current_club_name"])


INSIGHT_RULES: tuple[InsightRule, ...] = (
    InsightRule("Hết hợp đồng, có thể ký tự do", "Số năm hợp đồng còn lại ≤ 0",
                lambda r: r["contract_years_left"] <= 0),
    InsightRule("Hợp đồng sắp hết: lợi thế khi đàm phán giá", "0 < số năm hợp đồng còn lại ≤ 1",
                lambda r: 0 < r["contract_years_left"] <= 1),
    InsightRule("Đang lên giá nhanh: nên hành động sớm", "Giá trị thị trường tăng ≥ 30% trong 1 năm",
                lambda r: r["value_change_1y_pct"] >= 30),
    InsightRule("Giá giảm mạnh: kiểm tra nguyên nhân (chấn thương, phong độ)",
                "Giá trị thị trường giảm ≥ 30% trong 1 năm", lambda r: r["value_change_1y_pct"] <= -30),
    InsightRule("Rủi ro giảm phong độ, giá trị bán lại thấp", "Tuổi ≥ 31", lambda r: r["age"] >= 31),
    InsightRule("Tiềm năng phát triển, cần thời gian", "Tuổi ≤ 21", lambda r: r["age"] <= 21),
    InsightRule("Ít được ra sân ở CLB", "Tỷ lệ số phút thi đấu < 0,5", lambda r: r["minutes_share"] < 0.5),
    InsightRule("Mới bứt phá mùa này, phong độ cần kiểm chứng thêm", "Số phút mùa 2024/25 < 900",
                lambda r: r["prev_minutes"] < 900),
    InsightRule("Đã chuyển CLB sau mùa giải 2025/26", "CLB mùa giải khác CLB hiện tại", _club_changed),
)


@dataclass(frozen=True)
class Explanation:
    strengths: list[str]
    weaknesses: list[str]
    contributions: list[tuple[str, float]]
    squad: list[str]
    notes: list[str]


def goal_contributions(row: pd.Series, goal_weights: Mapping[str, float]) -> list[tuple[str, float]]:
    parts = {g: w * float(row[f"s_{g}"]) for g, w in goal_weights.items()}
    total = sum(parts.values())
    if total <= 0:
        return []
    return sorted(((GOAL_NAME[g], v / total) for g, v in parts.items()), key=lambda gv: -gv[1])


def compare_with_squad(row: pd.Series, squad: pd.DataFrame) -> list[str]:
    lines = []
    regulars = squad[squad["minutes"] >= MIN_MINUTES]
    column, label = (("minutes_share", "Tỷ lệ đá chính") if row["position"] == "Defender"
                     else ("ga_per90", "Bàn thắng + kiến tạo/90'"))
    if len(regulars):
        best = regulars.loc[regulars[column].idxmax()]
        lines.append(f"{label}: {row[column]:.2f}, người tốt nhất của đội bạn ({best['name']}): {best[column]:.2f}")
    if len(squad):
        lines.append(f"Tuổi {row['age']:.0f}, tuổi trung bình của đội bạn ở vị trí này: {squad['age'].mean():.1f}")
    return lines


def explain(row: pd.Series, criteria: Sequence[Criterion], goal_weights: Mapping[str, float],
            squad: pd.DataFrame | None = None) -> Explanation:
    strengths = [c.name for c in criteria if row[f"r_{c.code}"] >= STRONG_THRESHOLD]
    weaknesses = [c.name for c in criteria if row[f"r_{c.code}"] <= WEAK_THRESHOLD]
    notes = [rule.message for rule in INSIGHT_RULES if rule.applies(row)]
    if row["imputed"]:
        notes.append(f"Thiếu dữ liệu {row['imputed']}, đã điền giá trị mặc định")
    return Explanation(strengths, weaknesses, goal_contributions(row, goal_weights),
                       compare_with_squad(row, squad) if squad is not None else [], notes)
