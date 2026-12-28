import pytest

from src.snake import Direction, SnakeGame


def test_initial_state():
    g = SnakeGame(20, 20, seed=42)
    assert len(g.snake) == 3
    assert len(set(g.snake)) == 3
    assert g.direction is Direction.RIGHT
    assert g.score == 0
    assert not g.game_over and not g.won
    assert g.food is not None and g.food not in g.snake


@pytest.mark.parametrize("w,h", [(2, 10), (10, 2), (0, 0), (-5, 10)])
def test_invalid_board_size_rejected(w, h):
    with pytest.raises(ValueError):
        SnakeGame(w, h)


def test_invalid_direction_type_rejected():
    g = SnakeGame()
    with pytest.raises(TypeError):
        g.set_direction("UP")  # type: ignore[arg-type]


def test_basic_move():
    g = SnakeGame(20, 20, seed=1)
    head_before = g.snake[0]
    assert g.step() == "move"
    assert g.snake[0] == (head_before[0] + 1, head_before[1])
    assert len(g.snake) == 3
    assert g.steps == 1


def test_opposite_direction_rejected():
    g = SnakeGame(20, 20)
    assert g.set_direction(Direction.LEFT) is False
    assert g.step() == "move"
    assert g.direction is Direction.RIGHT


def test_buffered_two_turns_in_one_tick_still_safe():
    # Turning UP then immediately LEFT before next tick must be rejected (would reverse into neck).
    g = SnakeGame(20, 20)
    assert g.set_direction(Direction.UP) is True
    assert g.set_direction(Direction.LEFT) is False
    g.step()
    assert g.direction is Direction.UP


def test_turn_then_move():
    g = SnakeGame(20, 20)
    g.set_direction(Direction.UP)
    g.step()
    assert g.direction is Direction.UP
    assert g.set_direction(Direction.LEFT) is True
    g.step()
    assert g.direction is Direction.LEFT


def test_eat_food_grows_and_scores():
    g = SnakeGame(20, 20, seed=7)
    hx, hy = g.snake[0]
    g.food = (hx + 1, hy)
    assert g.step() == "eat"
    assert g.score == 1
    assert len(g.snake) == 4
    assert g.food is not None and g.food not in g.snake


@pytest.mark.parametrize(
    "direction",
    [Direction.UP, Direction.DOWN, Direction.LEFT, Direction.RIGHT],
)
def test_wall_collision_all_four_sides(direction):
    g = SnakeGame(6, 6, seed=3)
    dx, dy = direction.value
    hx, hy = 3, 3
    # Lay the body straight behind the head so only the wall can kill us.
    g.snake = [(hx - i * dx, hy - i * dy) for i in range(3)]
    g.direction = g._next_direction = direction
    g.food = (5, 0) if direction is not Direction.RIGHT else (0, 0)

    for _ in range(10):
        status = g.step()
        if status == "game_over":
            break
    assert g.game_over is True
    assert g.step() == "game_over"  # idempotent after game over


def test_self_collision_game_over():
    g = SnakeGame(10, 10)
    # Head (5,5) turns RIGHT into non-tail body segment (6,5).
    g.snake = [(5, 5), (5, 4), (6, 4), (6, 5), (7, 5)]
    g.direction = g._next_direction = Direction.RIGHT
    assert g.step() == "game_over"


def test_moving_into_vacating_tail_allowed():
    g = SnakeGame(10, 10)
    # Head (5,5) turns DOWN into (5,4), which is the current tail and vacates this tick.
    g.snake = [(5, 5), (4, 5), (4, 4), (5, 4)]
    g.direction = g._next_direction = Direction.RIGHT
    assert g.set_direction(Direction.DOWN) is True
    g.food = (0, 0)
    assert g.step() == "move"
    assert g.snake[0] == (5, 4)
    assert len(g.snake) == 4


def test_full_board_win_condition():
    # 3x3 board, fill all but one cell, eat last food -> win, food becomes None.
    g = SnakeGame(3, 3, seed=5)
    g.snake = [(2, 1), (2, 0), (1, 0), (1, 1), (1, 2), (0, 2), (0, 1), (0, 0)]
    g.direction = g._next_direction = Direction.UP
    g.food = (2, 2)
    assert g.step() == "win"
    assert g.won and g.game_over and g.food is None


def test_deterministic_seed():
    a, b = SnakeGame(15, 15, seed=123), SnakeGame(15, 15, seed=123)
    for _ in range(5):
        a.step()
        b.step()
    assert a.state() == b.state()


def test_state_snapshot_is_copy():
    g = SnakeGame(10, 10)
    s = g.state()
    s["snake"].clear()
    assert len(g.snake) == 3


def test_html_web_version_is_self_contained():
    from pathlib import Path

    html = (Path(__file__).resolve().parents[1] / "src" / "snake.html").read_text(encoding="utf-8")
    assert "<canvas" in html and "https://" not in html and "http://" not in html
