"""
diagram.py — Gerador de diagrama RBD em SVG

Padrão IEC 61078: retângulos conectados por linhas.
- Série    → blocos alinhados horizontalmente
- Paralelo → blocos empilhados verticalmente com trilhos de entrada/saída
- Koon     → como paralelo com label k/n

Layout adaptativo:
- Dimensões calculadas a partir da topologia
- Nome do componente acima do retângulo
- Distribuição dentro do retângulo
- Métricas resumidas abaixo do retângulo
- Colorização por R(t): verde ≥ 0.90, amarelo 0.70–0.90, vermelho < 0.70
"""
from __future__ import annotations

from html import escape
from dataclasses import dataclass, field

from rbd.reliability_palette import (
    GREEN, YELLOW, RED, FILL_GREEN, FILL_YELLOW, FILL_RED, reliability_colors,
)


# ─────────────────────────────────────────────────────────────────────────────
# CONSTANTES DE LAYOUT
# ─────────────────────────────────────────────────────────────────────────────

BOX_W        = 140   # largura do retângulo
BOX_H        = 70    # altura do retângulo (maior para acomodar 2 linhas dentro do bloco)
METRICS_H    = 36    # altura da área de métricas abaixo do box
CELL_H       = BOX_H + METRICS_H + 20  # altura total da célula (nome acima + box + métricas + margens)
H_GAP        = 60    # espaçamento horizontal entre células
V_GAP        = 24    # espaçamento vertical entre células em paralelo
MARGIN       = 48    # margem externa do diagrama
RAIL_H       = 16    # altura das linhas de barramento paralelo acima/abaixo

# Cores por faixa de R(t)
COLOR_GREEN  = GREEN
COLOR_YELLOW = YELLOW
COLOR_RED    = RED
COLOR_FILL_G = FILL_GREEN
COLOR_FILL_Y = FILL_YELLOW
COLOR_FILL_R = FILL_RED
COLOR_WIRE   = "#4a5568"
COLOR_GATE   = "#6b7280"
COLOR_SYS    = "#1e3a5f"


def _r_color(r: float) -> tuple[str, str]:
    """Retorna (stroke_color, fill_color) para um dado R(t)."""
    return reliability_colors(r)

def _dist_short(dist_str: str) -> str:
    """Abrevia o nome da distribuição para caber no box."""
    s = dist_str
    for long, short in [
        ("Lognormal", "LN"),
        ("Weibull", "W"),
        ("Normal", "N"),
        ("Exponential", "Exp"),
        ("CrowAMSAA", "NHPP"),
    ]:
        s = s.replace(long, short)
    # Trunca se ainda longo
    if len(s) > 28:
        s = s[:25] + "…"
    return s


def _distribution_lines(dist_str: str) -> list[str]:
    """Organiza nome e parâmetros do ajuste em duas linhas legíveis."""
    label = _dist_short(dist_str)
    if "(" in label and label.endswith(")"):
        name, raw_params = label.split("(", 1)
        params = [part.strip() for part in raw_params[:-1].split(",") if part.strip()]
        if len(params) == 1:
            return [name.strip(), params[0]]
        if len(params) == 2:
            return [f"{name.strip()} {params[0]}", params[1]]
    return _wrap_two_lines(label, max_len=18)


def _wrap_two_lines(text: str, max_len: int = 22) -> list[str]:
    """Quebra um texto em até duas linhas para uso dentro do bloco."""
    s = " ".join(text.split())
    if len(s) <= max_len:
        return [s]

    # Prefere quebrar em separadores naturais.
    preferred_breaks = [", ", "; ", " | ", " λ", " β", " η", " γ"]
    best_idx = -1
    best_score = 10**9
    for token in preferred_breaks:
        start = 0
        while True:
            idx = s.find(token, start)
            if idx == -1:
                break
            split_at = idx + (0 if token.startswith(" ") else len(token.rstrip()))
            line1 = s[:split_at].rstrip(" ,;|")
            line2 = s[split_at:].lstrip(" ,;|")
            if line1 and line2 and len(line1) <= max_len + 6 and len(line2) <= max_len + 6:
                score = abs(len(line1) - len(line2))
                if score < best_score:
                    best_score = score
                    best_idx = split_at
            start = idx + 1

    # Se não encontrar um bom separador, quebra perto do meio em espaço.
    if best_idx == -1:
        mid = len(s) // 2
        spaces = [i for i, ch in enumerate(s) if ch == " "]
        if spaces:
            best_idx = min(spaces, key=lambda i: abs(i - mid))
        else:
            best_idx = mid

    line1 = s[:best_idx].rstrip(" ,;|")
    line2 = s[best_idx:].lstrip(" ,;|")

    if not line1:
        line1 = s[:max_len]
        line2 = s[max_len:]

    # Garante no máximo duas linhas e evita excesso visual.
    if len(line2) > max_len + 8:
        line2 = line2[:max_len + 5].rstrip() + "…"

    return [line1, line2] if line2 else [line1]


# ─────────────────────────────────────────────────────────────────────────────
# ÁRVORE DE NÓS DE LAYOUT
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class LayoutNode:
    """Nó na árvore de layout — pode ser bloco ou gate."""
    kind:     str           # "block" | "series" | "parallel" | "koon"
    name:     str
    k:        int = 1
    children: list["LayoutNode"] = field(default_factory=list)

    # Métricas do bloco (preenchidas pela função de enrichment)
    R_t:      float = 1.0
    mttf:     float = 0.0
    dist_str: str   = ""
    repairable: bool = False
    availability: float | None = None

    # Dimensões calculadas pelo layout engine
    width:    float = 0.0
    height:   float = 0.0

    # Posição do centro de entrada/saída (calculada pelo posicionador)
    cx:       float = 0.0   # centro X do nó
    cy:       float = 0.0   # centro Y do nó
    x_in:     float = 0.0   # ponto de entrada (esquerda)
    x_out:    float = 0.0   # ponto de saída (direita)
    y_mid:    float = 0.0   # linha média de conexão


