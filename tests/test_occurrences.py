import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from rbd import occurrences as o
from rbd.main import app


def state(**kwargs):
    return dict(dict(model="repairable_crow", end=None, journal=None, shared=None, links=None,
                     times=[10, 10], suspended=[15], repairs=[7]), **kwargs)


def apply(row, old, data):
    write = o.changes(row, old, o.Journal.model_validate(data))
    return {**row, **write}


def test_legacy_batch_append_edit_and_reload():
    row = state()
    old = o.read_state(row, "A")
    assert old.events[0].id != old.events[1].id
    assert all(e.ttr is None for e in old.events)
    data = old.model_dump()
    data["events"].append(dict(id=uuid4(), time=5, ttr=2, code="LUB", kind="BD", fef=0))
    row = apply(row, old, data)
    assert row["times"] == [10, 10, 5] and row["repairs"] == [7, 2]
    assert row["process"] == "fitted_ttr"
    row["times"].append(9)
    saved = o.read_state(row, "renamed")
    assert saved.events[2].id == data["events"][2]["id"]
    assert saved.events[3].time == 9
    data = saved.model_dump()
    data["events"][2]["ttr"] = 4
    assert apply(row, saved, data)["repairs"] == [7, 4]
    data["events"][2]["ttr"] = None
    assert apply(row, saved, data)["repairs"] == [7]


def test_first_failure_no_optional_fields():
    row = state(times=[], repairs=[])
    old = o.read_state(row, "A")
    saved = apply(row, old, dict(revision=old.revision, events=[dict(id=uuid4(), time=1)], variables=[]))
    assert saved["times"] == [1] and saved["process"] == "unknown"


def test_stale_or_reordered():
    row = state()
    old = o.read_state(row, "A")
    with pytest.raises(o.Conflict):
        o.changes(row, old, old.model_copy(update={"revision":"stale"}))
    with pytest.raises(o.Conflict):
        o.changes(row, old, old.model_copy(update={"events":old.events[::-1]}))


def test_end_and_fef():
    row = state(end=20)
    old = o.read_state(row, "A")
    data = old.model_dump()
    data["events"][0].update(time=11)
    with pytest.raises(ValueError, match="exposição"):
        apply(row, old, data)
    data["events"][0].update(time=10, kind="BC", code="X", fef=.5)
    with pytest.raises(ValueError, match="FEF"):
        apply(row, old, data)


def test_variables_preserve_scope_and_censoring():
    row = state()
    old = o.read_state(row, "A")
    data = old.model_dump()
    data["variables"] = [
        dict(name="Marca", kind="category", basis="fixed", scope="local", readings=[dict(value="ABC")]),
        dict(name="Carga", kind="numeric", basis="interval", scope="system",
             readings=[dict(start=0, stop=9, value="80,5"), dict(start=9, stop=21, value="70")]),
        dict(name="Turno", kind="binary", basis="observation", scope="local",
             readings=[dict(observation=1,value="0"),dict(observation=1,censored=True,value="1")])]
    result = apply(row, old, data)
    assert result["protected"] == 1
    assert len(json.loads(result["journal"])["variables"]) == 2
    assert o.read_state(state(shared=result["shared"]), "B").variables[0].name == "Carga"
    data["variables"][2]["readings"][1]["observation"] = 2
    with pytest.raises(ValueError, match="inexistente"):
        apply(row, old, data)


@pytest.mark.parametrize("kind,basis,readings", [
    ("numeric","fixed",[dict(value="NaN")]),
    ("binary","fixed",[dict(value="2")]),
    ("category","interval",[dict(value="A",start=0,stop=3),dict(value="B",start=2,stop=4)]),
    ("category","observation",[dict(value="A",observation=1)]*2),
])
def test_reject_invalid_variables(kind,basis,readings):
    with pytest.raises(ValueError):
        o.Variable(name="X", scope="local", kind=kind, basis=basis, readings=readings)


def test_routes(monkeypatch):
    monkeypatch.setattr(o.db,"system_exists",lambda _:True)
    old=o.read_state(state(),"A")
    def run(system,block,mode,body):
        assert (system,block,mode)==("S","B","X")
        if body and body.revision!=old.revision:
            raise o.Conflict("desatualizado")
        return old
    monkeypatch.setattr(o,"access",run)
    client=TestClient(app)
    path="/systems/S/blocks/B/occurrences?mode=X"
    payload=client.get(path).json()
    assert payload==old.model_dump(mode="json")
    assert client.put(path,json=payload).status_code==204
    payload["revision"]="stale"
    assert client.put(path,json=payload).status_code==409


def test_repair_links_across_modes_and_bulk_append():
    row = state(model="repairable_failure_modes")
    a = o.read_state(row, "a")
    data = a.model_dump()
    data["events"][0]["ttr"] = 2
    row = apply(row, a, data)
    # A second mode shares the repair history but has its own failure times.
    row_b = {**row, "times": [5], "journal": None, "repairs": [7, 2, 9]}
    b = o.read_state(row_b, "b")
    data = b.model_dump()
    data["events"][0]["ttr"] = 3
    row_b = apply(row_b, b, data)
    assert row_b["repairs"] == [7, 2, 9, 3]
    row.update(links=row_b["links"], repairs=row_b["repairs"])
    a = o.read_state(row, "a")
    data = a.model_dump()
    data["events"][0]["ttr"] = None
    assert apply(row, a, data)["repairs"] == [7, 9, 3]


def test_transaction_commit_only_on_valid_revision(monkeypatch):
    from unittest.mock import MagicMock
    session = MagicMock()
    tx = session.begin_transaction.return_value.__enter__.return_value
    tx.run.return_value.single.return_value = state(model=None, repairable=False, has_modes=True, repairs=[])
    monkeypatch.setattr(o.db, "session", lambda: session)
    session.__enter__.return_value = session
    journal = o.access("S", "B", "M")
    with pytest.raises(o.Conflict):
        o.access("S", "B", "M", journal.model_copy(update={"revision":"other"}))
    tx.commit.assert_not_called()
    o.access("S", "B", "M", journal)
    tx.commit.assert_called_once()
    assert tx.run.call_args.kwargs["times"] == [10, 10]
    assert tx.run.call_args.kwargs["mode"] == "M"
    assert tx.run.call_args.kwargs["process"] == "none"
