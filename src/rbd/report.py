"""
report.py — Gerador de relatório PDF do estudo RBD

Estrutura do relatório:
  Página 1 — Capa com identificação do sistema
  Página 2 — Diagrama RBD (SVG embutido)
  Página 3 — Tabela de métricas analíticas por componente
  Página 4 — Alocação ARINC-IC (se disponível)
  Página 5 — Resultados de simulação RAM (se disponível)
  Rodapé   — Sistema, data de geração, instante t

Dependências: reportlab, svglib
"""
from __future__ import annotations

import io
import os
import tempfile
from datetime import datetime
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib import colors

from rbd.reliability_palette import reliability_colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (
    BaseDocTemplate, Frame, HRFlowable, Image, KeepTogether, PageBreak, PageTemplate, Paragraph, Spacer, Table, TableStyle,
)

# ─────────────────────────────────────────────────────────────────────────────
# PALETA E ESTILOS
# ─────────────────────────────────────────────────────────────────────────────

NAVY    = colors.HexColor("#1e3a5f")
GREEN   = colors.HexColor("#2d9e5f")
YELLOW  = colors.HexColor("#d4920a")
RED     = colors.HexColor("#c0392b")
GRAY    = colors.HexColor("#6b7280")
LGRAY   = colors.HexColor("#f1f5f9")
DGRAY   = colors.HexColor("#374151")
WHITE   = colors.white

PAGE_W, PAGE_H = A4
MARGIN        = 2.0 * cm
CONTENT_W     = PAGE_W - 2 * MARGIN


def _color_for_r(r: float) -> Any:
    return colors.HexColor(reliability_colors(r)[0])

def _color_for_availability(a: float) -> Any:
    if a >= 0.995:
        return GREEN
    elif a >= 0.980:
        return YELLOW
    return RED


def _analysis_context(metrics: dict[str, dict], sim_data: dict | None = None) -> dict[str, str]:
    """Define a semântica principal do relatório."""
    if sim_data:
        return {
            "kind": "ram",
            "metric_name": "Disponibilidade RAM",
            "metric_symbol": "A_sim",
            "complement_name": "Indisponibilidade operacional",
            "color_metric": "availability",
        }
    if metrics and all(m.get("repairable") for m in metrics.values()):
        return {
            "kind": "availability",
            "metric_name": "Disponibilidade",
            "metric_symbol": "A",
            "complement_name": "Indisponibilidade",
            "color_metric": "availability",
        }
    return {
        "kind": "reliability",
        "metric_name": "Confiabilidade",
        "metric_symbol": "R",
        "complement_name": "Falha",
        "color_metric": "reliability",
    }


def _color_for_metric(value: float, metric_kind: str) -> Any:
    if metric_kind == "availability":
        return _color_for_availability(value)
    return _color_for_r(value)


def _chart_image_from_matplotlib(fig, max_width: float, max_height: float):
    """Renderiza figura matplotlib para Image flowable."""
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=180, bbox_inches="tight")
    buf.seek(0)
    img = Image(buf)
    scale = min(max_width / img.imageWidth, max_height / img.imageHeight, 1.0)
    img.drawWidth = img.imageWidth * scale
    img.drawHeight = img.imageHeight * scale
    return img


def _setup_matplotlib():
    if not os.environ.get("MPLCONFIGDIR"):
        os.environ["MPLCONFIGDIR"] = tempfile.mkdtemp(prefix="rbd-mpl-")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    return plt


def _finish_chart(fig, plt, max_width: float, height: float):
    fig.tight_layout()
    try:
        return _chart_image_from_matplotlib(fig, max_width, height)
    finally:
        plt.close(fig)


def _reliability_curves_chart(curve_data: dict, max_width: float):
    """Gera gráfico R(t) sistema + componentes."""
    if not curve_data:
        return None
    t_points = curve_data.get("t_points") or []
    system_values = curve_data.get("system") or []
    components = curve_data.get("components") or []
    if len(t_points) < 2 or len(system_values) != len(t_points):
        return None

    try:
        plt = _setup_matplotlib()

        fig, ax = plt.subplots(figsize=(7.2, 3.8))
        ax.plot(t_points, system_values, color="#1e3a5f", linewidth=2.6, label="Sistema", zorder=5)
        for comp in components:
            vals = comp.get("values") or []
            if len(vals) == len(t_points):
                ax.plot(t_points, vals, linewidth=1.25, alpha=0.82, label=comp.get("name", "Componente"))

        ax.set_title("Curvas de Confiabilidade R(t)", fontsize=11, fontweight="bold")
        ax.set_xlabel("Tempo (h)", fontsize=9)
        ax.set_ylabel("R(t)", fontsize=9)
        ax.set_ylim(0, 1.02)
        ax.grid(True, color="#e2e8f0", linewidth=0.8)
        ax.spines[["top", "right"]].set_visible(False)
        ax.legend(loc="upper right", fontsize=7, frameon=True, framealpha=0.92)
        ax.tick_params(labelsize=8)
        return _finish_chart(fig, plt, max_width, 8.0*cm)
    except Exception:
        return None


def _maintenance_cost_chart(data: dict, max_width: float):
    points = data.get("curve") or []
    if len(points) < 2:
        return None
    plt = _setup_matplotlib()
    fig, ax = plt.subplots(figsize=(7.2, 3.8))
    ax.plot([point["interval"] for point in points], [point["cost_rate"] for point in points],
            color="#1e3a5f", linewidth=2.4)
    ax.axhline(data["run_to_failure_rate"], color="#0f766e", linestyle="--",
               linewidth=1.5, label="Operar até a falha")
    wara = data.get("method") == "wara_infinity"
    static_interval = data.get("static_interval") if wara else data["optimal_interval"]
    if static_interval is not None:
        ax.scatter([static_interval], [data["static_cost_rate"] if wara else data["minimum_cost_rate"]],
                   color="#d4920a", s=50, zorder=5, label="Melhor intervalo estático" if wara else "Troca preventiva ótima")
        ax.axvline(static_interval, color="#d4920a", linestyle="--", linewidth=1)
    ax.set_title("Custo esperado de manutenção por hora", fontsize=11, fontweight="bold")
    ax.set_xlabel("Intervalo estático (h)" if wara else "Intervalo preventivo (h)", fontsize=9)
    ax.set_ylabel("Custo / h (escala log)", fontsize=9)
    ax.set_yscale("log")
    ax.grid(True, color="#e2e8f0", linewidth=0.8)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(fontsize=7)
    ax.tick_params(labelsize=8)
    return _finish_chart(fig, plt, max_width, 8.0*cm)