def _build_layout_tree(raw: dict) -> LayoutNode:
    """Constrói a árvore de layout a partir do raw do grafo."""
    gates = raw.get("gates", {})
    root_name = raw["root_gate"]["name"]

    def _parse(name: str) -> LayoutNode:
        g = gates[name]
        node = LayoutNode(
            kind=g["type"],
            name=name,
            k=g.get("k", 1),
        )
        for child in g.get("children", []):
            if child["kind"] == "block":
                node.children.append(LayoutNode(
                    kind        = "block",
                    name        = child["name"],
                    repairable  = child.get("repairable", False),
                ))
            elif child["kind"] == "gate":
                node.children.append(_parse(child["name"]))
        return node

    return _parse(root_name)


def _enrich_tree(node: LayoutNode, metrics: dict[str, dict]) -> None:
    """Preenche métricas nos nós folha (blocos) a partir do dict de métricas."""
    if node.kind == "block":
        m = metrics.get(node.name, {})
        node.R_t          = m.get("R_t", 1.0)
        node.mttf         = m.get("mttf", 0.0)
        node.dist_str     = m.get("dist_str", "")
        node.availability = m.get("availability", None)
    for child in node.children:
        _enrich_tree(child, metrics)


# ─────────────────────────────────────────────────────────────────────────────
# CÁLCULO DE DIMENSÕES
# ─────────────────────────────────────────────────────────────────────────────

def _calc_dimensions(node: LayoutNode) -> None:
    """
    Calcula recursivamente width e height de cada nó.
    Folha (bloco): BOX_W × CELL_H
    Série: soma das larguras + gaps
    Paralelo/koon: max largura, soma das alturas + gaps
    """
    if node.kind == "block":
        node.width  = BOX_W
        node.height = CELL_H
        return

    for child in node.children:
        _calc_dimensions(child)

    if node.kind == "series":
        node.width  = sum(c.width for c in node.children) + H_GAP * (len(node.children) - 1)
        node.height = max(c.height for c in node.children) + RAIL_H * 2
    else:  # parallel | koon
        node.width  = max(c.width for c in node.children) + H_GAP * 2
        node.height = (sum(c.height for c in node.children)
                       + V_GAP * (len(node.children) - 1)
                       + RAIL_H * 2)


# ─────────────────────────────────────────────────────────────────────────────
# POSICIONAMENTO
# ─────────────────────────────────────────────────────────────────────────────

def _position_tree(node: LayoutNode, x: float, y: float) -> None:
    """
    Posiciona recursivamente cada nó.
    (x, y) é o canto superior esquerdo da área do nó.
    """
    node.cx = x + node.width / 2
    node.cy = y + node.height / 2

    if node.kind == "block":
        node.x_in  = x
        node.x_out = x + node.width
        node.y_mid = node.cy   # centro vertical do retângulo
        return

    if node.kind == "series":
        node.x_in  = x
        node.x_out = x + node.width
        node.y_mid = y + node.height / 2

        cx    = x
        mid_y = y + node.height / 2
        for child in node.children:
            child_y = mid_y - child.height / 2
            _position_tree(child, cx, child_y)
            # Alinha y_mid do filho à linha de série
            child.y_mid = mid_y
            cx += child.width + H_GAP

    else:  # parallel | koon
        node.x_in  = x
        node.x_out = x + node.width
        node.y_mid = y + node.height / 2

        inner_x = x + H_GAP
        cy = y + RAIL_H
        for child in node.children:
            _position_tree(child, inner_x, cy)
            cy += child.height + V_GAP


# ─────────────────────────────────────────────────────────────────────────────
# RENDERIZAÇÃO SVG
# ─────────────────────────────────────────────────────────────────────────────

def _render_node(node: LayoutNode, lines: list[str], t: float) -> None:
    """Renderiza recursivamente o nó no SVG."""

    if node.kind == "block":
        _render_block(node, lines, t)
        return

    if node.kind == "series":
        _render_series(node, lines, t)
    else:
        _render_parallel(node, lines, t)


