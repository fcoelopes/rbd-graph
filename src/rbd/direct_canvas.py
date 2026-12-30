"""Compile an editable two-terminal graph to the existing reliability tree."""
from collections import Counter
from graphlib import CycleError, TopologicalSorter


def _collapse_parallel_layers(before):
    """Replace a complete set of links between parallel stages with one join.

    A fan-out from every member of one stage to every member of the next is
    one shared junction, not a separate copy of each upstream component.
    The junction exists only while compiling; the saved canvas stays intact.
    """
    serial = 0
    while True:
        successors = {node: set() for node in before}
        for target, sources in before.items():
            for source in sources:
                successors[source].add(target)
        groups = {}
        for source, targets in successors.items():
            if source.startswith("terminal:") or len(targets) < 2:
                continue
            groups.setdefault(frozenset(targets), []).append(source)
        for targets, sources in groups.items():
            if len(sources) < 2 or any(set(before[target]) != set(sources) for target in targets):
                continue
            junction = f"junction:{serial}"
            while junction in before:
                serial += 1
                junction = f"junction:{serial}"
            before[junction] = sources
            for target in targets:
                before[target] = [junction]
            serial += 1
            break
        else:
            return


def compile_canvas(canvas, blocks, gates):
    start, end = "terminal:start", "terminal:end"
    assets = {"block:" + b["name"]: dict(b, kind="block") for b in blocks}
    joins = {"gate:" + g["name"]: g for g in gates}
    ids = [n.get("id") for n in canvas["nodes"] if isinstance(n, dict)]
    if not all(isinstance(i, str) for i in ids) or len(ids) != len(set(ids)):
        raise ValueError("IDs inválidos ou duplicados no diagrama.")
    junctions = {n["id"] for n in canvas["nodes"] if isinstance(n, dict)
                 and n.get("type") == "junction" and isinstance(n.get("id"), str)
                 and n["id"].startswith("junction:")}
    if not assets or set(ids) != {start, end, *assets, *joins, *junctions}:
        raise ValueError("Confira os ativos e votações do diagrama antes de calcular.")
    before = {i: [] for i in ids}
    outgoing = set()
    for edge in canvas["edges"]:
        if not isinstance(edge, dict):
            raise ValueError("Ligação inválida.")
        a, b = edge.get("source"), edge.get("target")
        if not isinstance(a, str) or not isinstance(b, str) or a not in before or b not in before:
            raise ValueError("Uma conexão aponta para um elemento ausente.")
        if a == end or b == start or a in before[b]:
            raise ValueError("Ligação duplicada ou terminal invertido.")
        before[b].append(a)
        outgoing.add(a)
    for gate_id, gate in joins.items():
        if gate.get("type") != "koon":
            continue
        k = gate.get("k")
        votes = [source for source in before[gate_id] if source != start]
        if start in before[gate_id]:
            raise ValueError(f"Votação {gate['name']}: ligue Início aos ativos dos ramos, não diretamente ao gate.")
        if not isinstance(k, int) or isinstance(k, bool) or k < 1:
            raise ValueError(f"Votação {gate['name']}: k deve ser um inteiro positivo.")
        if len(votes) < k:
            raise ValueError(
                f"Votação {gate['name']}: k={k} exige pelo menos {k} entradas distintas; "
                f"há {len(votes)}. Ligue mais ramos ao gate."
            )
    if any((i != start and not before[i]) or (i != end and i not in outgoing) for i in ids):
        raise ValueError("Ligue todos os elementos entre Início e Fim para calcular.")
    _collapse_parallel_layers(before)
    try:
        order = list(TopologicalSorter(before).static_order())
    except CycleError as exc:
        raise ValueError("Remova o ciclo antes de calcular.") from exc

    tree = {}
    reserved = {v["name"] for v in [*joins.values(), *assets.values()]}
    def group(kind, children, name=None, k=1):
        if not name:
            idx = len(tree)
            while f"RBD_AUTO_{idx}" in reserved:
                idx += 1
            name = f"RBD_AUTO_{idx}"
        reserved.add(name)
        tree[name] = dict(name=name, type=kind, k=k, children=children)
        return dict(kind="gate", name=name)

    def branch(parts):
        if not parts:
            raise ValueError("Há um desvio sem ativo. Revise os ramos.")
        return parts[0] if len(parts) == 1 else group("series", parts)

    # Shared prefix objects represent the same physical event upstream.
    paths = {start: []}
    for i in order[1:]:
        inputs = [paths[j] for j in before[i]]
        path = inputs[0].copy()
        if len(inputs) > 1 or i in joins:
            common = 0
            if len(inputs) > 1:
                for row in zip(*inputs):
                    if any(v is not row[0] for v in row):
                        break
                    common += 1
            spec = joins.get(i, {})
            kind = spec.get("type", "parallel")
            k = spec.get("k", 1) if kind == "koon" else 1
            if kind not in ("series", "parallel", "koon") or not 1 <= k <= len(inputs):
                raise ValueError("Confira o tipo e a quantidade de entradas da votação.")
            children = [branch(p[common:]) for p in inputs]
            path = path[:common] + [group(kind, children, spec.get("name"), k)]
        if i in assets:
            path.append(assets[i])
        paths[i] = path

    final = paths[end]
    if len(final) == 1 and final[0]["kind"] == "gate":
        root = final[0]["name"]
    else:
        root = group("series", final)["name"]
    # Reject bridge networks rather than evaluating shared events twice.
    counts = Counter((c["kind"], c["name"]) for g in tree.values() for c in g["children"])
    if any(n != 1 for n in counts.values()):
        raise ValueError("Ramos cruzados não são redutíveis a uma árvore série/paralelo.")
    return {"root_gate": {k: tree[root][k] for k in ("name", "type", "k")}, "gates": tree}
