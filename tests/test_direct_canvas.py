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


def test_consecutive_parallel_stages_share_each_component_once():
    links = ["sa", "sf", *(left + right for left in "af" for right in "bcd"),
             "be", "ce", "de", "et"]
    raw = compile_canvas(*example(links))
    root = raw["gates"][raw["root_gate"]["name"]]
    first, second, final = root["children"]
    assert root["type"] == "series"
    assert raw["gates"][first["name"]]["type"] == "parallel"
    assert [child["name"] for child in raw["gates"][first["name"]]["children"]] == ["a", "f"]
    assert raw["gates"][second["name"]]["type"] == "parallel"
    assert [child["name"] for child in raw["gates"][second["name"]]["children"]] == ["b", "c", "d"]
    assert final["name"] == "e"
    from rbd import engine
    tree = engine.build_tree(raw)
    single = tree.children[0].children[0].R(300)
    reliability = tree.R(300)
    assert reliability == pytest.approx((1 - (1 - single) ** 2) * (1 - (1 - single) ** 3) * single)


def test_explicit_junction_matches_dense_links_and_survives_layout_changes():
    dense = ["sa", "sf", *(left + right for left in "af" for right in "bcd"),
             "be", "ce", "de", "et"]
    junction = "junction:af"
    canvas, blocks, gates = example(["sa", "sf", "be", "ce", "de", "et"])
    canvas["nodes"].append({"id": junction, "type": "junction", "position": {"x": 500, "y": 400}})
    canvas["edges"].extend({"source": "block:" + name, "target": junction} for name in "af")
    canvas["edges"].extend({"source": junction, "target": "block:" + name} for name in "bcd")
    assert compile_canvas(canvas, blocks, gates) == compile_canvas(*example(dense))
    canvas["nodes"][-1]["position"] = {"x": 999, "y": 1}
    assert compile_canvas(canvas, blocks, gates) == compile_canvas(*example(dense))


def test_junction_must_have_valid_type_and_connections():
    canvas, blocks, gates = example(["sA", "At"])
    canvas["nodes"].append({"id": "junction:unused", "type": "junction"})
    with pytest.raises(ValueError, match="Ligue todos"):
        compile_canvas(canvas, blocks, gates)
    canvas["nodes"][-1]["type"] = "block"
    with pytest.raises(ValueError, match="Confira os ativos"):
        compile_canvas(canvas, blocks, gates)


def test_partial_crossing_is_still_rejected():
    links = ["sa", "sf", "ab", "ac", "fb", "bc", "be", "ce", "et"]
    with pytest.raises(ValueError, match="Ramos cruzados"):
        compile_canvas(*example(links))


def test_vote_and_positions():
    data = example(["sA", "sB", "sC", "Av", "Bv", "Cv", "vt"], 2)
    raw = compile_canvas(*data)
    assert raw["root_gate"] == dict(name="V", type="koon", k=2)
    data[0]["nodes"].reverse()
    for n in data[0]["nodes"]:
        n["position"] = {"x": 30, "y": 50}
    assert compile_canvas(*data) == raw


def test_vote_2_of_3_reliability():
    from rbd import engine

    raw = compile_canvas(*example(["sA", "sB", "sC", "Av", "Bv", "Cv", "vt"], 2))
    tree = engine.build_tree(raw)
    single = tree.children[0].R(300)
    assert tree.R(300) == pytest.approx(3 * single**2 - 2 * single**3)


@pytest.mark.parametrize("paths, error", [
    (["sA", "Av", "vt"], "k=2 exige pelo menos 2 entradas"),
    (["sA", "Av", "sv", "vt"], "não diretamente ao gate"),
])
def test_vote_requires_distinct_functional_inputs(paths, error):
    with pytest.raises(ValueError, match=error):
        compile_canvas(*example(paths, 2))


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
