from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

RANDOM_INDEX: dict[int, float] = {
    1: 0.0, 2: 0.0, 3: 0.58, 4: 0.90, 5: 1.12, 6: 1.24, 7: 1.32, 8: 1.41,
    9: 1.45, 10: 1.49, 11: 1.51, 12: 1.48, 13: 1.56, 14: 1.57, 15: 1.59,
}
CR_THRESHOLD = 0.10
RECIPROCAL_TOLERANCE = 1e-6


@dataclass(frozen=True)
class AHPResult:
    weights: np.ndarray
    lambda_max: float
    ci: float
    cr: float

    @property
    def consistent(self) -> bool:
        return self.cr < CR_THRESHOLD


def ahp(matrix: np.ndarray) -> AHPResult:
    a = np.asarray(matrix, dtype=float)
    if a.ndim != 2 or a.shape[0] != a.shape[1]:
        raise ValueError("Ma trận so sánh cặp phải là ma trận vuông")
    if np.any(a <= 0):
        raise ValueError("Ma trận so sánh cặp chỉ được chứa phần tử dương")
    if np.any(np.abs(a * a.T - 1) > RECIPROCAL_TOLERANCE):
        raise ValueError("Ma trận so sánh cặp phải nghịch đảo: a_ij * a_ji = 1")

    n = a.shape[0]
    eigenvalues, eigenvectors = np.linalg.eig(a)
    k = int(np.argmax(eigenvalues.real))
    weights = np.abs(eigenvectors[:, k].real)
    weights = weights / weights.sum()
    lambda_max = float(eigenvalues[k].real)

    if n <= 2:
        return AHPResult(weights, lambda_max, 0.0, 0.0)
    ci = (lambda_max - n) / (n - 1)
    return AHPResult(weights, lambda_max, ci, ci / RANDOM_INDEX[n])


def minmax(x: np.ndarray, benefit: bool) -> np.ndarray:
    x = np.asarray(x, dtype=float)
    lo, hi = x.min(), x.max()
    if hi == lo:
        return np.ones_like(x)
    return (x - lo) / (hi - lo) if benefit else (hi - x) / (hi - lo)


def gaussian_target(x: np.ndarray, x0: float) -> np.ndarray:
    x = np.asarray(x, dtype=float)
    if x.size < 2:
        return np.ones_like(x)
    sigma = np.std(x, ddof=1)
    if sigma == 0:
        return np.ones_like(x)
    return np.exp(-((x - x0) ** 2) / (2 * sigma**2))


def budget_value(ratio: np.ndarray) -> np.ndarray:
    # Absolute, not min–max: the score must mean the same thing to the user whoever else is on the list.
    # Linear down to 0.5 at the budget, then falls to 0 at 50% over it (continuous at ratio 1).
    r = np.asarray(ratio, dtype=float)
    return np.where(r <= 1, 1 - r / 2, np.clip(0.5 - (r - 1), 0, None))


def normalize(X: np.ndarray, kinds: Sequence[str], targets: Sequence[float | None]) -> np.ndarray:
    X = np.asarray(X, dtype=float)
    columns = []
    for j, kind in enumerate(kinds):
        if kind == "benefit":
            columns.append(minmax(X[:, j], True))
        elif kind == "cost":
            columns.append(minmax(X[:, j], False))
        elif kind == "target":
            columns.append(gaussian_target(X[:, j], targets[j]))
        elif kind == "budget":
            columns.append(budget_value(X[:, j]))
        elif kind == "match":
            columns.append(np.clip(X[:, j], 0, 1))
        else:
            raise ValueError(f"Loại tiêu chí không hợp lệ: {kind!r}")
    return np.column_stack(columns)


def global_weights(goal_weights: np.ndarray, local_weights: Sequence[np.ndarray]) -> np.ndarray:
    return np.concatenate([g * np.asarray(w, dtype=float) for g, w in zip(goal_weights, local_weights)])


def inconsistent_pair(matrix: np.ndarray) -> tuple[int, int, float] | None:
    # The judgement furthest from what the derived weights imply (largest |ln(a_ij·w_j/w_i)|) is the one whose
    # change lowers CR the most; w_i/w_j is the value that would agree with the rest of the matrix.
    a = np.asarray(matrix, dtype=float)
    if len(a) < 3:
        return None
    w = ahp(a).weights
    error = np.abs(np.log(a * w[None, :] / w[:, None]))
    i, j = np.unravel_index(int(np.argmax(np.triu(error, 1))), a.shape)
    return int(i), int(j), float(w[i] / w[j])


def topsis(R: np.ndarray, w: np.ndarray) -> np.ndarray:
    V = np.asarray(R, dtype=float) * np.asarray(w, dtype=float)
    d_best = np.linalg.norm(V - V.max(axis=0), axis=1)
    d_worst = np.linalg.norm(V - V.min(axis=0), axis=1)
    total = d_best + d_worst
    # Mọi phương án trùng nhau thì không có thông tin phân biệt, trả về điểm trung tính.
    return np.divide(d_worst, total, out=np.full_like(total, 0.5), where=total > 0)


def saw(R: np.ndarray, w: np.ndarray) -> np.ndarray:
    return np.asarray(R, dtype=float) @ np.asarray(w, dtype=float)


def rank_desc(scores: np.ndarray) -> np.ndarray:
    return pd.Series(np.asarray(scores, dtype=float)).rank(ascending=False, method="min").to_numpy(dtype=int)


def non_dominated(R: np.ndarray) -> np.ndarray:
    R = np.asarray(R, dtype=float)
    keep = np.ones(len(R), dtype=bool)
    for i in range(len(R)):
        for k in range(len(R)):
            if k != i and np.all(R[k] >= R[i]) and np.any(R[k] > R[i]):
                keep[i] = False
                break
    return keep


def spearman(a: np.ndarray, b: np.ndarray) -> float:
    ra = pd.Series(np.asarray(a, dtype=float)).rank()
    rb = pd.Series(np.asarray(b, dtype=float)).rank()
    return float(np.corrcoef(ra, rb)[0, 1])


def reweight(w: np.ndarray, j: int, value: float) -> np.ndarray:
    w = np.asarray(w, dtype=float)
    out = np.empty_like(w)
    others = np.arange(len(w)) != j
    if w[j] == 1:
        out[others] = (1 - value) / (len(w) - 1)
    else:
        out[others] = w[others] * (1 - value) / (1 - w[j])
    out[j] = value
    return out


def stable_range(grid: np.ndarray, ranks: np.ndarray, who: int, current: float) -> tuple[float, float]:
    is_first = np.asarray(ranks)[:, who] == 1
    start = int(np.argmin(np.abs(np.asarray(grid) - current)))
    lo = hi = start
    while lo > 0 and is_first[lo - 1]:
        lo -= 1
    while hi < len(grid) - 1 and is_first[hi + 1]:
        hi += 1
    return float(grid[lo]), float(grid[hi])