def _ram_curves_chart(sim_data: dict, max_width: float):
    """Gera gráfico RAM com R(t) e A(t), priorizando disponibilidade."""
    t_points = sim_data.get("t_points") or []
    r_mean = sim_data.get("R_mean") or []
    a_mean = sim_data.get("A_mean_curve") or []
    if len(t_points) < 2 or len(r_mean) != len(t_points) or len(a_mean) != len(t_points):
        return None

    try:
        plt = _setup_matplotlib()

        fig, ax = plt.subplots(figsize=(7.2, 3.8))
        ax.plot(t_points, a_mean, color="#2d9e5f", linewidth=2.6, label="Disponibilidade A(t)", zorder=5)
        ax.plot(t_points, r_mean, color="#1e3a5f", linewidth=1.8, label="Confiabilidade operacional R(t)", zorder=4)

        r_lo = sim_data.get("R_p_lo") or []
        r_hi = sim_data.get("R_p_hi") or []
        a_lo = sim_data.get("A_p_lo_curve") or []
        a_hi = sim_data.get("A_p_hi_curve") or []
        if len(a_lo) == len(t_points) and len(a_hi) == len(t_points):
            ax.fill_between(t_points, a_lo, a_hi, color="#2d9e5f", alpha=0.12, linewidth=0)
        if len(r_lo) == len(t_points) and len(r_hi) == len(t_points):
            ax.fill_between(t_points, r_lo, r_hi, color="#1e3a5f", alpha=0.10, linewidth=0)

        ax.set_title("Simulação RAM — A(t) e R(t)", fontsize=11, fontweight="bold")
        ax.set_xlabel("Tempo (h)", fontsize=9)
        ax.set_ylabel("Probabilidade / disponibilidade", fontsize=9)
        ax.set_ylim(0, 1.02)
        ax.grid(True, color="#e2e8f0", linewidth=0.8)
        ax.spines[["top", "right"]].set_visible(False)
        ax.legend(loc="lower left", fontsize=7, frameon=True, framealpha=0.92)
        ax.tick_params(labelsize=8)
        return _finish_chart(fig, plt, max_width, 8.0*cm)
    except Exception:
        return None


def _availability_curve_chart(sim_data: dict, max_width: float):
    """Gera gráfico dedicado de A(t), com IC e escala ampliada."""
    t_points = sim_data.get("t_points") or []
    a_mean = sim_data.get("A_mean_curve") or []
    if len(t_points) < 2 or len(a_mean) != len(t_points):
        return None

    try:
        plt = _setup_matplotlib()
        from matplotlib.ticker import PercentFormatter

        a_lo = sim_data.get("A_p_lo_curve") or []
        a_hi = sim_data.get("A_p_hi_curve") or []
        has_interval = len(a_lo) == len(t_points) and len(a_hi) == len(t_points)
        lower_values = a_lo if has_interval else a_mean
        upper_values = a_hi if has_interval else a_mean
        observed_min = min(float(value) for value in lower_values)
        observed_max = max(float(value) for value in upper_values)
        padding = max((observed_max - observed_min) * 0.18, 0.0005)
        y_min = max(0.0, observed_min - padding)
        y_max = min(1.0, max(observed_max + padding, y_min + 0.001))

        fig, ax = plt.subplots(figsize=(7.2, 3.15))
        if has_interval:
            confidence = int(float(sim_data.get("confidence", 0.90)) * 100)
            ax.fill_between(
                t_points, a_lo, a_hi,
                color="#2d9e5f", alpha=0.16, linewidth=0,
                label=f"IC {confidence}%",
            )
        ax.plot(
            t_points, a_mean,
            color="#2d9e5f", linewidth=2.6,
            label="Disponibilidade média A(t)", zorder=5,
        )
        ax.set_title("Curva de Disponibilidade RAM — A(t)", fontsize=11, fontweight="bold")
        ax.set_xlabel("Tempo (h)", fontsize=9)
        ax.set_ylabel("Disponibilidade", fontsize=9)
        ax.set_ylim(y_min, y_max)
        ax.yaxis.set_major_formatter(PercentFormatter(xmax=1.0, decimals=2))
        ax.grid(True, color="#e2e8f0", linewidth=0.8)
        ax.spines[["top", "right"]].set_visible(False)
        ax.legend(loc="lower left", fontsize=7, frameon=True, framealpha=0.92)
        ax.tick_params(labelsize=8)
        return _finish_chart(fig, plt, max_width, 7.0*cm)
    except Exception:
        return None


def _fmt_index(x: float | None) -> str:
    """Formata índices de importância sem esconder valores pequenos como 0.0000."""
    if x is None:
        return "—"
    try:
        x = float(x)
    except (TypeError, ValueError):
        return "—"
    if x == 0:
        return "0"
    ax = abs(x)
    if ax < 1e-4:
        return f"{x:.2e}"
    if ax < 1e-2:
        return f"{x:.6f}"
    return f"{x:.4f}"


def _fmt_pct(value: float | None, digits: int = 2) -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value) * 100:.{digits}f}%"
    except (TypeError, ValueError):
        return "—"


def _rank_components(metrics: dict[str, dict], limit: int = 5) -> list[tuple[str, dict]]:
    """Ordena componentes críticos por CI, depois por pior métrica principal."""
    def _key(item: tuple[str, dict]) -> tuple[float, float]:
        _, m = item
        ci = float(m.get("ci") or 0.0)
        score = 1.0 - float(m.get("R_t", 1.0))
        return (ci, score)

    return sorted(metrics.items(), key=_key, reverse=True)[:limit]


def _executive_summary_table(
    *,
    system_name: str,
    t: float,
    context: dict[str, str],
    system_value: float,
    metrics: dict[str, dict],
    sim_data: dict | None,
    s: dict,
) -> Table:
    """Quadro executivo de uma página com os principais sinais do estudo."""
    top_components = _rank_components(metrics, limit=1)
    top_name = top_components[0][0].replace("_", " ") if top_components else "—"
    top_ci = _fmt_index(top_components[0][1].get("ci")) if top_components else "—"
    ram_line = "—"
    if sim_data:
        ram_line = (
            f"A={_fmt_pct(sim_data.get('A_mean'), 4)}; "
            f"ENF={float(sim_data.get('ENF_system', 0.0)):.2f}; "
            f"MTTR={float(sim_data.get('MTTR_sim', 0.0)):.1f} h"
        )

    rows = [
        ["Sistema", system_name],
        ["Contexto da análise", context["metric_name"]],
        ["Horizonte avaliado", f"t = {t:.0f} h"],
        [f"{context['metric_symbol']} do sistema", _fmt_pct(system_value, 2)],
        ["Componente mais crítico", f"{top_name} (CI={top_ci})"],
        ["Resumo RAM", ram_line],
    ]
    table = Table(rows, colWidths=[5.2*cm, CONTENT_W - 5.2*cm])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef6")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, LGRAY]),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (1, 0), (1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("TEXTCOLOR", (0, 0), (0, -1), NAVY),
        ("TEXTCOLOR", (1, 0), (1, -1), DGRAY),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#dbe5f0")),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))
    return table


