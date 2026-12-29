from collections.abc import Mapping
from dataclasses import dataclass, field

from dss.knowledge import Request


@dataclass(frozen=True)
class Preset:
    title: str
    description: str
    request: Request
    goals: tuple[str, ...]
    judgements: Mapping[tuple[str, str], float]
    excluded: frozenset[str] = field(default_factory=frozenset)


# Two sporting directors with the same need (a forward, 30 M€) but different squads and goals: the report and the
# live demo use them to show that the user's choices, not the system, decide the shortlist.
PRESETS: dict[str, Preset] = {
    "s1": Preset(
        "Kịch bản 1 — Valencia CF",
        "Hàng công nhiều tuổi, 2 người sắp hết hợp đồng; ngân sách 30 tr€ và không được vượt",
        Request(position="Attack", budget_m=30, own_club="Valencia CF", cap_budget=True),
        ("M1", "M2"),
        {("M1", "M2"): 1 / 2, ("C1", "C3"): 2, ("C1", "C4"): 3, ("C3", "C4"): 2},
    ),
    "s2": Preset(
        "Kịch bản 2 — Chelsea FC",
        "Hàng công rất trẻ, cần người từng trải; cùng ngân sách 30 tr€ nhưng coi là tiêu chí, không phải ràng buộc",
        Request(position="Attack", budget_m=30, own_club="Chelsea FC"),
        ("M1", "M3", "M4"),
        {("M4", "M1"): 2, ("M4", "M3"): 1, ("M3", "M1"): 2},
    ),
}
