from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

from dss.hierarchy import Hierarchy
from dss.knowledge import GOAL_NAME, Criterion, Request
from dss.models import non_dominated, normalize, rank_desc, saw, spearman, stable_range, topsis

MIN_CANDIDATES = 2
TOP_N = 20
SENSITIVITY_TOP = 5
# As one weight grows, top-5 players can fall to rank 200+; charts stop the rank axis here so the region around
# the current weight stays readable.
SENSITIVITY_RANK_CAP = 20
SENSITIVITY_GRID = np.round(np.arange(0, 1.0001, 0.05), 2)
AGREEMENT_TOP = 10


def decision_matrix(candidates: pd.DataFrame, criteria: Sequence[Criterion], request: Request) -> pd.DataFrame:
    return pd.DataFrame({c.code: c.raw(candidates, request) for c in criteria}, index=candidates.index)


def rank_candidates(candidates: pd.DataFrame, hierarchy: Hierarchy, request: Request) -> pd.DataFrame:
    if len(candidates) < MIN_CANDIDATES:
        raise ValueError(f"Cần ít nhất {MIN_CANDIDATES} ứng viên để xếp hạng, hiện có {len(candidates)}.")
    criteria = hierarchy.criteria
    X = decision_matrix(candidates, criteria, request).to_numpy()
    R = normalize(X, [c.kind for c in criteria], [c.target(request) for c in criteria])
    w = hierarchy.weights
    scores = topsis(R, w)
    saw_scores = saw(R, w)

    out = candidates.copy()
    for j, c in enumerate(criteria):
        out[f"r_{c.code}"] = R[:, j]
    contributions = {}
    for goal, level in zip(hierarchy.goals.codes, hierarchy.locals):
        out[f"s_{goal}"] = out[[f"r_{code}" for code in level.codes]].to_numpy() @ level.weights
        contributions[goal] = hierarchy.goal_weights[goal] * out[f"s_{goal}"]
    out["top_goal"] = pd.DataFrame(contributions).idxmax(axis=1).map(GOAL_NAME)
    out["topsis"] = scores
    out["rank"] = rank_desc(scores)
    out["saw"] = saw_scores
    out["saw_rank"] = rank_desc(saw_scores)
    out["non_dominated"] = non_dominated(R)
    # Secondary sort on name keeps tied ranks in a deterministic order.
    return out.sort_values(["rank", "name"], kind="stable")


def topsis_saw_agreement(ranked: pd.DataFrame) -> tuple[float, int]:
    rho = spearman(ranked["rank"].to_numpy(), ranked["saw_rank"].to_numpy())
    top_topsis = set(ranked.index[:AGREEMENT_TOP])
    top_saw = set(ranked.sort_values(["saw_rank", "name"], kind="stable").index[:AGREEMENT_TOP])
    return rho, len(top_topsis & top_saw)


@dataclass(frozen=True)
class Sensitivity:
    table: pd.DataFrame
    stable: tuple[float, float]


def player_labels(top: pd.DataFrame) -> list[str]:
    duplicated = top["name"].duplicated(keep=False)
    return [
        f"{name} ({club})" if dup else name
        for name, club, dup in zip(top["name"], top["current_club_name"], duplicated)
    ]


def goal_sensitivity(ranked: pd.DataFrame, hierarchy: Hierarchy, goal: str) -> Sensitivity:
    # Users think in goals, so the what-if moves one goal's weight; criteria weights inside each goal stay as judged.
    if len(hierarchy.goals.codes) < 2:
        raise ValueError("Cần ít nhất hai mục tiêu để phân tích độ nhạy")
    current = hierarchy.goal_weights[goal]
    grid = np.unique(np.append(SENSITIVITY_GRID, round(current, 10)))
    R = ranked[[f"r_{c.code}" for c in hierarchy.criteria]].to_numpy()
    ranks = np.vstack([rank_desc(topsis(R, hierarchy.with_goal_weight(goal, g))) for g in grid])

    k = min(SENSITIVITY_TOP, len(ranked))
    table = pd.DataFrame(ranks[:, :k], index=grid, columns=player_labels(ranked.iloc[:k]))
    table.index.name = "weight"
    # Top-1 is column 0 because `ranked` is sorted by rank.
    return Sensitivity(table, stable_range(grid, ranks, 0, current))
