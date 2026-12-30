"""Regressão da apresentação dos parâmetros no diagrama do relatório."""
from xml.etree import ElementTree as ET

from rbd.diagram import _distribution_lines, generate_rbd_svg


def test_distribution_parameters_use_two_complete_lines():
    assert _distribution_lines("Weibull(β=2.0636, η=825.2513)") == [
        "W β=2.0636", "η=825.2513",
    ]
    assert _distribution_lines("Exponential(λ=0.00107143)") == [
        "Exp", "λ=0.00107143",
    ]


def test_svg_places_distribution_lines_inside_block():
    raw = {
        "root_gate": {"name": "G", "type": "series", "k": 1},
        "gates": {"G": {"name": "G", "type": "series", "k": 1,
                        "children": [{"kind": "block", "name": "BLK_01"}]}},
    }
    metrics = {"BLK_01": {
        "R_t": 0.8348, "mttf": 731, "dist_str": "Weibull(β=2.0636, η=825.2513)",
    }}
    root = ET.fromstring(generate_rbd_svg("Teste", raw, 360, metrics))
    texts = {element.text: element for element in root.iter() if element.tag.endswith("text")}
    first = texts["W β=2.0636"]
    second = texts["η=825.2513"]
    assert first.attrib["x"] == second.attrib["x"]
    assert float(first.attrib["y"]) < float(second.attrib["y"])
    assert float(second.attrib["y"]) - float(first.attrib["y"]) == 17
