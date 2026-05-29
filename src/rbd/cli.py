"""
cli.py — CLI Typer: client HTTP da FastAPI
"""
from __future__ import annotations

import os
import sys
from typing import Optional

import httpx
import typer
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table
from rich import print as rprint

load_dotenv()

API_URL = os.getenv("API_URL", "http://localhost:8000")
console = Console()
app = typer.Typer(help="RBD Graph Calculator", no_args_is_help=True)

system_app = typer.Typer(help="Gerenciar sistemas RBD", no_args_is_help=True)
block_app  = typer.Typer(help="Gerenciar blocos", no_args_is_help=True)
gate_app   = typer.Typer(help="Gerenciar gates", no_args_is_help=True)

app.add_typer(system_app, name="system")
app.add_typer(block_app,  name="block")
app.add_typer(gate_app,   name="gate")


# ─────────────────────────────────────────────────────────────────────────────
# HTTP HELPER
# ─────────────────────────────────────────────────────────────────────────────

def _req(method: str, path: str, **kwargs) -> dict | None:
    url = f"{API_URL}{path}"
    try:
        r = httpx.request(method, url, timeout=30, **kwargs)
    except httpx.ConnectError:
        console.print(f"[red][ERROR] Não foi possível conectar à API em {API_URL}[/red]")
        sys.exit(1)

    if r.status_code == 204:
        return None

    if not r.is_success:
        detail = r.json().get("detail", r.text)
        console.print(f"[red][ERROR] {detail}[/red]")
        sys.exit(1)

    return r.json()


# ─────────────────────────────────────────────────────────────────────────────
# SYSTEM
# ─────────────────────────────────────────────────────────────────────────────

@system_app.command("create")
def system_create(name: str = typer.Argument(..., help="Nome do sistema")):
    """Cria um novo sistema RBD."""
    _req("POST", "/systems", json={"name": name})
    console.print(f"[green]✓ Sistema '{name}' criado.[/green]")


@system_app.command("list")
def system_list():
    """Lista todos os sistemas."""
    data = _req("GET", "/systems")
    if not data:
        console.print("[yellow]Nenhum sistema encontrado.[/yellow]")
        return
    t = Table("Sistema")
    for s in data:
        t.add_row(s["name"])
    console.print(t)


@system_app.command("delete")
def system_delete(name: str = typer.Argument(..., help="Nome do sistema")):
    """Deleta sistema e todos os seus blocos e gates."""
    typer.confirm(f"Deletar sistema '{name}' e todos os seus dados?", abort=True)
    _req("DELETE", f"/systems/{name}")
    console.print(f"[green]✓ Sistema '{name}' deletado.[/green]")


# ─────────────────────────────────────────────────────────────────────────────
# BLOCK
# ─────────────────────────────────────────────────────────────────────────────

@block_app.command("add")
def block_add(
    name:         str           = typer.Argument(..., help="Nome do bloco"),
    system:       str           = typer.Option(...,   "--system",       "-s"),
    ttf:          Optional[str] = typer.Option(None,  "--ttf",          "-t", help="TTFs separados por vírgula (opcional se usar modos de falha)"),
    repairable:   bool          = typer.Option(False, "--repairable",         help="Componente reparável"),
    repair_times: Optional[str] = typer.Option(None,  "--repair-times",       help="Tempos de reparo separados por vírgula"),
    feasibility:  float         = typer.Option(0.5,   "--feasibility",  "-f", help="Dificuldade de melhoria 0=fácil 0.99=quase impossível"),
    r_max:        float         = typer.Option(1.0,   "--r-max",              help="Confiabilidade máxima atingível pelo componente (ex: 0.99)"),
):
    """Adiciona um bloco ao sistema."""
    ttf_list = []
    if ttf:
        try:
            ttf_list = [float(x.strip()) for x in ttf.split(",")]
        except ValueError:
            console.print("[red][ERROR] TTFs devem ser números separados por vírgula.[/red]")
            raise typer.Exit(1)

    rt_list = []
    if repair_times:
        try:
            rt_list = [float(x.strip()) for x in repair_times.split(",")]
        except ValueError:
            console.print("[red][ERROR] repair-times devem ser números separados por vírgula.[/red]")
            raise typer.Exit(1)

    _req("POST", f"/systems/{system}/blocks", json={
        "name": name, "ttf": ttf_list,
        "repairable": repairable, "repair_times": rt_list,
        "feasibility": feasibility, "r_max": r_max,
    })
    tag = "[yellow]reparável[/yellow]" if repairable else "não reparável"
    console.print(f"[green]✓ Bloco '{name}' ({tag}, feasibility={feasibility}, r_max={r_max}) adicionado.[/green]")