def _critical_components_table(metrics: dict[str, dict], s: dict, limit: int = 5) -> Table | None:
    ranked = _rank_components(metrics, limit=limit)
    if not ranked:
        return None

    rows = [["Rank", "Componente", "Modelo", "Métrica", "CI", "Feasibility"]]
    for idx, (name, m) in enumerate(ranked, 1):
        value = float(m.get("R_t", 1.0))
        metric_kind = "A" if m.get("repairable") else "R"
        rows.append([
            Paragraph(str(idx), s["td"]),
            Paragraph(name.replace("_", " "), s["td_l"]),
            Paragraph(str(m.get("model_type", "—")).replace("_", " "), s["td"]),
            Paragraph(f"{metric_kind}={_fmt_pct(value, 2)}", s["td"]),
            Paragraph(_fmt_index(m.get("ci")), s["td"]),
            Paragraph(f"{float(m.get('feasibility', 0.0)):.2f}" if m.get("feasibility") is not None else "—", s["td"]),
        ])

    table = Table(rows, colWidths=[1.2*cm, 4.0*cm, 2.6*cm, 2.6*cm, 2.0*cm, 2.2*cm], repeatRows=1)
    table.setStyle(_TABLE_STYLE_BASE)
    return table


def _hierarchical_summary_table(summary_data: dict, s: dict) -> Table | None:
    """Renderiza gates, blocos e modos de falha mantendo a hierarquia do RBD."""
    root = summary_data.get("root") if summary_data else None
    if not isinstance(root, dict):
        return None

    rows = [["Tipo", "Elemento", "Modelo / processo", "R(t) / A"]]

    def cell(value: object, style: str = "td_l") -> Paragraph:
        return Paragraph(xml_escape(str(value)), s[style])

    def walk_gate(gate: dict, depth: int = 0) -> None:
        indent = "&nbsp;" * (depth * 4)
        rows.append([
            cell("Gate", "td"),
            Paragraph(f"{indent}<b>{xml_escape(str(gate.get('name', '—')))}</b>", s["td_l"]),
            cell(str(gate.get("gate_type", "—")).upper()),
            cell(_fmt_pct(gate.get("R_t")), "td"),
        ])
        for block in gate.get("blocks") or []:
            if not isinstance(block, dict):
                continue
            process = (
                f"{str(block.get('model_type', '—')).replace('_', ' ')}; "
                f"falha={str(block.get('failure_process', '—')).replace('_', ' ')}; "
                f"reparo={str(block.get('repair_process', '—')).replace('_', ' ')}; "
                f"{block.get('dist', '—')}"
            )
            rows.append([
                cell("Bloco", "td"),
                Paragraph(f"{indent}&nbsp;&nbsp;{xml_escape(str(block.get('name', '—')))}", s["td_l"]),
                cell(process),
                cell(_fmt_pct(block.get("R_t")), "td"),
            ])
            for mode in block.get("failure_modes") or []:
                if not isinstance(mode, dict):
                    continue
                rows.append([
                    cell("Modo", "td"),
                    Paragraph(
                        f"{indent}&nbsp;&nbsp;&nbsp;&nbsp;{xml_escape(str(mode.get('name', '—')))}",
                        s["td_l"],
                    ),
                    cell(mode.get("dist", "—")),
                    cell(_fmt_pct(mode.get("R_t")), "td"),
                ])
        for child in gate.get("children") or []:
            if isinstance(child, dict):
                walk_gate(child, depth + 1)

    walk_gate(root)
    table = Table(rows, colWidths=[1.5*cm, 4.1*cm, 7.7*cm, 2.2*cm], repeatRows=1)
    table.setStyle(_TABLE_STYLE_BASE)
    return table


def _styles() -> dict:
    return {
        "title": ParagraphStyle(
            "RBDTitle",
            fontName="Helvetica-Bold",
            fontSize=22,
            textColor=NAVY,
            spaceAfter=6,
            leading=28,
        ),
        "subtitle": ParagraphStyle(
            "RBDSubtitle",
            fontName="Helvetica",
            fontSize=12,
            textColor=GRAY,
            spaceAfter=4,
        ),
        "section": ParagraphStyle(
            "RBDSection",
            fontName="Helvetica-Bold",
            fontSize=11,
            textColor=NAVY,
            spaceBefore=14,
            spaceAfter=6,
            borderPad=4,
        ),
        "body": ParagraphStyle(
            "RBDBody",
            fontName="Helvetica",
            fontSize=9,
            textColor=DGRAY,
            leading=14,
            spaceAfter=4,
        ),
        "small": ParagraphStyle(
            "RBDSmall",
            fontName="Helvetica",
            fontSize=7.5,
            textColor=GRAY,
            leading=11,
        ),
        "mono": ParagraphStyle(
            "RBDMono",
            fontName="Courier",
            fontSize=8,
            textColor=DGRAY,
            leading=12,
        ),
        "dist": ParagraphStyle(
            "RBDDist",
            fontName="Courier",
            fontSize=7,
            textColor=DGRAY,
            leading=9,
            alignment=TA_LEFT,
            wordWrap="CJK",
        ),
        "th": ParagraphStyle(
            "RBDTh",
            fontName="Helvetica-Bold",
            fontSize=8,
            textColor=WHITE,
            alignment=TA_CENTER,
        ),
        "td": ParagraphStyle(
            "RBDTd",
            fontName="Helvetica",
            fontSize=8,
            textColor=DGRAY,
            alignment=TA_CENTER,
        ),
        "td_l": ParagraphStyle(
            "RBDTdL",
            fontName="Helvetica",
            fontSize=8,
            textColor=DGRAY,
            alignment=TA_LEFT,
        ),
        "note": ParagraphStyle(
            "RBDNote",
            fontName="Helvetica-Oblique",
            fontSize=7.5,
            textColor=GRAY,
            leading=11,
            spaceBefore=6,
        ),
    }


# ─────────────────────────────────────────────────────────────────────────────
# SVG → Flowable
# ─────────────────────────────────────────────────────────────────────────────

def _svg_to_image(svg_str: str, max_width: float, max_height: float):
    """Converte string SVG para um Drawing do ReportLab.

    Importante: o retorno de renderPDF.drawToFile(...) é um PDF em bytes,
    não uma imagem raster. Portanto, não deve ser embrulhado em platypus.Image.
    O objeto correto para entrar no story é o próprio Drawing retornado pelo svglib,
    escalado proporcionalmente.
    """
    try:
        from svglib.svglib import svg2rlg
        import tempfile
        import os
        import re

        # Evita que @import externo ou '&' de URL quebrem o parser XML do svglib.
        svg_clean = re.sub(r"<defs>\s*<style>.*?</style>\s*</defs>", "", svg_str, flags=re.S)
        svg_clean = svg_clean.replace("&display=swap", "&amp;display=swap")

        with tempfile.NamedTemporaryFile(suffix=".svg", delete=False, mode="w", encoding="utf-8") as f:
            f.write(svg_clean)
            tmp = f.name

        try:
            drawing = svg2rlg(tmp)
        finally:
            os.unlink(tmp)

        if drawing is None or not drawing.width or not drawing.height:
            return None

        # Escala proporcional para caber na área disponível do PDF.
        scale = min(max_width / drawing.width, max_height / drawing.height, 1.0)
        drawing.scale(scale, scale)
        drawing.width *= scale
        drawing.height *= scale

        return drawing

    except Exception as exc:
        # Não falhar silenciosamente: o chamador pode mostrar a causa no PDF.
        return f"SVG inválido ou não renderizável no PDF: {exc}"


