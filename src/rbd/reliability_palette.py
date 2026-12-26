"""Paleta compartilhada entre SVG e PDF para faixas de confiabilidade."""

GREEN = "#2d9e5f"
YELLOW = "#d4920a"
RED = "#c0392b"
FILL_GREEN = "#e8f7ef"
FILL_YELLOW = "#fef9e7"
FILL_RED = "#fdecea"


def reliability_colors(value: float) -> tuple[str, str]:
    if value >= 0.90:
        return GREEN, FILL_GREEN
    if value >= 0.70:
        return YELLOW, FILL_YELLOW
    return RED, FILL_RED