@block_app.command("history")
def block_history(
    block:  str = typer.Argument(..., help="Nome do bloco"),
    system: str = typer.Option(..., "--system", "-s"),
):
    """Lista histórico de snapshots de confiabilidade de um bloco."""
    data = _req("GET", f"/systems/{system}/blocks/{block}/history")
    if not data:
        console.print("[yellow]Nenhum snapshot encontrado. Rode rbd calc primeiro.[/yellow]")
        return

    console.rule(f"[bold cyan]Histórico — {block} ({system})[/bold cyan]")
    t_hist = Table(
        "Timestamp", "t (h)", "R compon.", "R equip.", "R sistema",
        "MTTF", "IB", "CI", "Distribuição",
        show_lines=True,
    )
    for sn in data:
        c_c = "green" if sn["R_t"]           >= 0.9 else "yellow" if sn["R_t"]           >= 0.7 else "red"
        c_e = "green" if sn["R_equipamento"] >= 0.9 else "yellow" if sn["R_equipamento"] >= 0.7 else "red"
        c_s = "green" if sn["R_sistema"]     >= 0.9 else "yellow" if sn["R_sistema"]     >= 0.7 else "red"
        t_hist.add_row(
            sn["timestamp"][:19].replace("T", " "),
            str(sn["t"]),
            f"[{c_c}]{sn['R_t']:.4f}[/{c_c}]",
            f"[{c_e}]{sn['R_equipamento']:.4f}[/{c_e}]",
            f"[{c_s}]{sn['R_sistema']:.4f}[/{c_s}]",
            f"{sn['mttf']:.1f}",
            f"{sn['birnbaum_importance']:.4f}",
            f"{sn['criticality_importance']:.4f}",
            sn["dist"],
        )
    console.print(t_hist)
    """Lista blocos de um sistema."""
    data = _req("GET", f"/systems/{system}/blocks")
    if not data:
        console.print("[yellow]Nenhum bloco encontrado.[/yellow]")
        return
    t = Table("Bloco", "TTFs", "N")
    for b in data:
        ttfs = ", ".join(str(v) for v in b["ttf"][:5])
        if len(b["ttf"]) > 5:
            ttfs += f" ... (+{len(b['ttf'])-5})"
        t.add_row(b["name"], ttfs, str(len(b["ttf"])))
    console.print(t)


@block_app.command("connect")
def block_connect(
    block:  str = typer.Argument(..., help="Nome do bloco"),
    system: str = typer.Option(..., "--system", "-s"),
    gate:   str = typer.Option(..., "--gate",   "-g", help="Gate destino"),
):
    """Conecta bloco a um gate."""
    _req("POST", f"/systems/{system}/blocks/{block}/connect", json={"gate": gate})
    console.print(f"[green]✓ Bloco '{block}' → Gate '{gate}'.[/green]")


@block_app.command("mode-add")
def mode_add(
    block:  str = typer.Argument(..., help="Nome do bloco"),
    system: str = typer.Option(..., "--system", "-s"),
    name:   str = typer.Option(..., "--name",   "-n", help="Nome do modo de falha"),
    ttf:    str = typer.Option(..., "--ttf",    "-t", help="TTFs separados por vírgula"),
):
    """Adiciona um modo de falha a um bloco."""
    try:
        ttf_list = [float(x.strip()) for x in ttf.split(",")]
    except ValueError:
        console.print("[red][ERROR] TTFs devem ser números separados por vírgula.[/red]")
        raise typer.Exit(1)
    _req("POST", f"/systems/{system}/blocks/{block}/modes",
         json={"name": name, "ttf": ttf_list})
    console.print(f"[green]✓ Modo '{name}' adicionado ao bloco '{block}'.[/green]")