# ─────────────────────────────────────────────────────────────────────────────
# TABELAS
# ─────────────────────────────────────────────────────────────────────────────

_TABLE_STYLE_BASE = TableStyle([
    ("BACKGROUND",  (0, 0), (-1, 0),  NAVY),
    ("TEXTCOLOR",   (0, 0), (-1, 0),  WHITE),
    ("FONTNAME",    (0, 0), (-1, 0),  "Helvetica-Bold"),
    ("FONTSIZE",    (0, 0), (-1, 0),  8),
    ("ALIGN",       (0, 0), (-1, 0),  "CENTER"),
    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, LGRAY]),
    ("FONTNAME",    (0, 1), (-1, -1), "Helvetica"),
    ("FONTSIZE",    (0, 1), (-1, -1), 8),
    ("ALIGN",       (1, 1), (-1, -1), "CENTER"),
    ("ALIGN",       (0, 1), (0, -1),  "LEFT"),
    ("GRID",        (0, 0), (-1, -1), 0.3, colors.HexColor("#e2e8f0")),
    ("TOPPADDING",  (0, 0), (-1, -1), 4),
    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ("LEFTPADDING", (0, 0), (-1, -1), 6),
    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ("VALIGN",      (0, 0), (-1, -1), "MIDDLE"),
])


def _format_dist_for_table(dist: Any) -> str:
    """Formata distribuição para a tabela sem truncar parâmetros."""
    if dist is None or dist == "":
        return "—"

    txt = xml_escape(str(dist))

    # Pontos naturais de quebra para parâmetros de distribuição.
    # Ex.: Weibull β=1.80, η=15000 fica em duas linhas no PDF.
    for sep in [", ", "; ", " | "]:
        txt = txt.replace(sep, sep.strip() + "<br/>")

    # Ajuda quando a distribuição vem sem espaços, como Weibull(beta=...,eta=...).
    txt = txt.replace(",", ",<br/>") if "<br/>" not in txt and "," in txt else txt
    return txt


def _semantic_label(m: dict) -> str:
    parts = [
        str(m.get("model_type", "—")).replace("_", " "),
        f"falha: {str(m.get('failure_process', '—')).replace('_', ' ')}",
        f"reparo: {str(m.get('repair_process', '—')).replace('_', ' ')}",
    ]
    return "<br/>".join(xml_escape(p) for p in parts)


def _metrics_table(metrics: dict[str, dict], t: float, s: dict, *, metric_kind: str = "reliability") -> Table:
    """Tabela de métricas analíticas por componente."""
    headers = ["Componente", "Semântica", "Distribuição", f"R/A(t={t:.0f}h) [%]", "MTTF (h)",
               "B10 (h)", "IB", "CI", "Feasibility"]
    rows = [headers]

    for name, m in metrics.items():
        r = m.get("R_t", 1.0)
        c = _color_for_metric(r, metric_kind)
        dist = _format_dist_for_table(m.get("dist_str", "—"))
        mttf = m.get("mttf", 0)
        b10  = m.get("bx_life", None)
        ib   = m.get("ib", 0)
        ci   = m.get("ci", 0)
        feas = m.get("feasibility", None)

        rows.append([
            Paragraph(name.replace("_", " "), s["td_l"]),
            Paragraph(_semantic_label(m), s["td_l"]),
            Paragraph(dist, s["dist"]),
            Paragraph(f'<font color="{c.hexval()}">{r*100:.2f}%</font>', s["td"]),
            Paragraph(f"{mttf:,.0f}" if mttf else "—", s["td"]),
            Paragraph(f"{b10:,.0f}" if b10 else "—", s["td"]),
            Paragraph(_fmt_index(ib), s["td"]),
            Paragraph(f'<font color="{_color_for_r(1-ci).hexval() if ci < 0.5 else RED.hexval()}">{_fmt_index(ci)}</font>', s["td"]),
            Paragraph(f"{feas:.2f}" if feas is not None else "—", s["td"]),
        ])

    col_w = [2.5*cm, 3.0*cm, 3.5*cm, 1.5*cm, 1.4*cm, 1.2*cm, 1.0*cm, 1.0*cm, 1.4*cm]
    t_obj = Table(rows, colWidths=col_w, repeatRows=1)
    t_obj.setStyle(_TABLE_STYLE_BASE)
    return t_obj


def _arinc_table(arinc_data: dict, s: dict) -> Table:
    """Tabela de alocação ARINC-IC."""
    headers = ["Componente", "IC(t)", "Peso", "MTBF atual (h)", "MTBF alvo (h)", "Gap (h)", "CAPEX?"]
    rows = [headers]

    for b in arinc_data.get("blocks_active", []):
        gap   = b.get("mtbf_gap", 0)
        c_gap = RED if gap > 0 else GREEN
        capex = "SIM" if b.get("capex_signal") else "não"
        c_cap = RED if b.get("capex_signal") else GREEN

        mtbf_t = b.get("mtbf_target", 0)
        rows.append([
            Paragraph(b["name"].replace("_", " "), s["td_l"]),
            Paragraph(f"{b.get('ic', 0):.4f}", s["td"]),
            Paragraph(f"{b.get('weight', 0):.4f}", s["td"]),
            Paragraph(f"{b.get('mtbf_current', 0):,.0f}", s["td"]),
            Paragraph(f"{mtbf_t:,.0f}" if mtbf_t < 1e9 else "∞", s["td"]),
            Paragraph(f'<font color="{c_gap.hexval()}">{gap:+,.0f}</font>', s["td"]),
            Paragraph(f'<font color="{c_cap.hexval()}">{capex}</font>', s["td"]),
        ])

    for b in arinc_data.get("blocks_excluded", []):
        rows.append([
            Paragraph(b["name"].replace("_", " "), s["td_l"]),
            Paragraph(f"{b.get('ic', 0):.4f}", s["td"]),
            Paragraph("—", s["td"]),
            Paragraph(f"{b.get('mtbf_current', 0):,.0f}", s["td"]),
            Paragraph("excluído", s["td"]),
            Paragraph("—", s["td"]),
            Paragraph("—", s["td"]),
        ])

    col_w = [3.8*cm, 1.8*cm, 1.8*cm, 2.4*cm, 2.4*cm, 2.0*cm, 1.6*cm]
    t_obj = Table(rows, colWidths=col_w, repeatRows=1)
    style = TableStyle(list(_TABLE_STYLE_BASE._cmds))
    t_obj.setStyle(style)
    return t_obj