def _render_block(node: LayoutNode, lines: list[str], t: float) -> None:
    x     = node.x_in
    y     = node.cy - BOX_H / 2
    w     = BOX_W
    h     = BOX_H
    stroke, fill = _r_color(node.R_t)

    mx = x + w / 2

    # Nome do componente acima do retângulo
    name_display = node.name.replace("_", " ")
    if len(name_display) > 26:
        name_display = name_display[:20] + "…"
    name_display = escape(name_display)
    lines.append(
        f'<text x="{mx:.1f}" y="{y - 8:.1f}" '
        f'text-anchor="middle" font-family="\'IBM Plex Mono\', monospace" '
        f'font-size="13" font-weight="700" fill="{COLOR_SYS}">'
        f'{name_display}</text>'
    )

    # Retângulo principal
    lines.append(
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{w}" height="{h}" '
        f'rx="6" ry="6" '
        f'style="fill:{fill};stroke:{stroke};stroke-width:2"/>'
    )

    # Distribuição dentro do retângulo, com quebra em até duas linhas
    dist_lines = _distribution_lines(node.dist_str) if node.dist_str else ["—"]
    if len(dist_lines) == 1:
        dist_y_positions = [y + h/2 + 4]
    else:
        dist_y_positions = [y + h/2 - 5, y + h/2 + 12]

    for part, yy in zip(dist_lines, dist_y_positions):
        # SVG usa fonte proporcional no PDF; ajuste proporcional evita texto fora do box.
        font_size = min(12.0, (w - 16) / max(len(part) * 0.65, 1))
        lines.append(
            f'<text x="{mx:.1f}" y="{yy:.1f}" '
            f'text-anchor="middle" font-family="Arial, Helvetica, sans-serif" '
            f'font-size="{font_size:.1f}" font-weight="600" fill="#4a5568">{escape(part)}</text>'
        )

    # Métricas abaixo do retângulo
    my0 = y + h + 14

    if node.repairable and node.availability is not None:
        metric_label = f"A = {node.availability*100:.2f}%"
    elif node.mttf > 0:
        metric_label = f"MTTF {node.mttf:,.0f}h".replace(",", ".")
    else:
        metric_label = "MTTF —"
    metric_label = escape(metric_label)
    lines.append(
        f'<text x="{mx:.1f}" y="{my0:.1f}" '
        f'text-anchor="middle" font-family="\'IBM Plex Mono\', monospace" '
        f'font-size="11" fill="#4a5568">{metric_label}</text>'
    )

    r_label = escape(f"R({t:.0f}h) = {node.R_t*100:.2f}%")
    lines.append(
        f'<text x="{mx:.1f}" y="{my0 + 14:.1f}" '
        f'text-anchor="middle" font-family="\'IBM Plex Mono\', monospace" '
        f'font-size="11" font-weight="600" fill="{stroke}">{r_label}</text>'
    )


def _render_series(node: LayoutNode, lines: list[str], t: float) -> None:
    """Renderiza um gate série — fio horizontal conectando os filhos."""
    mid_y = node.y_mid

    # Renderiza filhos e conecta com fio
    prev_x_out = node.x_in
    for i, child in enumerate(node.children):
        # Fio de entrada até o filho
        lines.append(
            f'<line x1="{prev_x_out:.1f}" y1="{mid_y:.1f}" '
            f'x2="{child.x_in:.1f}" y2="{child.y_mid:.1f}" '
            f'style="stroke:{COLOR_WIRE};stroke-width:2"/>'
        )
        _render_node(child, lines, t)
        prev_x_out = child.x_out

    # Fio de saída do último filho
    lines.append(
        f'<line x1="{prev_x_out:.1f}" y1="{mid_y:.1f}" '
        f'x2="{node.x_out:.1f}" y2="{mid_y:.1f}" '
        f'style="stroke:{COLOR_WIRE};stroke-width:2"/>'
    )


def _render_parallel(node: LayoutNode, lines: list[str], t: float) -> None:
    """
    Renderiza um gate paralelo — trilho vertical de entrada e saída,
    fios horizontais para cada filho.
    """
    x_in_rail  = node.x_in  + H_GAP / 2
    x_out_rail = node.x_out - H_GAP / 2

    # Calcula extensão vertical dos trilhos
    y_top    = node.children[0].y_mid
    y_bottom = node.children[-1].y_mid

    # Trilho vertical de entrada
    lines.append(
        f'<line x1="{x_in_rail:.1f}" y1="{y_top:.1f}" '
        f'x2="{x_in_rail:.1f}" y2="{y_bottom:.1f}" '
        f'style="stroke:{COLOR_WIRE};stroke-width:2"/>'
    )
    # Trilho vertical de saída
    lines.append(
        f'<line x1="{x_out_rail:.1f}" y1="{y_top:.1f}" '
        f'x2="{x_out_rail:.1f}" y2="{y_bottom:.1f}" '
        f'style="stroke:{COLOR_WIRE};stroke-width:2"/>'
    )

    # Fio de entrada do nó pai até o trilho
    lines.append(
        f'<line x1="{node.x_in:.1f}" y1="{node.y_mid:.1f}" '
        f'x2="{x_in_rail:.1f}" y2="{node.y_mid:.1f}" '
        f'style="stroke:{COLOR_WIRE};stroke-width:2"/>'
    )
    # Fio de saída do trilho até o nó pai
    lines.append(
        f'<line x1="{x_out_rail:.1f}" y1="{node.y_mid:.1f}" '
        f'x2="{node.x_out:.1f}" y2="{node.y_mid:.1f}" '
        f'style="stroke:{COLOR_WIRE};stroke-width:2"/>'
    )

    # Label koon se aplicável
    if node.kind == "koon":
        lx = x_in_rail - 4
        ly = node.y_mid - 6
        lines.append(
            f'<text x="{lx:.1f}" y="{ly:.1f}" '
            f'text-anchor="end" font-family="\'IBM Plex Mono\', monospace" '
            f'font-size="11" fill="{COLOR_GATE}">{node.k}/n</text>'
        )

    # Renderiza cada filho com fios horizontais
    for child in node.children:
        lines.append(
            f'<line x1="{x_in_rail:.1f}" y1="{child.y_mid:.1f}" '
            f'x2="{child.x_in:.1f}" y2="{child.y_mid:.1f}" '
            f'style="stroke:{COLOR_WIRE};stroke-width:2"/>'
        )
        _render_node(child, lines, t)
        lines.append(
            f'<line x1="{child.x_out:.1f}" y1="{child.y_mid:.1f}" '
            f'x2="{x_out_rail:.1f}" y2="{child.y_mid:.1f}" '
            f'style="stroke:{COLOR_WIRE};stroke-width:2"/>'
        )


# ─────────────────────────────────────────────────────────────────────────────
# LEGENDA
# ─────────────────────────────────────────────────────────────────────────────

