import pytest
from rbd.direct_canvas import compile_canvas


def example(paths, vote=None):
    ids = {"s": "terminal:start", "t": "terminal:end", "v": "gate:V"}
    names = sorted(set("".join(paths)) - set(ids))
    blocks = [dict(name=n, ttf=[120, 250, 390, 415, 600, 850], suspended=[],
                   failure_modes=[], repair_times=[], repairable=False,
                   feasibility=0.5, r_max=1, model_type="non_repairable") for n in names]
    ids.update({n: "block:" + n for n in names})
    gates = [] if vote is None else [dict(name="V", type="koon", k=vote)]
    if not gates:
        del ids["v"]
    return (dict(version=4, nodes=[dict(id=i) for i in ids.values()],
                 edges=[dict(source=ids[a], target=ids[b]) for a, b in paths]), blocks, gates)


def test_common_prefix_counts_once():
    raw = compile_canvas(*example(["sA", "AB", "AC", "BD", "CD", "Dt"]))
    root = raw["gates"][raw["root_gate"]["name"]]
    a, parallel, d = root["children"]
    assert a["name"] == "A" and d["name"] == "D"
    assert raw["gates"][parallel["name"]]["type"] == "parallel"


def test_vote_and_positions():
    data = example(["sA", "sB", "sC", "Av", "Bv", "Cv", "vt"], 2)
    raw = compile_canvas(*data)
    assert raw["root_gate"] == dict(name="V", type="koon", k=2)
    data[0]["nodes"].reverse()
    for n in data[0]["nodes"]:
        n["position"] = {"x": 30, "y": 50}
    assert compile_canvas(*data) == raw


@pytest.mark.parametrize("paths", [
    ["sA", "AB", "BA", "Bt"], ["sA", "At", "Bt"], ["sA", "At", "At"],
    ["sA", "sB", "AC", "AD", "BD", "Ct", "Dt"], ["sA", "At", "st"],
])
def test_invalid_or_non_reducible(paths):
    with pytest.raises(ValueError):
        compile_canvas(*example(paths))


def test_direct_database_adapter(monkeypatch):
    from rbd import db, engine
    canvas, blocks, gates = example(["sA", "AB", "AC", "Bt", "Ct"])
    monkeypatch.setattr(db, "get_canvas", lambda _: canvas)
    monkeypatch.setattr(db, "list_blocks", lambda _: blocks)
    monkeypatch.setattr(db, "list_gates", lambda _: gates)
    class Session:
        def run(self, *args, **kwargs):
            return []
    raw = db._load_single(Session(), "TEST")
    tree = engine.build_tree(raw)
    r = tree.children[0].R(300)
    assert tree.R(300) == pytest.approx(r * (1-(1-r)**2))