@block_app.command("mode-list")
def mode_list(
    block:  str = typer.Argument(..., help="Nome do bloco"),
    system: str = typer.Option(..., "--system", "-s"),
):
    """Lista modos de falha de um bloco."""
    data = _req("GET", f"/systems/{system}/blocks/{block}/modes")
    if not data:
        console.print("[yellow]Nenhum modo de falha cadastrado.[/yellow]")
        return
    t = Table("Modo de Falha", "TTFs", "N")
    for m in data:
        ttfs = ", ".join(str(v) for v in m["ttf"][:5])
        if len(m["ttf"]) > 5:
            ttfs += f" ... (+{len(m['ttf'])-5})"
        t.add_row(m["name"], ttfs, str(len(m["ttf"])))
    console.print(t)


@block_app.command("mode-delete")
def mode_delete(
    block:  str = typer.Argument(..., help="Nome do bloco"),
    system: str = typer.Option(..., "--system", "-s"),
    name:   str = typer.Option(..., "--name", "-n", help="Nome do modo de falha"),
):
    """Remove um modo de falha de um bloco."""
    typer.confirm(f"Remover modo '{name}' do bloco '{block}'?", abort=True)
    _req("DELETE", f"/systems/{system}/blocks/{block}/modes/{name}")
    console.print(f"[green]✓ Modo '{name}' removido.[/green]")


@block_app.command("mode-append")
def mode_append(
    block:  str = typer.Argument(..., help="Nome do bloco"),
    system: str = typer.Option(..., "--system", "-s"),
    name:   str = typer.Option(..., "--name",   "-n", help="Nome do modo de falha"),
    ttf:    str = typer.Option(..., "--ttf",    "-t", help="Novos TTFs separados por vírgula"),
):
    """Acrescenta novos TTFs ao histórico de um modo de falha existente."""
    try:
        ttf_list = [float(x.strip()) for x in ttf.split(",")]
    except ValueError:
        console.print("[red][ERROR] TTFs devem ser números separados por vírgula.[/red]")
        raise typer.Exit(1)

    data = _req("PATCH", f"/systems/{system}/blocks/{block}/modes/{name}/ttf",
                json={"ttf": ttf_list})
    total = len(data["ttf"])
    console.print(f"[green]✓ {len(ttf_list)} TTF(s) adicionado(s) ao modo '{name}'. Total: {total} registros.[/green]")


# ─────────────────────────────────────────────────────────────────────────────
# GATE
# ─────────────────────────────────────────────────────────────────────────────

@gate_app.command("add")
def gate_add(
    name:   str = typer.Argument(..., help="Nome do gate"),
    system: str = typer.Option(..., "--system", "-s"),
    type_:  str = typer.Option(..., "--type",   "-t", help="series | parallel | koon"),
    k:      int = typer.Option(1,   "--k",            help="k (apenas para koon)"),
):
    """Cria um gate lógico no sistema."""
    if type_ not in ("series", "parallel", "koon"):
        console.print("[red][ERROR] --type deve ser: series, parallel ou koon[/red]")
        raise typer.Exit(1)
    _req("POST", f"/systems/{system}/gates", json={"name": name, "type": type_, "k": k})
    label = f"{k}-out-of-n" if type_ == "koon" else type_
    console.print(f"[green]✓ Gate '{name}' ({label}) criado.[/green]")


@gate_app.command("list")
def gate_list(system: str = typer.Option(..., "--system", "-s")):
    """Lista gates de um sistema."""
    data = _req("GET", f"/systems/{system}/gates")
    if not data:
        console.print("[yellow]Nenhum gate encontrado.[/yellow]")
        return
    t = Table("Gate", "Tipo", "k")
    for g in data:
        label = f"{g['k']}-out-of-n" if g["type"] == "koon" else g["type"]
        t.add_row(g["name"], label, str(g["k"]))
    console.print(t)


@gate_app.command("connect")
def gate_connect(
    gate:        str = typer.Argument(..., help="Gate origem"),
    system:      str = typer.Option(...,    "--system",      "-s"),
    to:          str = typer.Option(...,    "--to",                help="Nome do destino (gate ou sistema)"),
    target_type: str = typer.Option("gate", "--target-type", "-T", help="gate | system"),
):
    """Conecta gate a outro gate ou ao sistema."""
    if target_type not in ("gate", "system"):
        console.print("[red][ERROR] --target-type deve ser: gate ou system[/red]")
        raise typer.Exit(1)
    _req("POST", f"/systems/{system}/gates/{gate}/connect",
         json={"target": to, "target_type": target_type})
    arrow = "Sistema" if target_type == "system" else f"Gate '{to}'"
    console.print(f"[green]✓ Gate '{gate}' → {arrow}.[/green]")


