from rbd import engine, main


def test_cli_canvas_uses_graph_topology_for_analysis(monkeypatch):
    def block(name, times):
        return {
            "kind": "block", "name": name, "model_type": "non_repairable",
            "repairable": False, "ttf": times, "suspended": [],
            "feasibility": 0.5, "r_max": 1.0,
        }

    raw = {
        "root_gate": {"name": "PAR", "type": "parallel", "k": 1},
        "gates": {
            "SER": {"name": "SER", "type": "series", "k": 1,
                    "children": [block("B1", [300, 400, 500, 600, 700, 800])]},
            "PAR": {"name": "PAR", "type": "parallel", "k": 1,
                    "children": [{"kind": "gate", "name": "SER"},
                                 block("B2", [350, 450, 550, 650, 750, 850])]},
        },
    }
    canvas = {
        "version": 3,
        "nodes": [
            {"id": "gate:SER", "position": {"x": 0, "y": 0}, "data": {"entityType": "gate", "label": "SER"}},
            {"id": "gate:PAR", "position": {"x": 300, "y": 0}, "data": {"entityType": "gate", "label": "PAR"}},
            {"id": "block:B1", "parentId": "gate:SER", "position": {"x": 0, "y": 0},
             "data": {"entityType": "block", "label": "B1"}},
            {"id": "block:B2", "parentId": "gate:PAR", "position": {"x": 0, "y": 0},
             "data": {"entityType": "block", "label": "B2"}},
        ],
        "edges": [{"source": "gate:SER", "target": "gate:PAR"}],
    }

    monkeypatch.setattr(main.db, "get_canvas", lambda system: {**canvas, "interpretation": "graph"})
    graph_result = engine.summary("S", main._canvas_analysis_raw("S", raw), 400).R_sistema

    monkeypatch.setattr(main.db, "get_canvas", lambda system: {**canvas, "interpretation": "canvas"})
    canvas_result = engine.summary("S", main._canvas_analysis_raw("S", raw), 400).R_sistema

    assert graph_result > canvas_result
    assert graph_result != canvas_result


def test_parallel_gate_with_two_nested_gate_branches_keeps_graph_topology(monkeypatch):
    from rbd.diagram import raw_ordered_by_canvas

    raw = {
        "root_gate": {"name": "PAR", "type": "parallel", "k": 1},
        "gates": {
            "PAR": {"name": "PAR", "type": "parallel", "k": 1,
                    "children": [{"kind": "gate", "name": "RAMO_A"},
                                 {"kind": "gate", "name": "RAMO_B"}]},
            "RAMO_A": {"name": "RAMO_A", "type": "series", "k": 1,
                       "children": [{"kind": "block", "name": "A", "ttf": [300, 400, 500, 600, 700, 800]}]},
            "RAMO_B": {"name": "RAMO_B", "type": "series", "k": 1,
                       "children": [{"kind": "block", "name": "B", "ttf": [350, 450, 550, 650, 750, 850]}]},
        },
    }
    canvas = {
        "version": 3, "interpretation": "canvas",
        "nodes": [
            {"id": "gate:PAR", "data": {"entityType": "gate", "label": "PAR"}},
            {"id": "gate:RAMO_A", "parentId": "gate:PAR", "data": {"entityType": "gate", "label": "RAMO_A"}},
            {"id": "gate:RAMO_B", "parentId": "gate:PAR", "data": {"entityType": "gate", "label": "RAMO_B"}},
        ],
        "edges": [],
    }
    monkeypatch.setattr(main.db, "get_canvas", lambda system: canvas)
    assert raw_ordered_by_canvas(raw, canvas) is None
    assert main._canvas_analysis_raw("S", raw) is raw


def test_block_connected_outside_gate_keeps_graph_topology(monkeypatch):
    from rbd.diagram import raw_ordered_by_canvas

    raw = {
        "root_gate": {"name": "G", "type": "series", "k": 1},
        "gates": {
            "G": {"name": "G", "type": "series", "k": 1, "children": [
                {"kind": "block", "name": "B1"},
                {"kind": "block", "name": "B2"},
            ]},
        },
    }
    canvas = {
        "version": 3, "interpretation": "canvas",
        "nodes": [
            {"id": "gate:G", "parentId": "system:S", "position": {"x": 100, "y": 100},
             "data": {"entityType": "gate", "label": "G"}},
            {"id": "block:B1", "parentId": "gate:G", "position": {"x": 40, "y": 70},
             "data": {"entityType": "block", "label": "B1"}},
            {"id": "block:B2", "parentId": "system:S", "position": {"x": 500, "y": 200},
             "data": {"entityType": "block", "label": "B2"}},
        ],
        "edges": [{"source": "block:B2", "target": "gate:G"}],
    }
    monkeypatch.setattr(main.db, "get_canvas", lambda system: canvas)
    assert raw_ordered_by_canvas(raw, canvas) is None
    assert main._canvas_analysis_raw("S", raw) is raw