def _render_legend(lines: list[str], x: float, y: float, R_sys: float, t: float,
                   system_name: str) -> float:
    """Renderiza legenda de cores e info do sistema. Retorna altura usada."""
    lh = 24
    pad = 16

    # Fundo da legenda
    legend_w = 390
    legend_h = lh * 5 + pad * 2
    lines.append(
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{legend_w}" height="{legend_h:.1f}" '
        f'rx="6" fill="#f8fafc" stroke="#e2e8f0" stroke-width="1"/>'
    )

    ty = y + pad + lh * 0.7
    lines.append(
        f'<text x="{x + pad:.1f}" y="{ty:.1f}" '
        f'font-family="\'IBM Plex Mono\', monospace" font-size="15" '
        f'font-weight="700" fill="{COLOR_SYS}">Sistema: {escape(system_name)}</text>'
    )
    ty += lh
    stroke_sys, _ = _r_color(R_sys)
    lines.append(
        f'<text x="{x + pad:.1f}" y="{ty:.1f}" '
        f'font-family="\'IBM Plex Mono\', monospace" font-size="15" '
        f'fill="{stroke_sys}">R_sistema(t={t:.0f}h) = {R_sys*100:.2f}%</text>'
    )
    ty += lh * 1.3

    # Faixas de cor
    for label, color, fill in [
        ("R ≥ 0.90  — Confiável", COLOR_GREEN,  COLOR_FILL_G),
        ("R ≥ 0.70  — Atenção",   COLOR_YELLOW, COLOR_FILL_Y),
        ("R < 0.70  — Crítico",   COLOR_RED,    COLOR_FILL_R),
    ]:
        lines.append(
            f'<rect x="{x + pad:.1f}" y="{ty - 9:.1f}" width="12" height="12" '
            f'rx="2" style="fill:{fill};stroke:{color};stroke-width:1.5"/>'
        )
        lines.append(
            f'<text x="{x + pad + 18:.1f}" y="{ty:.1f}" '
            f'font-family="\'IBM Plex Mono\', monospace" font-size="14" '
            f'fill="#374151">{escape(label)}</text>'
        )
        ty += lh

    return legend_h


# ─────────────────────────────────────────────────────────────────────────────
# RENDERIZAÇÃO A PARTIR DO CANVAS SALVO
# ─────────────────────────────────────────────────────────────────────────────

def _num(value, fallback: float) -> float:
    return float(value) if isinstance(value, (int, float)) else fallback


def _node_pos(node: dict) -> tuple[float, float]:
    pos = node.get("position") if isinstance(node.get("position"), dict) else {}
    return _num(pos.get("x"), 0.0), _num(pos.get("y"), 0.0)


def _node_size(node: dict, default_w: float, default_h: float) -> tuple[float, float]:
    style = node.get("style") if isinstance(node.get("style"), dict) else {}
    return _num(style.get("width"), default_w), _num(style.get("height"), default_h)


def _node_label(node: dict) -> str:
    data = node.get("data") if isinstance(node.get("data"), dict) else {}
    return str(data.get("label") or node.get("id") or "")


def _node_entity_type(node: dict) -> str:
    data = node.get("data") if isinstance(node.get("data"), dict) else {}
    return str(data.get("entityType") or "")


def _gate_type(raw: dict, gate_name: str) -> str:
    gate = (raw.get("gates") or {}).get(gate_name) or {}
    gate_type = gate.get("type") or "gate"
    if gate_type == "koon":
        return f"{gate.get('k', 1)}/N"
    return str(gate_type).upper()


def _canvas_bounds(nodes: list[dict]) -> tuple[float, float, float, float]:
    if not nodes:
        return 0.0, 0.0, 900.0, 520.0
    min_x, min_y, max_x, max_y = float("inf"), float("inf"), float("-inf"), float("-inf")
    for node in nodes:
        entity = _node_entity_type(node)
        default_w, default_h = (420.0, 240.0) if entity == "system" else ((240.0, 126.0) if entity == "gate" else (160.0, 84.0))
        x, y = _node_pos(node)
        w, h = _node_size(node, default_w, default_h)
        min_x = min(min_x, x)
        min_y = min(min_y, y)
        max_x = max(max_x, x + w)
        max_y = max(max_y, y + h)
    return min_x, min_y, max_x, max_y


def _endpoint(node: dict, side: str, offset_x: float, offset_y: float) -> tuple[float, float]:
    entity = _node_entity_type(node)
    default_w, default_h = (420.0, 240.0) if entity == "system" else ((240.0, 126.0) if entity == "gate" else (160.0, 84.0))
    x, y = _node_pos(node)
    w, h = _node_size(node, default_w, default_h)
    x -= offset_x
    y -= offset_y
    if side == "left":
        return x, y + h / 2
    return x + w, y + h / 2


def _render_canvas_block(lines: list[str], node: dict, metrics: dict[str, dict], t: float,
                         offset_x: float, offset_y: float) -> None:
    name = _node_label(node)
    x, y = _node_pos(node)
    w, h = _node_size(node, 160.0, 84.0)
    x -= offset_x
    y -= offset_y
    m = metrics.get(name, {})
    r_value = float(m.get("R_t", 1.0))
    stroke, fill = _r_color(r_value)
    title_h = 32

    lines.append(
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="7" '
        f'fill="{fill}" stroke="{stroke}" stroke-width="2.3"/>'
    )
    lines.append(
        f'<line x1="{x:.1f}" y1="{y + title_h:.1f}" x2="{x + w:.1f}" y2="{y + title_h:.1f}" '
        f'stroke="#cbd5e1" stroke-width="1.2"/>'
    )
    lines.append(
        f'<text x="{x + 14:.1f}" y="{y + 22:.1f}" font-size="17" font-weight="700" '
        f'fill="{COLOR_SYS}">{escape(name)}</text>'
    )
    dist = escape(_dist_short(str(m.get("dist_str") or "non_repairable")))
    lines.append(
        f'<text x="{x + 14:.1f}" y="{y + 52:.1f}" font-size="13" fill="#334155">{dist}</text>'
    )
    metric = f"MTTF {float(m.get('mttf') or 0):,.0f} h".replace(",", ".") if m.get("mttf") else "MTTF —"
    lines.append(
        f'<text x="{x + 14:.1f}" y="{y + 70:.1f}" font-size="12" fill="#475569">{escape(metric)}</text>'
    )
    lines.append(
        f'<text x="{x + w - 14:.1f}" y="{y + 70:.1f}" text-anchor="end" font-size="12" '
        f'font-weight="700" fill="{stroke}">R({t:.0f}h) {r_value*100:.1f}%</text>'
    )


