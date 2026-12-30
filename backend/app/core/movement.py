"""Human-likeness scoring for pointer telemetry from a maze solve.

Input: samples as (t_ms, x, y), recorded by the client while the user drags. The
checks look for what synthetic input usually lacks: variable timing, speed that
changes, small jitter, acceleration phases, and curved segments. Two checks are
hard failures on their own: a fixed sampling interval (scripts tick on a timer)
and an impossible speed.

Heuristic, not a proof. Calibrate the thresholds against recorded real sessions
before relying on them for enforcement.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from statistics import mean, median, pstdev

MIN_SAMPLES = 25
MAX_SPEED_PX_PER_S = 5000.0
HUMAN_THRESHOLD = 0.75


@dataclass
class MovementVerdict:
    score: float
    human: bool
    reasons: list[str] = field(default_factory=list)


TREMOR_MIN_PX = 0.25


def _tremor_px(xs: list[float], ys: list[float]) -> float:
    devs = []
    for i in range(2, len(xs) - 2):
        ax, ay, bx, by = xs[i - 2], ys[i - 2], xs[i + 2], ys[i + 2]
        length = math.hypot(bx - ax, by - ay)
        if length < 1e-6:
            continue
        devs.append(abs((bx - ax) * (ys[i] - ay) - (by - ay) * (xs[i] - ax)) / length)
    return median(devs) if devs else 0.0


def _reject(reason: str) -> MovementVerdict:
    return MovementVerdict(score=0.0, human=False, reasons=[reason])


def score_movement(samples: list[tuple[float, float, float]]) -> MovementVerdict:
    if len(samples) < MIN_SAMPLES:
        return _reject("too few samples")
    ts = [s[0] for s in samples]
    xs = [s[1] for s in samples]
    ys = [s[2] for s in samples]
    dts = [b - a for a, b in zip(ts, ts[1:])]
    if any(d <= 0 for d in dts):
        return _reject("non-monotonic timestamps")
    mean_dt = mean(dts)
    if pstdev(dts) / mean_dt < 0.05:
        return _reject("fixed sampling interval")
    dists = [math.hypot(xb - xa, yb - ya) for xa, ya, xb, yb in zip(xs, ys, xs[1:], ys[1:])]
    speeds = [d / dt * 1000.0 for d, dt in zip(dists, dts)]
    mean_speed = mean(speeds)
    if mean_speed > MAX_SPEED_PX_PER_S:
        return _reject("impossibly fast")
    if mean_speed <= 0:
        return _reject("no movement")

    checks: list[tuple[bool, str]] = []
    # 1. Speed varies the way a hand does.
    checks.append((pstdev(speeds) / mean_speed >= 0.25, "uniform velocity"))
    # 2. Hand tremor: how far each point sits off the chord through its neighbours.
    # Geometric on purpose: browser event timing jitter moves points along a straight
    # line, which a second-difference test mistakes for tremor. The median ignores the
    # corners of a route (a few sharp points), which would otherwise inflate the mean.
    checks.append((_tremor_px(xs, ys) >= TREMOR_MIN_PX, "no micro-jitter"))
    # 3. Accelerates and decelerates: the speed trend changes direction several times.
    trend = [b - a for a, b in zip(speeds, speeds[1:])]
    turns = sum(1 for a, b in zip(trend, trend[1:]) if (a > 0) != (b > 0))
    checks.append((turns >= 3, "no acceleration phases"))
    # 4. Curved segments: heading changes by more than a degree at a fair share of samples.
    headings = [math.atan2(yb - ya, xb - xa) for xa, ya, xb, yb in zip(xs, ys, xs[1:], ys[1:])]
    bends = [abs(math.degrees(b - a)) for a, b in zip(headings, headings[1:])]
    bends = [min(x, 360 - x) for x in bends]
    checks.append((sum(1 for b in bends if b > 1.0) / max(1, len(bends)) >= 0.2, "too straight"))

    passed = [name for ok, name in checks if ok]
    failed = [name for ok, name in checks if not ok]
    value = len(passed) / len(checks)
    return MovementVerdict(score=value, human=value >= HUMAN_THRESHOLD, reasons=failed)
