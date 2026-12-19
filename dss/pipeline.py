from dataclasses import dataclass

import numpy as np
import pandas as pd

from dss.knowledge import CRITERIA, CRITERION_CODES
from dss.models import non_dominated, normalize, rank_desc, reweight, saw, sensitivity_ranks, spearman, stable_range, topsis

MIN_CANDIDATES = 2
TOP_N = 20
SENSITIVITY_TOP = 5
# As one weight grows, top-5 players can fall to rank 200+; charts stop the rank axis here so the region around
# the current weight stays readable.
SENSITIVITY_RANK_CAP = 20
SENSITIVITY_GRID = np.round(np.arange(0, 0.6001, 0.05), 2)
AGREEMENT_TOP = 10


def decision_matrix(candidates: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame(
        {c.code: candidates[c.column].astype(float) for c in CRITERIA},
        index=candidates.index,
    )


def rank_candidates(candidates: pd.DataFrame, weights: np.ndarray, ideal_age: float) -> pd.DataFrame:
    if len(candidates) < MIN_CANDIDATES:
        raise ValueError(f"Cần ít nhất {MIN_CANDIDATES} ứng viên để xếp hạng, hiện có {len(candidates)}.")
    X = decision_matrix(candidates).to_numpy()
    R = normalize(X, [c.kind for c in CRITERIA], ideal_age)
    scores = topsis(R, weights)
    saw_scores = saw(R, weights)

    out = candidates.copy()
    for j, code in enumerate(CRITERION_CODES):
        out[f"r_{code}"] = R[:, j]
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


def _labels(top: pd.DataFrame) -> list[str]:
    duplicated = top["name"].duplicated(keep=False)
    return [
        f"{name} ({club})" if dup else name
        for name, club, dup in zip(top["name"], top["current_club_name"], duplicated)
    ]


def sensitivity(ranked: pd.DataFrame, weights: np.ndarray, code: str) -> Sensitivity:
    j = CRITERION_CODES.index(code)
    current = float(weights[j])
    grid = np.unique(np.append(SENSITIVITY_GRID, round(current, 10)))
    R = ranked[[f"r_{c}" for c in CRITERION_CODES]].to_numpy()
    ranks = sensitivity_ranks(R, weights, j, grid)

    k = min(SENSITIVITY_TOP, len(ranked))
    table = pd.DataFrame(ranks[:, :k], index=grid, columns=_labels(ranked.iloc[:k]))
    table.index.name = "weight"
    # Top-1 is column 0 because `ranked` is sorted by rank.
    return Sensitivity(table, stable_range(grid, ranks, 0, current))