def _sim_blocks_table(sim_data: dict, s: dict) -> Table:
    """Tabela de resultados de simulação por bloco."""
    headers = ["Componente", "Reparo", "Política", "A sim", "MTTF sim (h)", "MTTF analítico (h)", "Δ%", "ENF", "Iter. c/ falha"]
    rows = [headers]

    for b in sim_data.get("blocks", []):
        delta = b.get("mttf_delta_pct")
        c_d   = RED if delta is not None and delta > 30 else YELLOW if delta is not None and delta > 10 else GREEN
        delta_s = f'<font color="{c_d.hexval()}">{delta:.1f}%</font>' if delta is not None else "—"
        mttf_s = f"{b['mttf_sim']:,.0f}" if b.get("mttf_sim") else "∞"
        a_sim = b.get("availability_mean")
        if a_sim is None:
            a_s = "—"
        else:
            c_a = _color_for_availability(float(a_sim))
            a_s = f'<font color="{c_a.hexval()}">{float(a_sim)*100:.4f}%</font>'
        rows.append([
            Paragraph(b["name"].replace("_", " "), s["td_l"]),
            Paragraph(str(b.get("repair_source") or b.get("repair_process") or "—").replace("_", " "), s["td"]),
            Paragraph(
                f"{str(b.get('repair_policy', 'perfect_repair')).replace('_', ' ')} q={float(b.get('repair_effectiveness_q', 0.0)):g}",
                s["td"],
            ),
            Paragraph(a_s, s["td"]),
            Paragraph(mttf_s, s["td"]),
            Paragraph(f"{b.get('mttf_analytic', 0):,.0f}", s["td"]),
            Paragraph(delta_s, s["td"]),
            Paragraph(f"{b.get('enf', 0):.3f}", s["td"]),
            Paragraph(f"{b.get('downtime_contrib_pct', 0):.1f}%", s["td"]),
        ])

    col_w = [2.5*cm, 1.7*cm, 2.0*cm, 1.5*cm, 1.7*cm, 2.0*cm, 1.0*cm, 1.0*cm, 1.9*cm]
    t_obj = Table(rows, colWidths=col_w, repeatRows=1)
    t_obj.setStyle(_TABLE_STYLE_BASE)
    return t_obj


def _sample_curve_indexes(n: int, max_points: int = 9) -> list[int]:
    """Seleciona índices representativos preservando início e fim da curva."""
    if n <= 0:
        return []
    if n <= max_points:
        return list(range(n))

    step = (n - 1) / (max_points - 1)
    return sorted({round(i * step) for i in range(max_points)})


def _sim_curves_table(sim_data: dict, s: dict) -> Table | None:
    """Tabela compacta das curvas RAM R(t) e A(t)."""
    t_pts = sim_data.get("t_points") or []
    r_mean = sim_data.get("R_mean") or []
    r_lo = sim_data.get("R_p_lo") or []
    r_hi = sim_data.get("R_p_hi") or []
    a_mean = sim_data.get("A_mean_curve") or []
    a_lo = sim_data.get("A_p_lo_curve") or []
    a_hi = sim_data.get("A_p_hi_curve") or []

    n = min(len(t_pts), len(r_mean), len(r_lo), len(r_hi), len(a_mean), len(a_lo), len(a_hi))
    if n == 0:
        return None

    ic_pct = int(sim_data.get("confidence", 0.90) * 100)
    rows = [[
        "t (h)",
        "R medio",
        f"IC{ic_pct}% R",
        "A media",
        f"IC{ic_pct}% A",
    ]]

    for idx in _sample_curve_indexes(n):
        c_r = _color_for_r(float(r_mean[idx]))
        c_a = _color_for_availability(float(a_mean[idx]))
        rows.append([
            Paragraph(f"{float(t_pts[idx]):,.0f}", s["td"]),
            Paragraph(f'<font color="{c_r.hexval()}">{float(r_mean[idx]):.4f}</font>', s["td"]),
            Paragraph(f"[{float(r_lo[idx]):.4f}, {float(r_hi[idx]):.4f}]", s["td"]),
            Paragraph(f'<font color="{c_a.hexval()}">{float(a_mean[idx]):.4f}</font>', s["td"]),
            Paragraph(f"[{float(a_lo[idx]):.4f}, {float(a_hi[idx]):.4f}]", s["td"]),
        ])

    t_obj = Table(rows, colWidths=[2.4*cm, 2.4*cm, 3.4*cm, 2.4*cm, 3.4*cm], repeatRows=1)
    t_obj.setStyle(_TABLE_STYLE_BASE)
    return t_obj


def _maintainability_table(sim_data: dict, s: dict) -> Table | None:
    """Tabela de percentis de TTR a partir da CDF M(t) simulada."""
    m_times = sim_data.get("M_cdf_times") or []
    m_values = sim_data.get("M_cdf_values") or []
    n = min(len(m_times), len(m_values))
    if n < 2:
        return None

    rows = [["Percentil M(t)", "TTR simulado (h)"]]
    for pct in [0.50, 0.80, 0.90, 0.95]:
        idx = min(range(n), key=lambda i: abs(float(m_values[i]) - pct))
        rows.append([
            Paragraph(f"M{int(pct * 100)}", s["td"]),
            Paragraph(f"{float(m_times[idx]):.1f}", s["td"]),
        ])

    t_obj = Table(rows, colWidths=[4.0*cm, 4.0*cm], repeatRows=1)
    t_obj.setStyle(_TABLE_STYLE_BASE)
    return t_obj


# ─────────────────────────────────────────────────────────────────────────────
# CONSTRUÇÃO DO PDF
# ─────────────────────────────────────────────────────────────────────────────

