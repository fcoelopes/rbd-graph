import json
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from rbd import db, engine, main, versions


def graph(kind="series", k=1):
    children = [dict(kind="block", name=name, repairable=True, repair_times=[4.],
                     ttf=[5., 12., last], suspended=[], repair_policy="minimal_repair",
                     repair_effectiveness_q=1., feasibility=.5, r_max=1.)
                for name, last in zip("ABC", [15., 25., 90.])]
    return dict(root_gate=dict(name="root"),
                gates={"root":dict(name="root", type=kind, k=k, children=children)})


def run_for(raw):
    result = engine.calc("S", raw, 20., bx=15., curve_ts=[10.,20.])
    return versions.freeze("S", raw, 20., 15., [10.,20.],
                           {"S":{"shared":[{"name":"Carga"}]}}, result)


@pytest.mark.parametrize("kind,k",[("series",1),("parallel",1),("koon",1),("koon",2),("koon",3)])
def test_reproduction_after_new_failure(kind,k):
    raw = graph(kind,k)
    run = run_for(raw)
    tx = MagicMock()
    tx.run.return_value.single.return_value = {"id":"v"}
    assert versions.store(tx,"S",run) == "v"
    params = tx.run.call_args.kwargs
    row = dict(payload=params["payload"], digest=params["digest"], original="A")
    raw["gates"]["root"]["children"][0]["ttf"].append(100.)
    tx.run.return_value.single.return_value = row
    frozen = versions.load(tx,"S","A","v")
    assert frozen["inputs"]["context"]["S"]["shared"][0]["name"] == "Carga"
    assert frozen["result"]["R"] != run_for(raw)["result"]["R"]
    replay = versions.replay(frozen)
    assert replay["matches"] and replay["same_runtime"]
    if kind == "koon" and k in (1,3):
        equivalent = run_for(graph("parallel" if k == 1 else "series"))
        assert replay["result"]["R"] == pytest.approx(equivalent["result"]["R"])
    row["digest"] = "corrupt"
    with pytest.raises(ValueError,match="integridade"):
        versions.load(tx,"S","A","v")


def test_nested_graph_and_mismatch():
    raw = graph("parallel")
    items = raw["gates"]["root"]["children"]
    raw["gates"]["branch"] = dict(type="series", children=items[1:])
    items[1:] = [dict(kind="gate",name="branch")]
    run = run_for(raw)
    assert versions.replay(run)["matches"]
    run["result"]["R"] = 0.
    assert not versions.replay(run)["matches"]


def test_record_atomic_deduplication(monkeypatch):
    monkeypatch.setattr(db,"system_exists",lambda s:True)
    monkeypatch.setattr(db,"load_graph",lambda s:graph())
    monkeypatch.setattr(db,"get_canvas",lambda s:{"version":4})
    session = MagicMock()
    tx = session.begin_transaction.return_value.__enter__.return_value
    monkeypatch.setattr(db,"session",lambda:session)
    session.__enter__.return_value = session
    writes = []
    monkeypatch.setattr(main.db_tsdb,"save_snapshots",lambda s,rows:writes.append(rows))
    tx.run.return_value.single.side_effect=[{"id":"v"},None]
    client=TestClient(main.app)
    for _ in range(2):
        assert client.get("/systems/S/calc?t=20").status_code==200
    assert len(writes)==1
    tx.commit.assert_called_once()
    stored = tx.run.call_args_list[1].kwargs
    assert stored["version"]=="v"
    assert len(stored["rows"])==3
    props=stored["rows"][0]["props"]
    assert props["beta_crow"]==json.loads(props["summary"])["beta"]
    assert tx.run.call_args_list[0].kwargs["digest"] == tx.run.call_args_list[2].kwargs["digest"]


def test_history_baseline_replay_no_side_effects(monkeypatch):
    run = run_for(graph())
    monkeypatch.setattr(db,"system_exists",lambda s:s=="S")
    monkeypatch.setattr(db,"session",MagicMock())
    for attr in ("save_prior","save_snapshots","load_graph"):
        monkeypatch.setattr(db,attr,MagicMock(side_effect=AssertionError(attr)))
    monkeypatch.setattr(versions,"load",lambda session,s,b,v:run if (s,b,v)==("S","A","v") else None)
    labels = []
    def mark(session,s,b,v,label):
        if labels:
            return None
        labels.append(label)
        return label
    monkeypatch.setattr(versions,"mark",mark)
    client=TestClient(main.app)
    path="/systems/S/blocks/A/versions/v"
    assert client.post(path+"/baseline",json={"name":"   "}).status_code==422
    assert client.post(path+"/baseline",json={"name":" Inicial "}).json()=={"baseline":"Inicial"}
    assert client.post(path+"/baseline",json={"name":"Outra"}).status_code==409
    assert client.get(path).json()["inputs"]["t"]==20.
    assert client.get(path.replace("/A/","/B/")).status_code==404
    assert client.get(path.replace("/S/","/X/")).status_code==404
    assert client.post(path+"/replay").json()["matches"]


def test_context_is_scoped():
    session=MagicMock()
    session.run.return_value=[dict(block="A",shared='[{"name":"X"}]',journal='{"events":[]}',
                                   links=["f"],mode="m",mode_journal='{"variables":[]}')]
    with versions.capture() as states:
        versions.capture_system(session,"S")
    versions.capture_system(session,"other")
    assert list(states)==["S"]
    assert states["S"]["blocks"]["A"]["modes"]["m"]=={"variables":[]}


def test_mixed_system_frozen_copy_and_fit_parameters():
    raw = graph()
    bearing = raw["gates"]["root"]["children"][1]
    bearing.update(model_type="non_repairable", repairable=False, repair_times=[],
                   repair_policy="perfect_repair", repair_effectiveness_q=0,
                   ttf=[10.,12.,35.,55.,60.,89.], suspended=[70.])
    frozen = run_for(raw)
    bearing["ttf"].append(105.)
    stored = frozen["inputs"]["graph"]["gates"]["root"]["children"][1]
    assert len(stored["ttf"]) == 6
    result = frozen["result"]["blocks_nr"][0]
    assert any(d["params"] for d in result["aicc_table"])
    assert versions.replay(json.loads(versions.encode(frozen)))["matches"]


def test_reference_history_is_bound_to_system_and_block():
    session = MagicMock()
    session.run.return_value = [dict(id="v",created="2027-01-01",baseline="Inicial",summary='{"beta":0.8}')]
    history = versions.history(session, "S", "B")
    assert history[0]["baseline"] == "Inicial"
    assert history[0]["beta"] == .8
    assert session.run.call_args.kwargs == dict(system="S",block="B")
