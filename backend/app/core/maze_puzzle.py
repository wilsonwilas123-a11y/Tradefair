"""Maze grid generation (layer 2) and the sign-in gate switch.

The server generates a perfect maze with a cryptographic RNG. The image challenge
(app/core/challenge.py) renders it; the answer never leaves the server. This
module no longer issues or checks JSON puzzles: that path was scriptable and was
removed when the apps moved to the image challenge.
"""

from __future__ import annotations

import secrets

from app.core.config import get_settings

# Passage bits per cell: which sides are open.
N, E, S, W = 1, 2, 4, 8
_DIRS = {"N": (0, -1, N, S), "E": (1, 0, E, W), "S": (0, 1, S, N), "W": (-1, 0, W, E)}


def generate_grid(width: int, height: int, rng: secrets.SystemRandom | None = None) -> list[int]:
    """Perfect maze as a row-major list of open-side bitmasks (recursive backtracker)."""
    rng = rng or secrets.SystemRandom()
    grid = [0] * (width * height)
    seen = [False] * (width * height)
    stack = [(0, 0)]
    seen[0] = True
    while stack:
        x, y = stack[-1]
        options = []
        for name, (dx, dy, here, there) in _DIRS.items():
            nx, ny = x + dx, y + dy
            if 0 <= nx < width and 0 <= ny < height and not seen[ny * width + nx]:
                options.append((nx, ny, here, there))
        if not options:
            stack.pop()
            continue
        nx, ny, here, there = rng.choice(options)
        grid[y * width + x] |= here
        grid[ny * width + nx] |= there
        seen[ny * width + nx] = True
        stack.append((nx, ny))
    return grid


def challenge_enforced() -> bool:
    """True when sign-in must carry a solved image challenge (challenge_token)."""
    settings = get_settings()
    return settings.MAZE_PUZZLE_REQUIRED or settings.APP_ENV == "production"