def _render_canvas_gate(lines: list[str], node: dict, raw: dict, offset_x: float, offset_y: float) -> None:
    name = _node_label(node)
    gate_name = name or str(node.get("id", "")).split(":", 1)[-1]
    x, y = _node_pos(node)
    w, h = _node_size(node, 240.0, 126.0)
    x -= offset_x
    y -= offset_y
    header_h = 38
    lines.append(
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="8" '
        f'fill="#f8fafc" stroke="#5b86ff" stroke-width="2.2"/>'
    )
    lines.append(
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{header_h:.1f}" rx="8" '
        f'fill="#e9f1ff" stroke="none"/>'
    )
    lines.append(
        f'<line x1="{x:.1f}" y1="{y + header_h:.1f}" x2="{x + w:.1f}" y2="{y + header_h:.1f}" '
        f'stroke="#5b86ff" stroke-width="1.4"/>'
    )
    lines.append(
        f'<text x="{x + 14:.1f}" y="{y + 24:.1f}" font-size="14" fill="#475569">{escape(_gate_type(raw, gate_name))}</text>'
    )
    lines.append(
        f'<text x="{x + w - 14:.1f}" y="{y + 24:.1f}" text-anchor="end" font-size="14" '
        f'font-weight="700" fill="{COLOR_SYS}">{escape(gate_name)}</text>'
    )


def _render_canvas_system(lines: list[str], node: dict, offset_x: float, offset_y: float) -> None:
    label = _node_label(node)
    x, y = _node_pos(node)
    w, h = _node_size(node, 420.0, 240.0)
    x -= offset_x
    y -= offset_y
    header_h = 46
    lines.append(
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="10" '
        f'fill="#f4fbf7" stroke="{COLOR_GREEN}" stroke-width="2.4"/>'
    )
    lines.append(
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{header_h:.1f}" rx="10" '
        f'fill="#e7f7ee" stroke="none"/>'
    )
    lines.append(
        f'<line x1="{x:.1f}" y1="{y + header_h:.1f}" x2="{x + w:.1f}" y2="{y + header_h:.1f}" '
        f'stroke="{COLOR_GREEN}" stroke-width="1.4"/>'
    )
    lines.append(
        f'<text x="{x + 18:.1f}" y="{y + 29:.1f}" font-size="15" fill="{COLOR_GREEN}">SISTEMA</text>'
    )
    lines.append(
        f'<text x="{x + w - 18:.1f}" y="{y + 29:.1f}" text-anchor="end" font-size="15" '
        f'font-weight="700" fill="{COLOR_SYS}">{escape(label)}</text>'
    )


def generate_rbd_svg_from_canvas(
    system_name: str,
    raw: dict,
    canvas: dict,
    t: float,
    metrics: dict[str, dict],
    R_sys: float = 1.0,
) -> str | None:
    nodes = [node for node in (canvas.get("nodes") or []) if isinstance(node, dict)]
    edges = [edge for edge in (canvas.get("edges") or []) if isinstance(edge, dict)]
    drawable = [node for node in nodes if _node_entity_type(node) in {"system", "gate", "block", "systemRef"}]
    if not drawable:
        return None

    min_x, min_y, max_x, max_y = _canvas_bounds(drawable)
    offset_x = min_x - MARGIN
    offset_y = min_y - MARGIN
    legend_h_est = 170
    canvas_w = max_x - min_x + MARGIN * 2
    canvas_h = max_y - min_y + MARGIN * 2 + legend_h_est
    lines: list[str] = [
        f'<svg width="{canvas_w:.0f}" height="{canvas_h:.0f}" viewBox="0 0 {canvas_w:.0f} {canvas_h:.0f}" '
        f'xmlns="http://www.w3.org/2000/svg" style="background:#ffffff;font-family:Arial,Helvetica,sans-serif">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{MARGIN:.1f}" y="{MARGIN * 0.65:.1f}" font-size="18" font-weight="700" fill="{COLOR_SYS}">'
        f'RBD — {escape(system_name)}</text>',
    ]

    node_by_id = {str(node.get("id")): node for node in drawable}

    for node in drawable:
        if _node_entity_type(node) == "system":
            _render_canvas_system(lines, node, offset_x, offset_y)

    for edge in edges:
        source = node_by_id.get(str(edge.get("source")))
        target = node_by_id.get(str(edge.get("target")))
        if not source or not target:
            continue
        x1, y1 = _endpoint(source, "right", offset_x, offset_y)
        x2, y2 = _endpoint(target, "left", offset_x, offset_y)
        mid_x = (x1 + x2) / 2
        lines.append(
            f'<path d="M {x1:.1f} {y1:.1f} L {mid_x:.1f} {y1:.1f} L {mid_x:.1f} {y2:.1f} L {x2:.1f} {y2:.1f}" '
            f'fill="none" stroke="{COLOR_WIRE}" stroke-width="2.2"/>'
        )

    for node in drawable:
        if _node_entity_type(node) == "gate":
            _render_canvas_gate(lines, node, raw, offset_x, offset_y)

    for node in drawable:
        if _node_entity_type(node) == "block":
            _render_canvas_block(lines, node, metrics, t, offset_x, offset_y)

    _render_legend(lines, MARGIN, max_y - min_y + MARGIN + 24, R_sys, t, system_name)
    lines.append("</svg>")
    return "\n".join(lines)


