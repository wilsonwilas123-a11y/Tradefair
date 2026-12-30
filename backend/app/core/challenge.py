"""Layer 2 hardening: the server-side maze, its rendered frames, and solve checks.

The structured maze (grid, solution, shifting-wall secret) exists only in server
memory and in the KV store. The client receives PNG frames and nothing else.

Shifting walls: a perfect maze has exactly one route between two cells. Only the
dead-end branches (edges not on that route) change state each step, and the
solution edges never close. So the route always stays solvable; the moving
branches only make a stale or guessed route fail. Each step's wall state is
derived from a server-held secret, and the client never receives that secret.
"""

from __future__ import annotations

import hashlib
import hmac
import io
import json
import os
import secrets
import time
from collections import deque
from dataclasses import dataclass

from PIL import Image, ImageDraw

from app.core.config import get_settings
from app.core.kv import KV
from app.core.maze_puzzle import E, N, S, W, _DIRS, generate_grid

CELL = 28
MARGIN = 14
DECOY_CLOSED_FRACTION = 0.2  # share of decoy branches closed in any step


@dataclass
class ServerMaze:
    width: int
    height: int
    grid: list[int]
    solution: list[int]          # cell indices from start (0) to exit (last)
    secret: bytes

    def to_json(self) -> str:
        return json.dumps({"w": self.width, "h": self.height, "grid": self.grid,
                           "solution": self.solution, "secret": self.secret.hex()})

    @classmethod
    def from_json(cls, raw: str) -> "ServerMaze":
        d = json.loads(raw)
        return cls(d["w"], d["h"], d["grid"], d["solution"], bytes.fromhex(d["secret"]))


def new_maze(width: int, height: int) -> ServerMaze:
    grid = generate_grid(width, height)
    return ServerMaze(width, height, grid, _solution(grid, width, height), os.urandom(32))


def _solution(grid: list[int], w: int, h: int) -> list[int]:
    start, goal = 0, w * h - 1
    prev: dict[int, int] = {start: -1}
    q: deque[int] = deque([start])
    while q:
        cur = q.popleft()
        if cur == goal:
            break
        x, y = cur % w, cur // w
        for dx, dy, bit, _ in _DIRS.values():
            if grid[cur] & bit:
                nx, ny = x + dx, y + dy
                nxt = ny * w + nx
                if 0 <= nx < w and 0 <= ny < h and nxt not in prev:
                    prev[nxt] = cur
                    q.append(nxt)
    path, cur = [], goal
    while cur != -1:
        path.append(cur)
        cur = prev[cur]
    return list(reversed(path))


def _edge(a: int, b: int) -> tuple[int, int]:
    return (a, b) if a < b else (b, a)


def _solution_edges(maze: ServerMaze) -> set[tuple[int, int]]:
    return {_edge(a, b) for a, b in zip(maze.solution, maze.solution[1:])}


def _all_edges(maze: ServerMaze) -> list[tuple[int, int]]:
    edges = []
    for cell in range(maze.width * maze.height):
        x, y = cell % maze.width, cell // maze.width
        if maze.grid[cell] & E and x + 1 < maze.width:
            edges.append(_edge(cell, cell + 1))
        if maze.grid[cell] & S and y + 1 < maze.height:
            edges.append(_edge(cell, cell + maze.width))
    return edges


def closed_at(maze: ServerMaze, step: int) -> set[tuple[int, int]]:
    """Decoy branches closed during this step. Solution edges are never closed."""
    protected = _solution_edges(maze)
    closed = set()
    for edge in _all_edges(maze):
        if edge in protected:
            continue
        digest = hmac.new(maze.secret, f"{step}:{edge[0]}-{edge[1]}".encode(), hashlib.sha256).digest()
        if digest[0] < DECOY_CLOSED_FRACTION * 256:
            closed.add(edge)
    return closed


