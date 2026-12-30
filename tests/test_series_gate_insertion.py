"""Regressões para inserir uma etapa em série sem aninhar o gate anterior."""

import pytest

from rbd import db, engine


class _Result:
    def __init__(self, rows):
        self.rows = rows

    def __iter__(self):
        return iter(self.rows)

    def single(self):
        return self.rows[0] if self.rows else None

    def consume(self):
        return None


class _Session:
    def __init__(self, rows_by_query):
        self.rows_by_query = rows_by_query
        self.statements = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute_write(self, work):
        return work(self)

    def run(self, query, **params):
        self.statements.append((query, params))
        for fragment, rows in self.rows_by_query.items():
            if fragment in query:
                return _Result(rows)
        return _Result([])


def test_root_gate_is_replaced_by_series_parent_with_sibling_stages(monkeypatch):
    fake = _Session({
        "RETURN parent:Gate": [{"parent_is_gate": False, "parent_type": None, "parent_name": "S1", "position": None}],
        "RETURN count(rel) AS n": [{"n": 0}],
    })
    monkeypatch.setattr(db, "session", lambda: fake)

    db.insert_gate_after("S1", "SERIE_01", "SERIE_02")

    query, params = fake.statements[-1]
    assert "CREATE (src)-[:INPUT {position: 0}]->(wrapper)" in query
    assert "CREATE (new)-[:INPUT {position: 1}]->(wrapper)" in query
    assert "auto_series: true" in query
    assert "CREATE (wrapper)-[:INPUT" in query
    assert "DELETE old" in query
    assert params["source"] == "SERIE_01"
    assert params["new_gate"] == "SERIE_02"


def test_new_stage_is_inserted_after_source_under_existing_series_parent(monkeypatch):
    fake = _Session({
        "RETURN parent:Gate": [{"parent_is_gate": True, "parent_type": "series", "parent_name": "ROOT", "position": 0}],
        "RETURN count(rel) AS n": [{"n": 0}],
        "RETURN child.name AS name": [
            {"name": "SERIE_01", "rel_id": "r1", "position": 0},
            {"name": "SERIE_03", "rel_id": "r3", "position": 1},
        ],
    })
    monkeypatch.setattr(db, "session", lambda: fake)

    db.insert_gate_after("S1", "SERIE_01", "SERIE_02")

    update = next(params["updates"] for query, params in fake.statements if "UNWIND $updates" in query)
    assert update == [{"rel_id": "r1", "position": 0}, {"rel_id": "r3", "position": 2}]
    query, params = fake.statements[-1]
    assert "CREATE (new)-[:INPUT {position: $position}]->(parent)" in query
    assert params["position"] == 1
    assert not any("CREATE (wrapper:Gate" in statement for statement, _ in fake.statements)


def test_series_parent_reliability_multiplies_gate_stage_reliabilities():
    def block(name, times):
        return {"kind": "block", "name": name, "model_type": "non_repairable", "ttf": times,
                "suspended": [], "repairable": False, "feasibility": 0.5, "r_max": 1.0}

    raw = {
        "root_gate": {"name": "SERIE_ETAPAS", "type": "series", "k": 1},
        "gates": {
            "SERIE_ETAPAS": {"name": "SERIE_ETAPAS", "type": "series", "k": 1,
                             "children": [{"kind": "gate", "name": "SERIE_01"},
                                          {"kind": "gate", "name": "SERIE_02"}]},
            "SERIE_01": {"name": "SERIE_01", "type": "series", "k": 1,
                         "children": [block("A", [300, 400, 500, 600, 700, 800])]},
            "SERIE_02": {"name": "SERIE_02", "type": "series", "k": 1,
                         "children": [block("B", [350, 450, 550, 650, 750, 850])]},
        },
    }

    summary = engine.summary("S1", raw, 400)
    stages = summary.root.children
    assert [stage.name for stage in stages] == ["SERIE_01", "SERIE_02"]
    assert summary.R_sistema == pytest.approx(stages[0].R_t * stages[1].R_t)

    from rbd.diagram import raw_ordered_by_canvas
    canvas = {
        "version": 3, "interpretation": "canvas",
        "nodes": [
            {"id": "gate:SERIE_01", "parentId": "system:S1", "position": {"x": 0, "y": 0},
             "data": {"entityType": "gate", "label": "SERIE_01"}},
            {"id": "gate:SERIE_02", "parentId": "system:S1", "position": {"x": 300, "y": 0},
             "data": {"entityType": "gate", "label": "SERIE_02"}},
            {"id": "block:A", "parentId": "gate:SERIE_01", "position": {"x": 0, "y": 0},
             "data": {"entityType": "block", "label": "A"}},
            {"id": "block:B", "parentId": "gate:SERIE_02", "position": {"x": 0, "y": 0},
             "data": {"entityType": "block", "label": "B"}},
        ],
        "edges": [{"source": "gate:SERIE_01", "target": "gate:SERIE_02"}],
    }
    ordered = raw_ordered_by_canvas(raw, canvas)
    assert ordered is not None
    assert engine.summary("S1", ordered, 400).R_sistema == pytest.approx(summary.R_sistema)