def raw_ordered_by_canvas(raw: dict, canvas: dict) -> dict | None:
    """Interpreta uma cadeia de gates conectados no canvas como estágios em série.

    Mantém os blocos locais de cada gate. Se as ligações entre gates não formarem
    uma única cadeia, preserva a topologia do grafo ao retornar None.
    """
    nodes = [node for node in (canvas.get("nodes") or []) if isinstance(node, dict)]
    if not nodes:
        return None

    raw_gates = raw.get("gates") or {}
    gate_nodes = [
        node for node in nodes
        if _node_entity_type(node) == "gate" and str(node.get("id", "")).startswith("gate:")
    ]
    if not gate_nodes:
        return None

    if any(str(node.get("parentId") or "").startswith("gate:") for node in gate_nodes):
        return None

    # Um bloco pode estar ligado a um gate por uma aresta visual e permanecer
    # fora da sua moldura. Nesse caso a árvore do grafo é a fonte do cálculo:
    # a reconstrução por parentId descartaria o bloco silenciosamente.
    canvas_blocks = {
        str(node.get("id")): node for node in nodes
        if _node_entity_type(node) == "block"
    }
    for gate_name, gate in raw_gates.items():
        for child in gate.get("children", []):
            if child.get("kind") != "block":
                continue
            block_node = canvas_blocks.get(f"block:{child.get('name')}")
            if block_node and block_node.get("parentId") != f"gate:{gate_name}":
                return None

    gate_names = {
        str(node.get("id", "")).split(":", 1)[1]
        for node in gate_nodes
        if str(node.get("id", "")).split(":", 1)[1] in raw_gates
    }
    if not gate_names:
        return None

    if len(gate_names) == 1:
        gate_order = list(gate_names)
    else:
        successors: dict[str, str] = {}
        predecessors: dict[str, str] = {}
        for edge in canvas.get("edges") or []:
            if not isinstance(edge, dict):
                continue
            source_id, target_id = str(edge.get("source") or ""), str(edge.get("target") or "")
            if not source_id.startswith("gate:") or not target_id.startswith("gate:"):
                continue
            source, target = source_id[5:], target_id[5:]
            if source not in gate_names or target not in gate_names:
                continue
            if source == target or (source in successors and successors[source] != target) or (target in predecessors and predecessors[target] != source):
                return None
            successors[source] = target
            predecessors[target] = source
        if len(successors) != len(gate_names) - 1:
            return None
        starts = gate_names - predecessors.keys()
        if len(starts) != 1:
            return None
        gate_order = []
        current = next(iter(starts))
        while current not in gate_order:
            gate_order.append(current)
            current = successors.get(current)
            if current is None:
                break
        if len(gate_order) != len(gate_names):
            return None

    raw_blocks_by_name: dict[str, dict] = {}
    raw_systems_by_name: dict[str, dict] = {}
    for gate in raw_gates.values():
        for child in gate.get("children", []):
            if not isinstance(child, dict):
                continue
            child_name = child.get("name")
            if not child_name:
                continue
            if child.get("kind") == "block":
                raw_blocks_by_name[str(child_name)] = child
            elif child.get("kind") == "system":
                raw_systems_by_name[str(child_name)] = child

    local_children: dict[str, list[dict]] = {name: [] for name in gate_order}
    for node in nodes:
        entity = _node_entity_type(node)
        parent_id = str(node.get("parentId") or "")
        if not parent_id.startswith("gate:"):
            continue
        gate_name = parent_id.split(":", 1)[1]
        if gate_name not in local_children:
            continue
        name = _node_label(node)
        if not name:
            continue
        if entity == "block":
            child = dict(raw_blocks_by_name.get(name, {"kind": "block", "name": name}))
            child["_x"] = _node_pos(node)[0]
            child["_y"] = _node_pos(node)[1]
            local_children[gate_name].append(child)
        elif entity == "systemRef":
            child = dict(raw_systems_by_name.get(name, {"kind": "system", "name": name}))
            child["_x"] = _node_pos(node)[0]
            child["_y"] = _node_pos(node)[1]
            local_children[gate_name].append(child)

    synthetic_gates: dict[str, dict] = {}
    visible_gate_order: list[str] = []
    for gate_name in gate_order:
        gate = raw_gates[gate_name]
        children = local_children.get(gate_name, [])
        if gate.get("type") == "series":
            children.sort(key=lambda child: (child.get("_x", 0), child.get("_y", 0), child.get("name", "")))
        else:
            children.sort(key=lambda child: (child.get("_y", 0), child.get("_x", 0), child.get("name", "")))
        clean_children = [
            {key: value for key, value in child.items() if not key.startswith("_")}
            for child in children
        ]
        if not clean_children:
            continue
        visible_gate_order.append(gate_name)
        synthetic_gates[gate_name] = {
            "name": gate_name,
            "type": gate.get("type", "series"),
            "k": gate.get("k", 1),
            "children": clean_children,
        }

    if not visible_gate_order:
        return None

    if len(visible_gate_order) == 1:
        root_name = visible_gate_order[0]
        return {
            "root_gate": {
                "name": root_name,
                "type": synthetic_gates[root_name].get("type", "series"),
                "k": synthetic_gates[root_name].get("k", 1),
            },
            "gates": synthetic_gates,
        }

    root_name = "__CANVAS_SERIES__"
    synthetic_gates[root_name] = {
        "name": root_name,
        "type": "series",
        "k": 1,
        "children": [{"kind": "gate", "name": gate_name} for gate_name in visible_gate_order],
    }
    return {
        "root_gate": {"name": root_name, "type": "series", "k": 1},
        "gates": synthetic_gates,
    }


