"""Referência matemática da topologia mista da Figura 2.2."""

import pytest

from rbd.engine import BlockNode, GateNode


def test_mixed_series_parallel_tree_matches_figure_2_2():
    values = {
        "a": 0.87, "b": 0.75, "c": 0.75, "d": 0.85, "e": 0.90,
        "g": 0.75, "h": 0.80, "f": 0.65, "k": 0.87,
    }
    blocks = {name: BlockNode(name=name, ttf=[], _override_r=value)
              for name, value in values.items()}
    upper = GateNode("SER_RAMO_SUPERIOR", "series", children=[
        blocks["b"], GateNode("PAR_CD_E", "parallel", children=[
            GateNode("SER_CD", "series", children=[blocks["c"], blocks["d"]]),
            blocks["e"],
        ]),
    ])
    lower = GateNode("SER_RAMO_INFERIOR", "series", children=[
        GateNode("PAR_GH", "parallel", children=[blocks["g"], blocks["h"]]),
        blocks["f"],
    ])
    root = GateNode("SERIE_SISTEMA", "series", children=[
        blocks["a"], GateNode("PAR_RAMOS", "parallel", children=[upper, lower]),
        blocks["k"],
    ])
    assert upper.R(100) == pytest.approx(0.7228125)
    assert lower.R(100) == pytest.approx(0.6175)
    assert root.R(100) == pytest.approx(0.676650268828125)
