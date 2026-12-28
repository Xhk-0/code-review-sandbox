"""Pure-Python Snake game engine (standard library only).

Created to validate AGENTS.md Rule 13: AI-written code must pass review and
testing in code-review-sandbox (CI + CodeQL) before delivery, followed by cleanup.
"""

from __future__ import annotations

import random
from enum import Enum


class Direction(Enum):
    UP = (0, 1)
    DOWN = (0, -1)
    LEFT = (-1, 0)
    RIGHT = (1, 0)

    @property
    def opposite(self) -> "Direction":
        mapping = {
            Direction.UP: Direction.DOWN,
            Direction.DOWN: Direction.UP,
            Direction.LEFT: Direction.RIGHT,
            Direction.RIGHT: Direction.LEFT,
        }
        return mapping[self]


Point = tuple[int, int]


class SnakeGame:
    """Deterministic grid-based Snake game (head at snake[0])."""

    MIN_SIZE = 3

    def __init__(self, width: int = 20, height: int = 20, seed: int | None = None) -> None:
        if width < self.MIN_SIZE or height < self.MIN_SIZE:
            raise ValueError(f"board must be at least {self.MIN_SIZE}x{self.MIN_SIZE}")
        self.width = width
        self.height = height
        self._rng = random.Random(seed)

        cx, cy = width // 2, height // 2
        self.snake: list[Point] = [(cx, cy), (cx - 1, cy), (cx - 2, cy)]
        self.direction: Direction = Direction.RIGHT
        self._next_direction: Direction = Direction.RIGHT
        self.score = 0
        self.steps = 0
        self.game_over = False
        self.won = False
        self.food: Point | None = None
        self._spawn_food()

    def _spawn_food(self) -> None:
        free = [
            (x, y)
            for x in range(self.width)
            for y in range(self.height)
            if (x, y) not in self.snake
        ]
        self.food = self._rng.choice(free) if free else None

    def set_direction(self, new_dir: Direction) -> bool:
        """Queue a direction change; 180-degree reversals are rejected."""
        if not isinstance(new_dir, Direction):
            raise TypeError("new_dir must be a Direction")
        if new_dir is self.direction.opposite or new_dir is self._next_direction.opposite:
            return False
        self._next_direction = new_dir
        return True

    def step(self) -> str:
        """Advance one tick. Returns 'move', 'eat', 'win' or 'game_over'."""
        if self.game_over:
            return "game_over"

        self.direction = self._next_direction
        dx, dy = self.direction.value
        hx, hy = self.snake[0]
        new_head = (hx + dx, hy + dy)

        if not (0 <= new_head[0] < self.width and 0 <= new_head[1] < self.height):
            self.game_over = True
            return "game_over"

        eating = new_head == self.food
        # Moving into the current tail cell is safe unless we grow this tick.
        body_to_check = self.snake if eating else self.snake[:-1]
        if new_head in body_to_check:
            self.game_over = True
            return "game_over"

        self.snake.insert(0, new_head)
        self.steps += 1
        if eating:
            self.score += 1
            self._spawn_food()
            if self.food is None:
                self.won = True
                self.game_over = True
                return "win"
            return "eat"

        self.snake.pop()
        return "move"

    def state(self) -> dict:
        return {
            "width": self.width,
            "height": self.height,
            "snake": list(self.snake),
            "direction": self.direction.name,
            "food": self.food,
            "score": self.score,
            "steps": self.steps,
            "game_over": self.game_over,
            "won": self.won,
        }