# ─────────────────────────────────────────────────────────────────────────────
# FUNÇÃO PRINCIPAL
# ─────────────────────────────────────────────────────────────────────────────

def generate_rbd_svg(
    system_name: str,
    raw:         dict,
    t:           float,
    metrics:     dict[str, dict],   # {block_name: {R_t, mttf, dist_str, ...}}
    R_sys:       float = 1.0,
) -> str:
    """
    Gera o SVG do diagrama RBD.

    Parâmetros:
        system_name : nome do sistema (para o título)
        raw         : grafo carregado via db.load_graph()
        t           : instante de avaliação (para labels R(t))
        metrics     : dict com métricas por bloco
        R_sys       : confiabilidade do sistema em t

    Retorna:
        string SVG completa
    """
    # Constrói e enriquece a árvore de layout
    tree = _build_layout_tree(raw)
    _enrich_tree(tree, metrics)
    _calc_dimensions(tree)

    # Posiciona a partir da margem
    _position_tree(tree, MARGIN, MARGIN)

    # Dimensões do canvas
    legend_h_est = 110
    canvas_w = tree.width  + MARGIN * 2
    canvas_h = tree.height + MARGIN * 3 + legend_h_est + 30

    lines: list[str] = []

    # ── Header SVG ────────────────────────────────────────────────────────────
    lines.append(
        f'<svg width="{canvas_w:.0f}" height="{canvas_h:.0f}" viewBox="0 0 {canvas_w:.0f} {canvas_h:.0f}" '
        f'xmlns="http://www.w3.org/2000/svg" '
        f'style="background:#ffffff;font-family:\'IBM Plex Mono\',monospace">'
    )

    # Fonte local/sistema. Evita @import externo no SVG destinado a PDF.
    lines.append(
        '<defs>'
        '<style>'
        'text { font-family: Arial, Helvetica, sans-serif; }'
        '</style>'
        '</defs>'
    )

    # Fundo
    lines.append(
        f'<rect width="{canvas_w:.0f}" height="{canvas_h:.0f}" fill="#ffffff"/>'
    )

    # Título
    lines.append(
        f'<text x="{MARGIN:.1f}" y="{MARGIN * 0.65:.1f}" '
        f'font-family="\'IBM Plex Mono\', monospace" font-size="17" '
        f'font-weight="700" fill="{COLOR_SYS}">'
        f'RBD — {escape(system_name)}'
        f'</text>'
    )

    # Fio de entrada do sistema (lado esquerdo)
    lines.append(
        f'<line x1="{MARGIN * 0.3:.1f}" y1="{tree.y_mid:.1f}" '
        f'x2="{tree.x_in:.1f}" y2="{tree.y_mid:.1f}" '
        f'style="stroke:{COLOR_WIRE};stroke-width:2"/>'
    )

    # Indicador de entrada (círculo pequeno)
    lines.append(
        f'<circle cx="{MARGIN * 0.3:.1f}" cy="{tree.y_mid:.1f}" r="4" '
        f'style="fill:{COLOR_SYS}"/>'
    )

    # Fio de saída do sistema (lado direito)
    x_out_sys = tree.x_out + MARGIN * 0.4
    lines.append(
        f'<line x1="{tree.x_out:.1f}" y1="{tree.y_mid:.1f}" '
        f'x2="{x_out_sys:.1f}" y2="{tree.y_mid:.1f}" '
        f'style="stroke:{COLOR_WIRE};stroke-width:2"/>'
    )

    # Indicador de saída
    lines.append(
        f'<circle cx="{x_out_sys:.1f}" cy="{tree.y_mid:.1f}" r="4" '
        f'style="fill:{COLOR_SYS}"/>'
    )

    # Renderiza a árvore
    _render_node(tree, lines, t)

    # Legenda
    legend_y = tree.height + MARGIN * 1.8
    _render_legend(lines, MARGIN, legend_y, R_sys, t, system_name)

    lines.append("</svg>")
    return "\n".join(lines)


def generate_rbd_detail_svgs(
    system_name: str,
    raw: dict,
    t: float,
    metrics: dict[str, dict],
) -> list[tuple[str, str]]:
    """Gera diagramas ampliados para os gates imediatamente abaixo da raiz.

    A visão geral pode ficar muito larga em sistemas com muitos subsistemas em
    série. Cada detalhe mantém a topologia real do gate, mas usa uma página
    própria no relatório, evitando reduzir os blocos até ficarem ilegíveis.
    """
    gates = raw.get("gates") or {}
    root_name = (raw.get("root_gate") or {}).get("name")
    root = gates.get(root_name) if root_name else None
    if not root:
        return []

    details: list[tuple[str, str]] = []
    r_by_name = {name: float(data.get("R_t", 1.0)) for name, data in metrics.items()}
    for child in root.get("children") or []:
        if child.get("kind") != "gate" or child.get("name") not in gates:
            continue
        gate_name = child["name"]
        detail_raw = {
            "root_gate": {
                "name": gate_name,
                "type": gates[gate_name].get("type", "series"),
                "k": gates[gate_name].get("k", 1),
            },
            "gates": gates,
        }
        tree = _build_layout_tree(detail_raw)
        _enrich_tree(tree, metrics)
        detail_r = _eval_rbd_from_layout(tree, r_by_name)
        label = gate_name.replace("_", " ")
        details.append((
            label,
            generate_rbd_svg(f"{system_name} — {label}", detail_raw, t, metrics, detail_r),
        ))
    return details