def generate_report_pdf(
    system_name:  str,
    t:            float,
    svg_str:      str,
    metrics:      dict[str, dict],
    R_sys:        float,
    arinc_data:   dict | None = None,
    sim_data:     dict | None = None,
    reliability_chart_data: dict | None = None,
    summary_data: dict | None = None,
    diagram_details: list[tuple[str, str]] | None = None,
    maintenance_data: list[dict] | None = None,
    analyst:      str = "",
    company:      str = "",
) -> bytes:
    """
    Gera o relatório PDF completo do estudo RBD.

    Parâmetros:
        system_name  : nome do sistema
        t            : instante de avaliação
        svg_str      : SVG do diagrama gerado por diagram.generate_rbd_svg
        metrics      : dict de métricas por bloco
        R_sys        : confiabilidade do sistema
        arinc_data   : resultado do arinc_ic_allocation (opcional)
        sim_data     : resultado do simulate_ram (opcional)
        reliability_chart_data : séries analíticas para gráfico R(t) (opcional)
        summary_data : árvore hierárquica do sumário (opcional)
        diagram_details : diagramas ampliados por subsistema (opcional)
        analyst      : nome do analista (opcional)
        company      : nome da empresa (opcional)

    Retorna:
        bytes do PDF
    """
    buf = io.BytesIO()
    s   = _styles()
    now = datetime.now().strftime("%d/%m/%Y %H:%M")
    context = _analysis_context(metrics, sim_data)
    metric_name = context["metric_name"]
    metric_symbol = context["metric_symbol"]
    complement_name = context["complement_name"]

    # ── Template de página com cabeçalho e rodapé ─────────────────────────────
    def _header_footer(canvas, doc):
        canvas.saveState()

        # Cabeçalho elegante: faixa superior, bloco de título e metadados
        header_y = PAGE_H - 1.55*cm
        canvas.setFillColor(NAVY)
        canvas.rect(0, PAGE_H - 0.35*cm, PAGE_W, 0.35*cm, stroke=0, fill=1)

        canvas.setStrokeColor(colors.HexColor("#dbe5f0"))
        canvas.setLineWidth(0.6)
        canvas.line(MARGIN, header_y - 0.18*cm, PAGE_W - MARGIN, header_y - 0.18*cm)

        # Marcador visual à esquerda
        canvas.setFillColor(NAVY)
        canvas.roundRect(MARGIN, header_y - 0.13*cm, 0.18*cm, 0.82*cm, 2, stroke=0, fill=1)

        # Título e sistema
        canvas.setFont("Helvetica-Bold", 9)
        canvas.setFillColor(NAVY)
        canvas.drawString(MARGIN + 0.35*cm, header_y + 0.36*cm, "RELATORIO RBD")

        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(GRAY)
        canvas.drawString(MARGIN + 0.35*cm, header_y + 0.08*cm, f"Sistema: {system_name}")

        # Metadados à direita
        canvas.setFont("Helvetica-Bold", 7.5)
        canvas.setFillColor(DGRAY)
        canvas.drawRightString(PAGE_W - MARGIN, header_y + 0.36*cm, f"t = {t:.0f} h")
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(GRAY)
        canvas.drawRightString(PAGE_W - MARGIN, header_y + 0.08*cm, f"Gerado em {now}")

        # Rodapé com autoria e contato
        footer_y = 1.15*cm
        canvas.setStrokeColor(colors.HexColor("#dbe5f0"))
        canvas.setLineWidth(0.5)
        canvas.line(MARGIN, footer_y, PAGE_W - MARGIN, footer_y)

        canvas.setFont("Helvetica-Bold", 7.2)
        canvas.setFillColor(NAVY)
        canvas.drawString(MARGIN, 0.78*cm, "Desenvolvido por: Francisco Edson Lopes da Silva")

        canvas.setFont("Helvetica", 7.2)
        canvas.setFillColor(GRAY)
        canvas.drawCentredString(PAGE_W / 2, 0.78*cm, "Contato: contato@fcoelds.dev.br")

        canvas.setFont("Helvetica", 7.2)
        canvas.setFillColor(GRAY)
        canvas.drawRightString(PAGE_W - MARGIN, 0.78*cm, f"Pag. {doc.page}")

        canvas.restoreState()

    frame = Frame(
        MARGIN, 1.8*cm,
        CONTENT_W, PAGE_H - 1.8*cm - 2.2*cm,
        leftPadding=0, rightPadding=0,
        topPadding=0, bottomPadding=0,
    )
    template = PageTemplate(id="main", frames=[frame], onPage=_header_footer)
    doc = BaseDocTemplate(
        buf, pagesize=A4,
        leftMargin=MARGIN, rightMargin=MARGIN,
        topMargin=2.4*cm, bottomMargin=2.0*cm,
        title=f"RBD — {system_name}",
        author=analyst or "rbd-graph",
    )
    doc.addPageTemplates([template])

    story = []

    # ── CAPA ──────────────────────────────────────────────────────────────────
    story.append(Spacer(1, 1.5*cm))
    story.append(HRFlowable(width=CONTENT_W, thickness=3, color=NAVY))
    story.append(Spacer(1, 0.4*cm))
    story.append(Paragraph("RELATÓRIO DE ESTUDO RBD", s["subtitle"]))
    story.append(Paragraph(system_name, s["title"]))
    story.append(Spacer(1, 0.3*cm))
    story.append(HRFlowable(width=CONTENT_W, thickness=0.5, color=GRAY))
    story.append(Spacer(1, 0.8*cm))

    # Bloco de identificação
    id_data = [
        ["Sistema",        system_name],
        ["Instante de avaliação", f"t = {t:.0f} h"],
        [f"{metric_name} do sistema", f"{metric_symbol}(t) = {R_sys*100:.2f}%"],
        ["Data de geração", now],
    ]
    if analyst:
        id_data.append(["Analista", analyst])
    if company:
        id_data.append(["Empresa / Unidade", company])

    id_table = Table(id_data, colWidths=[5*cm, CONTENT_W - 5*cm])
    id_table.setStyle(TableStyle([
        ("FONTNAME",    (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME",    (1, 0), (1, -1), "Helvetica"),
        ("FONTSIZE",    (0, 0), (-1, -1), 9),
        ("TEXTCOLOR",   (0, 0), (0, -1), NAVY),
        ("TEXTCOLOR",   (1, 0), (1, -1), DGRAY),
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [WHITE, LGRAY]),
        ("TOPPADDING",  (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("GRID",        (0, 0), (-1, -1), 0.3, colors.HexColor("#e2e8f0")),
    ]))
    story.append(id_table)
    story.append(Spacer(1, 0.55*cm))

    story.append(Paragraph("Resumo executivo", s["section"]))
    story.append(_executive_summary_table(
        system_name=system_name,
        t=t,
        context=context,
        system_value=R_sys,
        metrics=metrics,
        sim_data=sim_data,
        s=s,
    ))
    story.append(Spacer(1, 0.65*cm))

    # Sumário do conteúdo
    story.append(Paragraph("Conteúdo deste relatório:", s["section"]))
    items = ["1. Diagrama RBD com visão geral e detalhes ampliados por subsistema"]
    items.append("2. Sumário hierárquico e gráficos de confiabilidade")
    items.append("3. Tabela de métricas analíticas (R(t), MTTF, B10, IB, CI, Feasibility)")
    if arinc_data:
        if arinc_data.get("error"):
            items.append("4. Nota ARINC-IC — não aplicável a este sistema")
        else:
            items.append("4. Alocação ARINC-IC — metas de MTBF por componente")
    if sim_data:
        items.append(f"{'5' if arinc_data else '4'}. Simulação RAM — A(t), ENF, MTTR simulado")
    if maintenance_data:
        items.append("Análise de custo ótimo de manutenção por bloco")

    for item in items:
        story.append(Paragraph(f"   {item}", s["body"]))

    story.append(PageBreak())

    # ── DIAGRAMA RBD ──────────────────────────────────────────────────────────
    story.append(Paragraph("1. Diagrama RBD — visão geral", s["section"]))
    story.append(HRFlowable(width=CONTENT_W, thickness=0.5, color=colors.HexColor("#e2e8f0")))
    story.append(Spacer(1, 0.3*cm))

    img = _svg_to_image(svg_str, CONTENT_W, 17*cm)
    if hasattr(img, "drawOn"):
        story.append(img)
    else:
        msg = img if isinstance(img, str) else "svglib não retornou um Drawing válido"
        story.append(Paragraph(
            f"[Diagrama não disponível - {msg}]",
            s["note"]
        ))

    story.append(Spacer(1, 0.3*cm))
    story.append(Paragraph(
        "Colorização: verde = R ≥ 0,90 (confiável)  |  "
        "amarelo = 0,70 ≤ R < 0,90 (atenção)  |  "
        "vermelho = R < 0,70 (crítico)",
        s["note"]
    ))

    for index, (detail_name, detail_svg) in enumerate(diagram_details or [], 1):
        story.append(PageBreak())
        story.append(Paragraph(f"1.{index} Detalhe — {xml_escape(detail_name)}", s["section"]))
        story.append(HRFlowable(width=CONTENT_W, thickness=0.5, color=colors.HexColor("#e2e8f0")))
        story.append(Spacer(1, 0.35*cm))
        detail_img = _svg_to_image(detail_svg, CONTENT_W, 16*cm)
        if hasattr(detail_img, "drawOn"):
            story.append(detail_img)
        else:
            msg = detail_img if isinstance(detail_img, str) else "svglib não retornou um Drawing válido"
            story.append(Paragraph(f"[Detalhe não disponível - {msg}]", s["note"]))
        story.append(Spacer(1, 0.3*cm))
        story.append(Paragraph(
            "Este detalhe preserva a mesma topologia e métricas da visão geral, em escala ampliada.",
            s["note"],
        ))

    story.append(PageBreak())

    # ── MÉTRICAS ANALÍTICAS ───────────────────────────────────────────────────
    story.append(Paragraph("2. Métricas Analíticas por Componente", s["section"]))
    story.append(HRFlowable(width=CONTENT_W, thickness=0.5, color=colors.HexColor("#e2e8f0")))
    story.append(Spacer(1, 0.3*cm))

    # KPIs do sistema
    c_sys = _color_for_metric(R_sys, context["color_metric"])
    sys_kpis = [
        [f"{metric_name} do sistema", f"{metric_symbol}(t={t:.0f}h) = {R_sys*100:.2f}%"],
        [f"{complement_name} do sistema", f"{1-R_sys:.2%}"],
    ]
    kpi_table = Table(sys_kpis, colWidths=[6*cm, CONTENT_W - 6*cm])
    kpi_table.setStyle(TableStyle([
        ("FONTNAME",    (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME",    (1, 0), (1, -1), "Courier-Bold"),
        ("FONTSIZE",    (0, 0), (-1, -1), 9),
        ("TEXTCOLOR",   (0, 0), (0, -1), NAVY),
        ("TEXTCOLOR",   (1, 0), (1, -1), c_sys),
        ("BACKGROUND",  (0, 0), (-1, -1), LGRAY),
        ("TOPPADDING",  (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("GRID",        (0, 0), (-1, -1), 0.3, colors.HexColor("#e2e8f0")),
    ]))
    story.append(kpi_table)
    story.append(Spacer(1, 0.4*cm))
    summary_table = _hierarchical_summary_table(summary_data or {}, s)
    if summary_table:
        story.append(Paragraph("2.1 Sumário Hierárquico do Sistema", s["section"]))
        story.append(Paragraph(
            "Decomposição do resultado do sistema por gate, bloco e modo de falha.",
            s["body"],
        ))
        story.append(summary_table)
        story.append(Spacer(1, 0.4*cm))
    reliability_chart = _reliability_curves_chart(reliability_chart_data or {}, CONTENT_W)
    availability_chart = _availability_curve_chart(sim_data or {}, CONTENT_W)
    availability_chart_placed = False
    if reliability_chart:
        story.append(Paragraph("Curvas analíticas — sistema e componentes críticos:", s["body"]))
        story.append(Spacer(1, 0.2*cm))
        story.append(reliability_chart)
        if availability_chart:
            story.append(Spacer(1, 0.25*cm))
            story.append(Paragraph("Disponibilidade simulada ao longo da missão:", s["body"]))
            story.append(Spacer(1, 0.15*cm))
            story.append(availability_chart)
            availability_chart_placed = True
        story.append(PageBreak())
        story.append(Paragraph("2.2 Tabelas Analíticas", s["section"]))
        story.append(HRFlowable(width=CONTENT_W, thickness=0.5, color=colors.HexColor("#e2e8f0")))
        story.append(Spacer(1, 0.3*cm))

    critical_table = _critical_components_table(metrics, s)
    if critical_table:
        story.append(KeepTogether([
            Paragraph("Componentes críticos por CI:", s["body"]),
            Spacer(1, 0.15*cm),
            critical_table,
            Spacer(1, 0.35*cm),
        ]))

    story.append(Paragraph("Métricas por componente:", s["body"]))
    story.append(Spacer(1, 0.2*cm))
    story.append(_metrics_table(metrics, t, s, metric_kind=context["color_metric"]))
    story.append(Spacer(1, 0.3*cm))
    story.append(Paragraph(
        "IB = Índice de Birnbaum (sensibilidade estrutural)  |  "
        "CI = Índice de Criticidade  |  "
        "B10 = tempo em que 10% dos componentes falharam  |  "
        "Feasibility = dificuldade de melhoria [0–1)",
        s["note"]
    ))

    # ── ARINC-IC ──────────────────────────────────────────────────────────────
    if arinc_data:
        story.append(PageBreak())
        title = "3. Nota ARINC-IC" if arinc_data.get("error") else "3. Alocação ARINC-IC"
        story.append(Paragraph(title, s["section"]))
        story.append(HRFlowable(width=CONTENT_W, thickness=0.5, color=colors.HexColor("#e2e8f0")))
        story.append(Spacer(1, 0.3*cm))

        if arinc_data.get("error"):
            story.append(Paragraph(
                f"MTBF alvo informado: <b>{arinc_data.get('mtbf_system_req', 0):,.0f} h</b>",
                s["body"],
            ))
            story.append(Paragraph(
                "Não foi possível calcular a alocação ARINC-IC. "
                f"Motivo: {xml_escape(str(arinc_data['error']))}",
                s["note"],
            ))
            story.append(Paragraph(
                "Revise a elegibilidade dos blocos, os limites r_max e o requisito do sistema.",
                s["note"],
            ))
            story.append(Spacer(1, 0.3*cm))
        else:
            story.append(Paragraph(
                f"MTBF alvo do sistema: <b>{arinc_data.get('mtbf_system_req', 0):,.0f} h</b>  |  "
                f"Limiar feasibility: <b>{arinc_data.get('feasibility_threshold', 0.75)}</b>  |  "
                f"R atual(t): <b>{arinc_data.get('R_system', 0):.4f}</b>  |  "
                f"R após alocação(t): <b>{arinc_data.get('R_system_allocated', 0):.4f}</b>",
                s["body"]
            ))
            story.append(Spacer(1, 0.3*cm))
            story.append(_arinc_table(arinc_data, s))
            story.append(Spacer(1, 0.3*cm))
            story.append(Paragraph(
                "Gap > 0 → MTBF alvo acima do atual — revisar periodicidade do plano PM  |  "
                "Gap < 0 → componente acima da meta — pode relaxar frequência  |  "
                "CAPEX → ΔR > 10%, dificilmente atingível só com manutenção",
                s["note"]
            ))
            story.append(Spacer(1, 0.3*cm))
            note = arinc_data.get("method_note", "")
            if note:
                story.append(Paragraph(note, s["note"]))

    # ── SIMULAÇÃO RAM ─────────────────────────────────────────────────────────
    if sim_data:
        sec_n = "4" if arinc_data else "3"
        story.append(PageBreak())
        story.append(Paragraph(f"{sec_n}. Simulação RAM — Monte Carlo", s["section"]))
        story.append(HRFlowable(width=CONTENT_W, thickness=0.5, color=colors.HexColor("#e2e8f0")))
        story.append(Spacer(1, 0.3*cm))

        # KPIs de disponibilidade
        ic_pct = int(sim_data.get("confidence", 0.90) * 100)
        A      = sim_data.get("A_mean", 0)
        sim_kpis = [
            ["Disponibilidade média",   f"A = {A*100:.4f}%"],
            [f"IC {ic_pct}%",           f"[{sim_data.get('A_p_lo',0)*100:.4f}%, {sim_data.get('A_p_hi',0)*100:.4f}%]"],
            ["ENF — sistema",           f"{sim_data.get('ENF_system',0):.2f} falhas em {sim_data.get('T_missao',0):.0f} h"],
            ["MTTR simulado",           f"{sim_data.get('MTTR_sim',0):.1f} h"],
            ["Iterações / Workers",     f"N = {sim_data.get('n_sim',0):,}  |  {sim_data.get('n_workers',1)} worker(s)  |  {sim_data.get('elapsed_s',0):.1f} s"],
        ]
        sim_kpi_table = Table(sim_kpis, colWidths=[5*cm, CONTENT_W - 5*cm])
        sim_kpi_table.setStyle(TableStyle([
            ("FONTNAME",    (0, 0), (0, -1), "Helvetica-Bold"),
            ("FONTNAME",    (1, 0), (1, -1), "Courier"),
            ("FONTSIZE",    (0, 0), (-1, -1), 9),
            ("TEXTCOLOR",   (0, 0), (0, -1), NAVY),
            ("TEXTCOLOR",   (1, 0), (1, -1), DGRAY),
            ("ROWBACKGROUNDS", (0, 0), (-1, -1), [WHITE, LGRAY]),
            ("TOPPADDING",  (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("GRID",        (0, 0), (-1, -1), 0.3, colors.HexColor("#e2e8f0")),
        ]))
        story.append(sim_kpi_table)
        story.append(Spacer(1, 0.4*cm))

        # Exibe A(t) nesta seção apenas quando não foi posicionada logo abaixo
        # da curva analítica de confiabilidade.
        ram_chart = None if availability_chart_placed else availability_chart
        if ram_chart:
            story.append(Paragraph("Curva RAM — disponibilidade ao longo da missão:", s["body"]))
            story.append(Spacer(1, 0.2*cm))
            story.append(ram_chart)
            story.append(PageBreak())
            story.append(Paragraph(f"{sec_n}.1 Tabelas da Simulação RAM", s["section"]))
            story.append(HRFlowable(width=CONTENT_W, thickness=0.5, color=colors.HexColor("#e2e8f0")))
            story.append(Spacer(1, 0.3*cm))

        curves_table = _sim_curves_table(sim_data, s)
        if curves_table is not None:
            story.append(KeepTogether([
                Paragraph("Curvas RAM — pontos representativos:", s["body"]),
                Spacer(1, 0.2*cm),
                curves_table,
                Spacer(1, 0.35*cm),
            ]))

        maintainability_table = _maintainability_table(sim_data, s)
        if maintainability_table is not None:
            story.append(KeepTogether([
                Paragraph("Mantenabilidade M(t) — percentis de reparo:", s["body"]),
                Spacer(1, 0.2*cm),
                maintainability_table,
                Spacer(1, 0.35*cm),
            ]))

        # Tabela por bloco
        story.append(Spacer(1, 0.1*cm))
        story.append(Paragraph("Resultados por componente:", s["body"]))
        story.append(Spacer(1, 0.2*cm))
        story.append(_sim_blocks_table(sim_data, s))
        story.append(Spacer(1, 0.3*cm))
        story.append(Paragraph(
            "A sim = disponibilidade média simulada do componente durante a missão  |  "
            "MTTF sim = T_missao / ENF  |  "
            "Δ% = |MTTF_sim − MTTF_analítico| / MTTF_analítico × 100  |  "
            "ENF = número esperado de falhas em T_missao  |  "
            "Iter. c/ falha = % de iterações com ≥ 1 falha no componente",
            s["note"]
        ))
        story.append(Spacer(1, 0.3*cm))
        note = sim_data.get("method_note", "")
        if note:
            story.append(Paragraph(note, s["note"]))

    for cost_data in (maintenance_data or []):
        story.append(PageBreak())
        story.append(Paragraph("Custo ótimo de manutenção preventiva", s["section"]))
        story.append(HRFlowable(width=CONTENT_W, thickness=0.5, color=colors.HexColor("#e2e8f0")))
        story.append(Spacer(1, 0.3*cm))
        if cost_data.get("error"):
            story.append(Paragraph(f"Bloco: {xml_escape(cost_data['block'])}. "
                                   f"Cálculo não realizado: {xml_escape(cost_data['error'])}", s["body"]))
            continue
        story.append(Paragraph(
            f"Bloco: {xml_escape(cost_data['block'])}. " + ("WARA∞ / Kijima II." if cost_data.get("method") == "wara_infinity" else "Política de substituição por idade."),
            s["body"],
        ))
        rows = [
            ["Custo PMM / preventivo (Cp)", f"{cost_data['preventive_cost']:,.2f}"],
            ["Custo corretivo (Cf)", f"{cost_data['corrective_cost']:,.2f}"],
            ["Política recomendada",
             f"Limite: {cost_data['optimal_virtual_age']:.3f} h (idade virtual)"
             if cost_data.get("recommended_strategy") == "failure_limit" else
             "Operar até a falha" if cost_data["optimal_interval"] is None else
             f"{'PM estática' if cost_data.get('method') == 'wara_infinity' else 'Trocar'} em {cost_data['optimal_interval']:.3f} h"],
            ["Operar até a falha", f"{cost_data['run_to_failure_rate']:.8g} / h"],
            ["Custo mínimo de longo prazo", f"{cost_data['minimum_cost_rate']:.8g} / h"],
            ["Economia estimada", f"{cost_data['savings_percent']:.2f}%"],
        ]
        if cost_data.get("method") == "wara_infinity":
            for label, field, cost in [
                ("Intervalo estático", "static_interval", "static_cost_rate"),
                ("Limite de idade virtual", "failure_limit_age", "failure_limit_cost_rate"),
            ]:
                parameter = cost_data[field]
                rows.append([label, ("Sem PM" if parameter is None else f"{parameter:.3f} h")
                             + f" | {cost_data[cost]:.6g} / h"])
        table = Table(rows, colWidths=[7*cm, CONTENT_W-7*cm])
        table.setStyle(TableStyle([
            ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
            ("FONTNAME", (1, 0), (1, -1), "Courier"),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("ROWBACKGROUNDS", (0, 0), (-1, -1), [WHITE, LGRAY]),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
        ]))
        story.append(table)
        story.append(Spacer(1, 0.4*cm))
        chart = _maintenance_cost_chart(cost_data, CONTENT_W)
        if chart:
            story.append(chart)
        story.append(Spacer(1, 0.3*cm))
        story.append(Paragraph(xml_escape(cost_data["method_note"]), s["note"]))
    # ── Constrói ──────────────────────────────────────────────────────────────
    doc.build(story)
    return buf.getvalue()