def route_valid(maze: ServerMaze, moves: list[tuple[str, int]], shift_ms: int, ttl_ms: int) -> bool:
    """Walk the moves; each move must be open at the step it was made. Must end at the exit."""
    x, y, last_t = 0, 0, -1
    for move, t in moves:
        if t < last_t or t < 0 or t > ttl_ms:
            return False
        last_t = t
        spec = _DIRS.get(move)
        if spec is None:
            return False
        dx, dy, bit, _ = spec
        cell = y * maze.width + x
        nx, ny = x + dx, y + dy
        if not (0 <= nx < maze.width and 0 <= ny < maze.height) or not maze.grid[cell] & bit:
            return False
        nxt = ny * maze.width + nx
        if _edge(cell, nxt) in closed_at(maze, t // max(1, shift_ms)):
            return False
        x, y = nx, ny
    return (x, y) == (maze.width - 1, maze.height - 1)


def render_png(maze: ServerMaze, step: int) -> bytes:
    """A frame: walls only, no numbers and no coordinates in the image.

    Each cell draws its north and west walls on the outer edge of the maze, and its
    south and east walls when they are solid (no passage, or a closed decoy branch).
    Interior north and west walls are the neighbour's south and east walls, so each
    wall is drawn once."""
    closed = closed_at(maze, step)
    w, h = maze.width, maze.height
    img = Image.new("RGB", (w * CELL + 2 * MARGIN, h * CELL + 2 * MARGIN), "white")
    draw = ImageDraw.Draw(img)

    def pt(x: int, y: int) -> tuple[int, int]:
        return MARGIN + x * CELL, MARGIN + y * CELL

    def wall(a: tuple[int, int], b: tuple[int, int]) -> None:
        draw.line([pt(*a), pt(*b)], fill="black", width=2)

    for cell in range(w * h):
        x, y = cell % w, cell // w
        bits = maze.grid[cell]
        if y == 0:
            wall((x, y), (x + 1, y))
        if x == 0:
            wall((x, y), (x, y + 1))
        if y + 1 == h or not bits & S or _edge(cell, cell + w) in closed:
            wall((x, y + 1), (x + 1, y + 1))
        if x + 1 == w or not bits & E or _edge(cell, cell + 1) in closed:
            wall((x + 1, y), (x + 1, y + 1))

    sx, sy = pt(0, 0)
    ex, ey = pt(w - 1, h - 1)
    draw.rectangle([sx + 6, sy + 6, sx + CELL - 6, sy + CELL - 6], fill="green")
    draw.rectangle([ex + 6, ey + 6, ex + CELL - 6, ey + CELL - 6], fill="red")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def step_for(maze_created_ms: int, now_ms: int, shift_ms: int) -> int:
    return max(0, (now_ms - maze_created_ms) // max(1, shift_ms))


def now_ms() -> int:
    return int(time.time() * 1000)


# --- challenge tokens (returned after a valid solve; spent at sign-in) -------

def _token_key() -> bytes:
    return hmac.new(get_settings().SECRET_KEY.encode(), b"tf-challenge-token:v1", hashlib.sha256).digest()


def _sign_token(payload: str) -> str:
    return hmac.new(_token_key(), payload.encode(), hashlib.sha256).hexdigest()[:48]


#: Trust tier carried by a challenge token and copied onto the session at sign-in.
#: "visual" = solved the maze (the default). "accessible" = answered the text questions.
#: The tier is signed into the token, so the client cannot upgrade it.
TRUST_VISUAL = "visual"
TRUST_ACCESSIBLE = "accessible"
_TRUST_TIERS = (TRUST_VISUAL, TRUST_ACCESSIBLE)


def mint_token(challenge_id: str, fingerprint: str, now: float | None = None,
               trust: str = TRUST_VISUAL) -> str:
    if trust not in _TRUST_TIERS:
        raise ValueError(f"unknown trust tier {trust!r}")
    exp = int((now if now is not None else time.time()) + get_settings().CHALLENGE_TOKEN_TTL_SECONDS)
    payload = f"{challenge_id}.{fingerprint}.{exp}.{trust}"
    return f"{payload}.{_sign_token(payload)}"


async def redeem_challenge(kv: KV, token: str | None, fingerprint: str | None,
                           now: float | None = None) -> str | None:
    """Single-use. Returns the trust tier the token was minted with, or None.

    The token is bound to the fingerprint it was issued for. A tampered tier fails the
    signature check, so a client cannot turn an accessible pass into a visual one."""
    if not token or not fingerprint:
        return None
    parts = token.split(".")
    if len(parts) != 5:
        return None
    challenge_id, fp, exp_raw, trust, sig = parts
    if trust not in _TRUST_TIERS:
        return None
    payload = f"{challenge_id}.{fp}.{exp_raw}.{trust}"
    if not hmac.compare_digest(sig, _sign_token(payload)):
        return None
    current = now if now is not None else time.time()
    if not exp_raw.isdigit() or int(exp_raw) <= current:
        return None
    if not hmac.compare_digest(fp, fingerprint):
        return None
    spent = await kv.mark(f"ctok:{sig}", int(exp_raw) - int(current) + 1)
    return trust if spent else None


async def redeem_token(kv: KV, token: str | None, fingerprint: str | None, now: float | None = None) -> bool:
    """Boolean form of redeem_challenge, for callers that do not need the tier."""
    return (await redeem_challenge(kv, token, fingerprint, now)) is not None
