"""Mission survival and first crossing of a cumulative failure percentile."""
import math

from rbd.engine import _collect_nodes, build_tree_analytic


def bx(survival, percent):
    target = 1 - percent / 100
    low, high = 0., 1.
    for _ in range(100):
        if survival(high) <= target:
            break
        low, high = high, high * 2
    else:
        return None
    # Preserve the first crossing even for a jump or plateau.
    for _ in range(140):
        mid = (low + high) / 2
        if survival(mid) <= target:
            high = mid
        else:
            low = mid
        if high - low <= 1e-12 * high:
            break
    return high


def lifetime(raw, age, interval, x):
    if not (0 <= age < age + interval < math.inf and 0 < x < 100 and 1-x/100 < 1):
        raise ValueError("Verifique os tempos e o percentual Bx.")
    root = build_tree_analytic(raw)
    fixed, repairable = [], []
    _collect_nodes(root, fixed, repairable)

    def row(node):
        def survival(t):
            value = float(node.R(t))
            if not -1e-12 <= value <= 1 + 1e-12:
                raise ValueError(f"Curva inválida para {node.name}.")
            return min(1., max(0., value))

        start = survival(age)
        conditional = min(1., survival(age + interval) / start) if start else None
        return dict(name=node.name, survival=conditional,
                    failure=None if conditional is None else 1 - conditional,
                    bx=bx(survival, x))

    return dict(repairable=bool(repairable), rows=[row(root)] +
                [row(node) for node in fixed + repairable])