# ─────────────────────────────────────────────────────────────────────────────
# CALC
# ─────────────────────────────────────────────────────────────────────────────

@app.command()
def calc(
    system: str           = typer.Argument(...,  help="Nome do sistema"),
    t:      float         = typer.Option(...,    "--t",     help="Instante t para R(t)"),
    bx:     float         = typer.Option(10.0,   "--bx",    help="Percentil Bx (ex: 10 para B10, 5 para B5)"),
    curve:  Optional[str] = typer.Option(None,   "--curve", help="Instantes adicionais ex: 500,1000,3000"),
):
    """Calcula R(t) e métricas do sistema."""
    params: dict = {"t": t, "bx": bx}
    if curve:
        params["curve"] = curve

    data = _req("GET", f"/systems/{system}/calc", params=params)


    def _bar(r: float, width: int = 25) -> str:
        filled = int(r * width)
        return "█" * filled + "░" * (width - filled)

    console.rule(f"[bold cyan]RBD — {data['system']}[/bold cyan]")

    # ── Sistema não reparável ─────────────────────────────────────────────
    if data.get("blocks_nr"):
        t_block = Table(
            "Rank", "Bloco", "Distribuição",
            f"R(t={t})", "MTTF", f"B{bx:.0f} Life", f"λ(t={t})",
            "IB(t)", "CI(t)", "AICc ▲", "Barra",
            show_lines=True,
        )
        for rank, b in enumerate(data["blocks_nr"], 1):
            m    = b["metrics"]
            best = next((a for a in b["aicc_table"] if a["selected"]), None)
            c    = _color(b["R_t"])
            ic   = "red" if rank == 1 else "yellow" if rank == 2 else "white"
            t_block.add_row(
                f"[{ic}]#{rank}[/{ic}]",
                b["name"], b["dist"],
                f"[{c}]{b['R_t']:.6f}[/{c}]",
                f"{m['mttf']:.1f}",
                f"{m['bx_life']:.1f}" if m["bx_life"] != float("inf") else "∞",
                f"{m['hazard_t']:.2e}",
                f"{m['birnbaum_importance']:.4f}",
                f"[{ic}]{m['criticality_importance']:.4f}[/{ic}]",
                f"{best['aicc']:.2f}" if best else "—",
                f"[{c}]{_bar(b['R_t'])}[/{c}]",
            )
        console.print(t_block)

        R  = data["R"]
        sm = data["metrics"]
        c  = _color(R)
        console.print()
        console.print(f"  [bold]Sistema (confiabilidade):[/bold]")
        console.print(f"  R(t={t})  = [{c}]{R:.6f}  ({R*100:.4f}%)[/{c}]  {_bar(R)}")
        console.print(f"  F(t={t})  = {data['F']:.6f}  ({data['F']*100:.4f}%)")
        console.print(f"  MTTF     = {sm['mttf']:.2f} h")
        bx_str = f"{sm['bx_life']:.2f} h" if sm.get("bx_life") not in (None, float("inf")) else "∞"
        console.print(f"  B{bx:.0f} Life = {bx_str}")

        console.print()
        console.rule("[dim]Seleção de distribuição por AICc + Anderson-Darling[/dim]")
        for b in data["blocks_nr"]:
            warn_tag = " [yellow bold]⚠ AD[/yellow bold]" if b.get("ad_warn") else ""
            console.print(f"  [bold]{b['name']}[/bold]{warn_tag}")
            if b.get("failure_modes"):
                console.print(f"  [dim]  Modos de falha (riscos competitivos):[/dim]")
                for fm in b["failure_modes"]:
                    fm_warn = " [yellow]⚠ AD[/yellow]" if fm.get("ad_warn") else ""
                    console.print(f"    ◦ {fm['name']:<20} R(t)={fm['R_t']:.6f}  {fm['dist']}{fm_warn}")
            else:
                for a in b["aicc_table"]:
                    mark = " [green]◀ selecionado[/green]" if a["selected"] else ""
                    ad_flag = " [yellow]⚠ ajuste questionável[/yellow]" if a["ad_warn"] else ""
                    console.print(f"    {a['dist_type']:<14}  AICc = {a['aicc']:>8.2f}  AD = {a['ad']:>6.4f}{mark}{ad_flag}")
        
        # Warning consolidado se algum bloco tem ajuste questionável
        warn_blocks = [b["name"] for b in data["blocks_nr"] if b.get("ad_warn")]
        if warn_blocks:
            console.print()
            console.print(f"  [yellow bold]⚠  Ajuste AD questionável em: {', '.join(warn_blocks)}[/yellow bold]")
            console.print(f"  [yellow]   Recomendado: coletar mais dados ou revisar a distribuição selecionada.[/yellow]")

    # ── Sistema reparável ─────────────────────────────────────────────────
    if data.get("blocks_r"):
        t_rga = Table(
            "Rank", "Bloco", "Modelo",
            "β", "Tendência", "MTTF(atual)", "ρ(t_op)",
            "MTTR", "A", "IB", "CI",
            show_lines=True,
        )
        for rank, b in enumerate(data["blocks_r"], 1):
            m  = b["metrics"]
            ic = "red" if rank == 1 else "yellow" if rank == 2 else "white"
            ca = _color(m["availability"])
            trend_color = {"melhoria": "green", "estável": "yellow", "deterioração": "red"}
            tc = trend_color.get(m["trend"], "white")
            t_rga.add_row(
                f"[{ic}]#{rank}[/{ic}]",
                b["name"], b["model"],
                f"{m['beta']:.4f}",
                f"[{tc}]{m['trend']}[/{tc}]",
                f"{m['mttf_at_t']:.1f} h",
                f"{m['intensity_at_t']:.4e}",
                f"{m['mttr']:.1f} h",
                f"[{ca}]{m['availability']:.4f}[/{ca}]",
                f"{m['birnbaum_importance']:.4f}",
                f"[{ic}]{m['criticality_importance']:.4f}[/{ic}]",
            )
        console.print(t_rga)

        A  = data["availability"]
        ca = _color(A)
        console.print()
        console.print(f"  [bold]Sistema (disponibilidade):[/bold]")
        console.print(f"  A = [{ca}]{A:.6f}  ({A*100:.4f}%)[/{ca}]  {_bar(A)}")

    # ── Curva R(t) ────────────────────────────────────────────────────────
    if data.get("curve"):
        console.print()
        console.rule("[dim]Curva R(t)[/dim]")
        t_curve = Table("t (h)", "R(t)", "%", "Barra")
        for ct, cr in data["curve"]:
            c = _color(cr)
            t_curve.add_row(
                str(ct),
                f"[{c}]{cr:.6f}[/{c}]",
                f"[{c}]{cr*100:.2f}%[/{c}]",
                f"[{c}]{_bar(cr)}[/{c}]",
            )
        console.print(t_curve)