def _eval_rbd_from_layout(node: LayoutNode, r_by_name: dict[str, float],
                          override: dict[str, float] | None = None) -> float:
    """
    Avalia R_sys a partir da topologia do LayoutNode usando as confiabilidades
    dos blocos em r_by_name. Serve para calcular Birnbaum estruturalmente.
    """
    override = override or {}

    if node.kind == "block":
        if node.name in override:
            return float(override[node.name])
        return float(r_by_name.get(node.name, node.R_t))

    child_r = [_eval_rbd_from_layout(c, r_by_name, override) for c in node.children]

    if node.kind == "series":
        prod = 1.0
        for r in child_r:
            prod *= r
        return prod

    if node.kind == "parallel":
        q_prod = 1.0
        for r in child_r:
            q_prod *= (1.0 - r)
        return 1.0 - q_prod

    if node.kind == "koon":
        # K-out-of-N com confiabilidades possivelmente diferentes.
        # Soma a probabilidade de todos os estados com pelo menos k sucessos.
        probs = [1.0]
        for r in child_r:
            new = [0.0] * (len(probs) + 1)
            for successes, p in enumerate(probs):
                new[successes] += p * (1.0 - r)
                new[successes + 1] += p * r
            probs = new
        return sum(probs[node.k:])

    raise ValueError(f"Tipo de nó RBD não suportado: {node.kind}")


def _birnbaum_from_layout(tree: LayoutNode, r_by_name: dict[str, float],
                          block_name: str) -> float:
    """
    Importância de Birnbaum para sistemas coerentes:
        IB_i(t) = R_sys(R_i=1, t) - R_sys(R_i=0, t)

    Essa forma evita problemas de derivada numérica e funciona diretamente
    para série, paralelo e k-out-of-n.
    """
    r_up = _eval_rbd_from_layout(tree, r_by_name, {block_name: 1.0})
    r_dn = _eval_rbd_from_layout(tree, r_by_name, {block_name: 0.0})
    ib = r_up - r_dn

    # Protege contra ruído numérico muito pequeno.
    if abs(ib) < 1e-15:
        return 0.0
    return ib



# ─────────────────────────────────────────────────────────────────────────────
# COLETA DE MÉTRICAS PARA O DIAGRAMA
# ─────────────────────────────────────────────────────────────────────────────

def collect_diagram_metrics(raw: dict, t: float) -> tuple[dict[str, dict], float]:
    """
    Coleta métricas de todos os blocos para alimentar o gerador SVG.
    Retorna (metrics_dict, R_sys).

    Observação importante:
    A importância de Birnbaum é calculada estruturalmente por:
        IB_i(t) = R_sys(R_i=1, t) - R_sys(R_i=0, t)

    Isso evita falsos zeros causados por derivada numérica, passo inadequado
    ou arredondamento em topologias simples como série.
    """
    from rbd.engine import build_tree_analytic, _collect_nodes, _mttf

    root    = build_tree_analytic(raw)
    all_nr, all_r = [], []
    _collect_nodes(root, all_nr, all_r)
    dominant = "mixed" if all_nr and all_r else ("r" if all_r else "nr")

    if any(b.mttr is None for b in all_r):
        dominant = "nr"
    R_sys = root.A(t) if dominant == "mixed" else (root.A() if dominant == "r" else root.R(t))
    F_sys = 1.0 - R_sys
    metrics: dict[str, dict] = {}

    # 1) Coleta primeiro R(t), MTTF e demais metadados.
    for b in all_nr:
        R_i  = b.R(t)
        mttf = _mttf(lambda t_, _b=b: _b.dist.R(t_))
        metrics[b.name] = {
            "R_t":        R_i,
            "model_type":  getattr(b, "model_type", "non_repairable"),
            "failure_process": getattr(b, "failure_process", "fitted_lifetime"),
            "repair_process":  getattr(b, "repair_process", "none"),
            "mttf":       mttf,
            "dist_str":   str(b.dist) if b.dist else "",
            "repairable": False,
            "availability": None,
            "ib":         0.0,
            "ci":         0.0,
        }

    for b in all_r:
        t_op = sum(b.ttf)
        lam  = b.model.intensity(t_op)
        mttf = b.model.mttf_at(t_op) if hasattr(b.model, "mttf_at") else (1.0/lam if lam > 0 else 0)
        avail = b.availability if dominant != "nr" else None
        R_i = b.R(t) if avail is None else avail
        metrics[b.name] = {
            "R_t":          R_i,
            "model_type":    getattr(b, "model_type", "repairable_crow"),
            "failure_process": getattr(b, "failure_process", "crow_amsaa"),
            "repair_process":  getattr(b, "repair_process", "fitted_ttr"),
            "mttf":         mttf,
            "dist_str":     f"NHPP β={b.model.beta:.2f}",
            "repairable":   True,
            "availability": avail,
            "ib":           0.0,
            "ci":           0.0,
        }

    # 2) Calcula Birnbaum diretamente pela topologia do RBD.
    tree = _build_layout_tree(raw)
    _enrich_tree(tree, metrics)
    r_by_name = {name: m.get("R_t", 1.0) for name, m in metrics.items()}

    for name, m in metrics.items():
        R_i = m.get("R_t", 1.0)
        ib = _birnbaum_from_layout(tree, r_by_name, name)
        ci = ib * (1.0 - R_i) / F_sys if F_sys > 1e-12 else 0.0
        m["ib"] = ib
        m["ci"] = ci

    return metrics, R_sys
