"""Small demo module used to exercise CI, CodeQL and PR review flows."""


def add(a: int, b: int) -> int:
    return a + b


def safe_div(a: float, b: float) -> float:
    if b == 0:
        raise ValueError("b must not be zero")
    return a / b


def normalize_name(name: str) -> str:
    return " ".join(name.strip().split()).title()