def _color(r: float) -> str:
    return "green" if r >= 0.9 else "yellow" if r >= 0.7 else "red"

if __name__ == "__main__":
    app()


@app.command()
def criteria(
    system: str   = typer.Argument(...,        help="Nome do sistema"),
    t:      float = typer.Option(...,  "--t",  help="Instante t para avaliação"),
    bx:     float = typer.Option(10.0, "--bx", help="Percentil Bx"),
):
    """Exporta critérios por componente para o PROMETHEE II."""
    data = _req("GET", f"/systems/{system}/criteria", params={"t": t, "bx": bx})

    console.rule(f"[bold cyan]Critérios PROMETHEE II — {data['system']}  t={t}h[/bold cyan]")

    R_sys = data.get("R_sistema")
    A_sys = data.get("A_sistema")
    if R_sys is not None:
        c = _color(R_sys)
        console.print(f"  R_sistema = [{c}]{R_sys:.6f} ({R_sys*100:.4f}%)[/{c}]")
    if A_sys is not None:
        c = _color(A_sys)
        console.print(f"  A_sistema = [{c}]{A_sys:.6f} ({A_sys*100:.4f}%)[/{c}]")
    console.print()

    t_crit = Table(
        "Rank", "Componente",
        "R(t)", "F(t)", "MTTF", f"B{bx:.0f} Life",
        "λ(t)", "IB", "CI",
        show_lines=True, title="Critérios para PROMETHEE II"
    )

    for rank, comp in enumerate(data["components"], 1):
        ic = "red" if rank == 1 else "yellow" if rank == 2 else "white"
        c  = _color(comp["R_t"])
        t_crit.add_row(
            f"[{ic}]#{rank}[/{ic}]",
            comp["component"],
            f"[{c}]{comp['R_t']:.6f}[/{c}]",
            f"{comp['F_t']:.6f}",
            f"{comp['mttf']:.1f}",
            f"{comp['bx_life']:.1f}" if comp["bx_life"] else "—",
            f"{comp['hazard_t']:.2e}",
            f"{comp['birnbaum_importance']:.4f}",
            f"[{ic}]{comp['criticality_importance']:.4f}[/{ic}]",
        )
    console.print(t_crit)
    console.print()
    console.print("[dim]Dica: consuma GET /systems/{system}/criteria para integrar com PROMETHEE II.[/dim]")


