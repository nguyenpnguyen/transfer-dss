from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from dss.knowledge import GOAL_CODES, GOAL_NAME, Criterion, Request, criteria_for, nearest_saaty
from dss.models import AHPResult, ahp, global_weights, inconsistent_pair, reweight

Judgements = Mapping[tuple[str, str], float]


def pairwise(codes: Sequence[str], judgements: Judgements) -> np.ndarray:
    n = len(codes)
    m = np.ones((n, n))
    for i in range(n):
        for j in range(i + 1, n):
            a, b = codes[i], codes[j]
            v = judgements.get((a, b))
            if v is None:
                v = 1 / judgements[(b, a)] if (b, a) in judgements else 1.0
            m[i, j], m[j, i] = v, 1 / v
    return m


@dataclass(frozen=True)
class Level:
    codes: tuple[str, ...]
    names: tuple[str, ...]
    matrix: np.ndarray
    result: AHPResult

    @property
    def weights(self) -> np.ndarray:
        return self.result.weights

    def hint(self) -> tuple[str, str, float] | None:
        if self.result.consistent:
            return None
        pair = inconsistent_pair(self.matrix)
        if pair is None:
            return None
        i, j, ratio = pair
        return self.codes[i], self.codes[j], nearest_saaty(ratio)


def _level(codes: Sequence[str], names: Sequence[str], judgements: Judgements) -> Level:
    m = pairwise(codes, judgements)
    return Level(tuple(codes), tuple(names), m, ahp(m))


@dataclass(frozen=True)
class Hierarchy:
    goals: Level
    locals: tuple[Level, ...]
    criteria: tuple[Criterion, ...]

    @property
    def weights(self) -> np.ndarray:
        return global_weights(self.goals.weights, [lv.weights for lv in self.locals])

    @property
    def goal_weights(self) -> dict[str, float]:
        return dict(zip(self.goals.codes, map(float, self.goals.weights)))

    @property
    def consistent(self) -> bool:
        return all(lv.result.consistent for lv in (self.goals, *self.locals))

    def local_weights(self, goal: str) -> dict[str, float]:
        level = self.locals[self.goals.codes.index(goal)]
        return dict(zip(level.codes, map(float, level.weights)))

    def with_goal_weight(self, goal: str, value: float) -> np.ndarray:
        goals = reweight(self.goals.weights, self.goals.codes.index(goal), value)
        return global_weights(goals, [lv.weights for lv in self.locals])


def build_hierarchy(request: Request, goals: Collection[str], judgements: Judgements,
                    excluded: Collection[str] = ()) -> Hierarchy:
    # Canonical order keeps matrices and charts stable however the user ticked the goals.
    chosen = [g for g in GOAL_CODES if g in goals and criteria_for(g, request)]
    if not chosen:
        raise ValueError("Cần chọn ít nhất một mục tiêu")
    locals_, flat = [], []
    for g in chosen:
        crit = [c for c in criteria_for(g, request) if c.code not in excluded]
        if not crit:
            raise ValueError(f"Mục tiêu «{GOAL_NAME[g]}» cần ít nhất một tiêu chí")
        locals_.append(_level([c.code for c in crit], [c.name for c in crit], judgements))
        flat.extend(crit)
    return Hierarchy(_level(chosen, [GOAL_NAME[g] for g in chosen], judgements), tuple(locals_), tuple(flat))