@app.command()
def optimize(
    system:   str   = typer.Argument(...,        help="Nome do sistema"),
    t:        float = typer.Option(...,  "--t",  help="Instante t para análise"),
    r_target: float = typer.Option(...,  "--target", help="Meta de confiabilidade do sistema (ex: 0.95)"),
):
    """Alocação otimizada da confiabilidade — calcula R_meta por bloco."""
    data = _req("GET", f"/systems/{system}/optimize", params={"t": t, "r_target": r_target})

    console.rule(f"[bold cyan]Alocação Otimizada — {data['system']}[/bold cyan]")

    feasible_tag = "[green]✓ Atingível[/green]" if data["feasible"] else "[red]✗ Inviável com R_max=1.0[/red]"
    console.print(f"  t          = {data['t']} h")
    console.print(f"  R_atual    = {data['R_current']:.6f}  ({data['R_current']*100:.4f}%)")
    console.print(f"  R_meta     = {data['R_target']:.6f}  ({data['R_target']*100:.4f}%)")
    console.print(f"  R_atingido = {data['R_achieved']:.6f}  ({data['R_achieved']*100:.4f}%)")
    console.print(f"  Custo total= {data['total_cost']:.4f}")
    console.print(f"  Viável     = {feasible_tag}")
    console.print()

    t_alloc = Table(
        "Rank", "Bloco", "R_atual", "R_meta", "ΔR (ganho)", "Feasibility", "Custo", "IB",
        show_lines=True,
    )
    for rank, b in enumerate(data["blocks"], 1):
        delta = b["delta_R"]
        c_delta = "red" if delta > 0.05 else "yellow" if delta > 0.01 else "green"
        t_alloc.add_row(
            f"#{rank}",
            b["name"],
            f"{b['R_current']:.6f}",
            f"[{c_delta}]{b['R_target']:.6f}[/{c_delta}]",
            f"[{c_delta}]{delta:+.6f}[/{c_delta}]",
            f"{b['feasibility']:.2f}",
            f"{b['cost']:.4f}",
            f"{b['ib']:.4f}",
        )
    console.print(t_alloc)

    if not data["feasible"]:
        console.print()
        console.print("[red]⚠  Meta não atingível. Considere reduzir R_meta ou revisar o projeto do sistema.[/red]")


@app.command("importance-curve")
def importance_curve_cmd(
    system:   str = typer.Argument(...,            help="Nome do sistema"),
    n_points: int = typer.Option(50, "--n-points", help="Número de pontos na curva"),
):
    """Curva de importância IB(t) e CI(t) ao longo do tempo."""
    data = _req("GET", f"/systems/{system}/importance-curve", params={"n_points": n_points})

    console.rule(f"[bold cyan]Curva de Importância — {data['system']}[/bold cyan]")
    console.print(f"  Pontos: {data['n_points']}  |  Blocos: {len(data['blocks'])}")
    console.print()

    # Exibe tabela resumo: IB e CI no primeiro, meio e último ponto
    for b in data["blocks"]:
        pts = b["points"]
        idx_mid = len(pts) // 2
        console.print(f"  [bold]{b['name']}[/bold]  ({b['dist']})")
        t_imp = Table("t (h)", "IB(t)", "CI(t)", show_header=True, padding=(0, 1))
        for idx in [0, idx_mid, len(pts) - 1]:
            p = pts[idx]
            c_ib = "red" if p["ib"] > 0.7 else "yellow" if p["ib"] > 0.3 else "white"
            t_imp.add_row(
                f"{p['t']:.1f}",
                f"[{c_ib}]{p['ib']:.6f}[/{c_ib}]",
                f"{p['ci']:.6f}",
            )
        console.print(t_imp)
        console.print()

    console.print("[dim]Dica: use --n-points 100 para maior resolução na curva.[/dim]")
    console.print("[dim]Os dados completos estão disponíveis via GET /systems/{system}/importance-curve[/dim]")
