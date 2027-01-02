"""
cli.py — CLI Typer: client HTTP da FastAPI
"""
from __future__ import annotations

import os
import stat
import sys
import json
import uuid
from pathlib import Path
from typing import Optional

import httpx
import typer
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

load_dotenv()

API_URL = os.getenv("API_URL", "http://localhost:8000")
DEFAULT_TIMEOUT = float(os.getenv("RBD_HTTP_TIMEOUT", "30"))
SIM_TIMEOUT = float(os.getenv("RBD_SIM_TIMEOUT", "120"))
AUTH_TOKEN = os.getenv("RBD_AUTH_TOKEN", "")
console = Console()
app = typer.Typer(help="RBD Graph Calculator", no_args_is_help=True)

system_app = typer.Typer(help="Gerenciar sistemas RBD", no_args_is_help=True)
block_app  = typer.Typer(help="Gerenciar blocos", no_args_is_help=True)
gate_app   = typer.Typer(help="Gerenciar gates", no_args_is_help=True)
analyze_app = typer.Typer(help="Cálculos e diagnósticos", no_args_is_help=True)
allocate_app = typer.Typer(help="Alocação de metas e confiabilidade", no_args_is_help=True)
ram_app = typer.Typer(help="Simulação RAM e artefatos", no_args_is_help=True)

app.add_typer(system_app, name="system")
app.add_typer(block_app,  name="block")
app.add_typer(gate_app,   name="gate")
app.add_typer(analyze_app, name="analyze")
app.add_typer(allocate_app, name="allocate")
app.add_typer(ram_app, name="ram")


# ─────────────────────────────────────────────────────────────────────────────
# HTTP HELPER
# ─────────────────────────────────────────────────────────────────────────────

def _token_file() -> Path:
    return Path(os.getenv("RBD_TOKEN_FILE", "~/.config/rbd/token")).expanduser()


def _refresh_file() -> Path:
    return Path(os.getenv("RBD_REFRESH_TOKEN_FILE", str(_token_file()) + ".refresh")).expanduser()


def _read_secure_file(path: Path) -> str:
    try:
        mode = path.stat().st_mode
        if mode & (stat.S_IRWXG | stat.S_IRWXO):
            console.print(f"[red][ERROR] Permissões inseguras em {path}; use chmod 600.[/red]")
            return ""
        return path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return ""
    except OSError as exc:
        console.print(f"[yellow][WARN] Não foi possível ler {path}: {exc}[/yellow]")
        return ""


def _write_secure_file(path: Path, value: str) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")
    path.chmod(0o600)


def _auth_token() -> str:
    # A variável de ambiente tem precedência e mantém compatibilidade com CI/scripts.
    return os.getenv("RBD_AUTH_TOKEN", "") or AUTH_TOKEN or _read_secure_file(_token_file())


def _refresh_access_token() -> str:
    refresh_token = _read_secure_file(_refresh_file())
    if not refresh_token:
        return ""
    try:
        response = httpx.post(
            f"{API_URL}/auth/refresh",
            headers={"Cookie": f"rbd_refresh_token={refresh_token}"},
            timeout=DEFAULT_TIMEOUT,
        )
    except (httpx.ConnectError, httpx.ReadTimeout):
        return ""
    if not response.is_success:
        return ""
    try:
        access_token = str(response.json()["access_token"])
    except (ValueError, KeyError, TypeError):
        return ""
    rotated_refresh = response.cookies.get("rbd_refresh_token")
    _write_secure_file(_token_file(), access_token)
    if rotated_refresh:
        _write_secure_file(_refresh_file(), rotated_refresh)
    return access_token


def _exclusive_aliases(first: str | None, second: str | None, first_name: str, second_name: str) -> None:
    if first and second:
        console.print(f"[red][ERROR] Use {first_name} ou {second_name}, não ambos.[/red]")
        raise typer.Exit(1)


def _request(method: str, path: str, *, timeout: float, headers: dict | None = None, **kwargs) -> httpx.Response:
    request_headers = dict(headers or {})
    if method.upper() in {"POST", "PUT", "PATCH", "DELETE"} and path.startswith("/systems"):
        request_headers.setdefault("Idempotency-Key", os.getenv("RBD_IDEMPOTENCY_KEY") or uuid.uuid4().hex)
    token = _auth_token()
    if token:
        request_headers.setdefault("Authorization", f"Bearer {token}")
    response = httpx.request(
        method, f"{API_URL}{path}", timeout=timeout, headers=request_headers or None, **kwargs,
    )
    if response.status_code == 401 and not path.startswith("/auth/"):
        token = _refresh_access_token()
        if token:
            request_headers["Authorization"] = f"Bearer {token}"
            response = httpx.request(
                method, f"{API_URL}{path}", timeout=timeout, headers=request_headers, **kwargs,
            )
    return response


def _get(path: str, *, timeout: float, params: dict | None = None) -> httpx.Response:
    """GET binário com a mesma renovação automática de _request."""
    return _request("GET", path, timeout=timeout, params=params)

def _req(method: str, path: str, **kwargs) -> dict | None:
    url = f"{API_URL}{path}"
    timeout = kwargs.pop("timeout", DEFAULT_TIMEOUT)
    headers = dict(kwargs.pop("headers", {}) or {})
    auth_token = _auth_token()
    if auth_token:
        headers.setdefault("Authorization", f"Bearer {auth_token}")
    try:
        r = _request(method, path, timeout=timeout, headers=headers or None, **kwargs)
    except httpx.ConnectError:
        console.print(f"[red][ERROR] Não foi possível conectar à API em {API_URL}[/red]")
        sys.exit(1)
    except httpx.ReadTimeout:
        console.print(
            f"[red][ERROR] A API não respondeu em {timeout:.0f}s para {path}. "
            "Reduza --n-sim, use --timeout no comando ou aumente RBD_SIM_TIMEOUT.[/red]"
        )
        sys.exit(1)

    if r.status_code == 204:
        return None

    if not r.is_success:
        try:
            detail = r.json().get("detail", r.text)
        except ValueError:
            detail = r.text.strip() or f"HTTP {r.status_code}"
        console.print(f"[red][ERROR] {detail}[/red]")
        if r.status_code == 401:
            console.print("[yellow]Execute 'rbd login' para autenticar o CLI.[/yellow]")
        sys.exit(1)

    try:
        return r.json()
    except ValueError:
        console.print(f"[red][ERROR] Resposta inválida da API em {url}: não é JSON.[/red]")
        sys.exit(1)


def _parse_float_csv(raw: str | None, label: str) -> list[float]:
    if not raw:
        return []
    try:
        return [float(x.strip()) for x in raw.split(",") if x.strip()]
    except ValueError:
        console.print(f"[red][ERROR] {label} devem ser números separados por vírgula.[/red]")
        raise typer.Exit(1)


def _find_block(system: str, block: str) -> dict:
    blocks = _req("GET", f"/systems/{system}/blocks")
    match = next((item for item in blocks or [] if item["name"] == block), None)
    if not match:
        console.print(f"[red][ERROR] Bloco '{block}' não existe no sistema '{system}'.[/red]")
        raise typer.Exit(1)
    return match


@app.command()
def login(
    username: str = typer.Option(..., "--username", "-u", prompt="Usuário"),
    password: str = typer.Option(..., "--password", "-p", prompt="Senha", hide_input=True),
):
    """Autentica o CLI e salva uma sessão local com permissões 0600."""
    try:
        response = httpx.post(
            f"{API_URL}/auth/login",
            json={"username": username, "password": password},
            timeout=DEFAULT_TIMEOUT,
        )
    except httpx.ConnectError:
        console.print(f"[red][ERROR] Não foi possível conectar à API em {API_URL}[/red]")
        raise typer.Exit(1)
    if not response.is_success:
        try:
            detail = response.json().get("detail", response.text)
        except ValueError:
            detail = response.text or f"HTTP {response.status_code}"
        console.print(f"[red][ERROR] {detail}[/red]")
        raise typer.Exit(1)
    refresh_token = response.cookies.get("rbd_refresh_token")
    if not refresh_token:
        console.print("[red][ERROR] A API não retornou o refresh token.[/red]")
        raise typer.Exit(1)
    _write_secure_file(_token_file(), str(response.json()["access_token"]))
    _write_secure_file(_refresh_file(), refresh_token)
    console.print(f"[green]✓ CLI autenticado como '{response.json()['username']}'.[/green]")


@app.command()
def logout():
    """Revoga a sessão do CLI e remove os tokens locais."""
    refresh_token = _read_secure_file(_refresh_file())
    headers = {"Cookie": f"rbd_refresh_token={refresh_token}"} if refresh_token else None
    try:
        _request("POST", "/auth/logout", timeout=DEFAULT_TIMEOUT, headers=headers)
    except (httpx.ConnectError, httpx.ReadTimeout):
        pass
    for path in (_token_file(), _refresh_file()):
        try:
            path.unlink()
        except FileNotFoundError:
            pass
    console.print("[green]✓ Sessão local encerrada.[/green]")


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
    """Arquiva sistema e seus dados, liberando o nome para novo estudo."""
    typer.confirm(f"Arquivar sistema '{name}' e preservar seus dados históricos?", abort=True)
    _req("DELETE", f"/systems/{name}")
    console.print(f"[green]✓ Sistema '{name}' arquivado.[/green]")


@system_app.command("rename")
def system_rename(
    name: str = typer.Argument(..., help="Nome atual do sistema"),
    new_name: str = typer.Option(..., "--to", help="Novo nome do sistema"),
):
    """Renomeia um sistema."""
    data = _req("PATCH", f"/systems/{name}", json={"name": new_name})
    console.print(f"[green]✓ Sistema renomeado: '{name}' → '{data['name']}'.[/green]")


@system_app.command("topology")
def system_topology(
    system: str = typer.Argument(..., help="Nome do sistema", metavar="SYSTEM", envvar="RBD_SYSTEM"),
    raw: bool = typer.Option(False, "--raw", help="Imprime o JSON bruto expandido"),
):
    """Mostra a topologia expandida que será enviada ao motor RBD/RAM."""
    data = _req("GET", f"/systems/{system}/topology")
    if raw:
        console.print_json(json.dumps(data, ensure_ascii=False))
        return

    root_name = data["root_gate"]["name"]
    gates = data["gates"]
    console.rule(f"[bold cyan]Topologia — {system}[/bold cyan]")
    console.print(f"  Raiz: [bold]{root_name}[/bold]")

    def render_gate(name: str, indent: int = 0, seen: set[str] | None = None):
        seen = seen or set()
        pad = "  " * indent
        gate = gates.get(name)
        if not gate:
            console.print(f"{pad}[red]Gate ausente: {name}[/red]")
            return
        label = f"{gate['type']}" if gate["type"] != "koon" else f"{gate['k']}-out-of-n"
        console.print(f"{pad}[bold cyan]◆ {name}[/bold cyan] [{label}]")
        if name in seen:
            console.print(f"{pad}  [yellow]↳ já visitado[/yellow]")
            return
        seen.add(name)
        for child in gate.get("children", []):
            if child.get("kind") == "gate":
                render_gate(child["name"], indent + 1, seen)
            elif child.get("kind") == "block":
                console.print(f"{pad}  ■ {child['name']} [{child.get('model_type', '—')}]")
            elif child.get("kind") == "system":
                console.print(f"{pad}  ◇ {child['name']} [system]")

    render_gate(root_name)


@system_app.command("connect")
def system_connect(
    child:  str = typer.Argument(..., help="Sistema filho/subsistema"),
    system: str = typer.Option(..., "--system", "-s", help="Sistema maior/pai", envvar="RBD_SYSTEM"),
    gate:   str = typer.Option(..., "--gate",   "-g", help="Gate destino no sistema maior"),
):
    """Conecta um sistema salvo como entrada de um gate de outro sistema."""
    _req("POST", f"/systems/{system}/systems/{child}/connect", json={"gate": gate})
    console.print(f"[green]✓ Sistema '{child}' → Gate '{gate}' em '{system}'.[/green]")


# ─────────────────────────────────────────────────────────────────────────────
# BLOCK
# ─────────────────────────────────────────────────────────────────────────────

@block_app.command("add")
def block_add(
    name:         str            = typer.Argument(..., help="Nome do bloco"),
    system:       str            = typer.Option(...,   "--system",       "-s", envvar="RBD_SYSTEM"),
    model_type:   Optional[str]  = typer.Option(None,  "--model",              help="non_repairable | replaceable | failure_modes | repairable_crow | repairable_failure_modes"),
    failure_process: Optional[str] = typer.Option(None, "--failure-process", help="fitted_lifetime | competing_modes | crow_amsaa"),
    repair_process:  Optional[str] = typer.Option(None, "--repair-process",  help="none | replacement | fitted_ttr | fixed_mttr | fallback_1h"),
    ttf:          Optional[str]  = typer.Option(None,  "--ttf",          "-t", help="TTFs separados por vírgula (opcional se usar modos de falha)"),
    tbf:          Optional[str]  = typer.Option(None,  "--tbf",                help="Alias semântico de --ttf para TBFs sequenciais"),
    suspended:    Optional[str]  = typer.Option(None,  "--suspended",         help="Tempos de suspensão right-censored separados por vírgula"),
    repairable:   bool           = typer.Option(False, "--repairable/--non-repairable", help="Componente reparável"),
    repair_times: Optional[str]  = typer.Option(None,  "--repair-times",       help="Tempos de reparo separados por vírgula"),
    ttr:          Optional[str]  = typer.Option(None,  "--ttr",                help="Alias semântico de --repair-times"),
    repair_policy: str           = typer.Option("perfect_repair", "--repair-policy", help="perfect_repair | minimal_repair | imperfect_kijima_i | imperfect_kijima_ii"),
    repair_effectiveness_q: Optional[float] = typer.Option(None, "--repair-effectiveness-q", help="Efetividade q do reparo: 0=perfeito, 1=mínimo, 0<q<1=imperfeito"),
    feasibility:  float          = typer.Option(0.5,   "--feasibility",  "-f", help="Dificuldade de melhoria 0=fácil 0.99=quase impossível"),
    r_max:        float          = typer.Option(1.0,   "--r-max",              help="Confiabilidade máxima atingível (ex: 0.99)"),
    custo_pmm:    Optional[float]= typer.Option(None,  "--custo-pmm",          help="Custo do componente no PMM do SAP (R$)"),
    codigo_bom:   Optional[str]  = typer.Option(None,  "--codigo-bom",         help="Código no BOM do equipamento"),
):
    """Adiciona um bloco ao sistema."""
    _exclusive_aliases(ttf, tbf, "--ttf", "--tbf")
    _exclusive_aliases(repair_times, ttr, "--repair-times", "--ttr")

    ttf = ttf or tbf
    repair_times = repair_times or ttr

    ttf_list = _parse_float_csv(ttf, "TTFs")
    suspended_list = _parse_float_csv(suspended, "Suspensões")
    rt_list = _parse_float_csv(repair_times, "repair-times")

    if model_type == "repairable_crow":
        repairable = True

    if rt_list and model_type is None and not repairable:
        console.print(
            "[yellow]⚠  --repair-times sem --model será interpretado como --model replaceable.[/yellow]"
        )

    if rt_list and model_type == "non_repairable":
        console.print("[red][ERROR] --model non_repairable não aceita --repair-times/--ttr.[/red]")
        console.print("[red]Use --model replaceable para itens substituíveis com TTR.[/red]")
        raise typer.Exit(1)

    has_repair_semantics = (
        repairable
        or model_type in {"replaceable", "repairable_crow", "repairable_failure_modes"}
        or bool(rt_list)
        or (repair_process not in {None, "none"})
    )
    if repair_policy != "perfect_repair" and not has_repair_semantics:
        console.print("[red][ERROR] Política de reparo não perfeita exige bloco com processo de reparo.[/red]")
        raise typer.Exit(1)
    if repair_process == "none" and repair_policy != "perfect_repair":
        console.print("[red][ERROR] repair_process=none exige --repair-policy perfect_repair.[/red]")
        raise typer.Exit(1)

    # ── Camada 1: aviso semântico --repairable ──────────────────────────────
    if repairable and ttf_list:
        console.print()
        console.print("[yellow bold]⚠  ATENÇÃO — Semântica dos TTFs para blocos reparáveis:[/yellow bold]")
        console.print("[yellow]   Os TTFs informados são interpretados como Tempos Entre Falhas (TBFs)[/yellow]")
        console.print("[yellow]   SEQUENCIAIS do mesmo item, em ordem cronológica.[/yellow]")
        console.print("[yellow]   NÃO são amostras independentes de diferentes peças.[/yellow]")
        console.print("[yellow]   Verifique se os dados estão na ordem correta antes de prosseguir.[/yellow]")
        console.print()
        console.print("   Situações de uso correto de --repairable:")
        console.print("   • Motor rebobinado (mesmo motor, múltiplas intervenções)")
        console.print("   • Bomba recondicionada sem substituição do conjunto")
        console.print("   • Qualquer item reparado sem restauração ao estado novo")
        console.print()
        console.print("   Para componentes SUBSTITUÍDOS na falha (rolamento, selo, válvula),")
        console.print("   use --non-repairable ou omita --repairable.")
        console.print()
        if not typer.confirm("   Os TTFs estão na semântica correta (TBFs sequenciais)?", default=True):
            console.print("[red]Operação cancelada. Revise os dados antes de prosseguir.[/red]")
            raise typer.Exit(1)
        console.print()

    if repairable and suspended_list:
        console.print("[red bold]✗  ERRO: --suspended não é aplicável a blocos reparáveis.[/red bold]")
        console.print("[red]   Censura (right-censored) não tem significado em processos NHPP.[/red]")
        console.print("[red]   Remova --suspended ou use --repairable False.[/red]")
        raise typer.Exit(1)

    _req("POST", f"/systems/{system}/blocks", json={
        "name": name, "model_type": model_type, "ttf": ttf_list, "suspended": suspended_list,
        "failure_process": failure_process, "repair_process": repair_process,
        "repairable": repairable, "repair_times": rt_list,
        "repair_policy": repair_policy, "repair_effectiveness_q": repair_effectiveness_q,
        "feasibility": feasibility, "r_max": r_max,
        "custo_pmm": custo_pmm, "codigo_bom": codigo_bom,
    })
    tag = "[yellow]reparável[/yellow]" if repairable or model_type == "repairable_crow" else "não reparável"
    model_label = f", model={model_type}" if model_type else ""
    custo_str = f"  R$ {custo_pmm:,.2f}" if custo_pmm else ""
    console.print(f"[green]✓ Bloco '{name}' ({tag}{model_label}, feasibility={feasibility}){custo_str} adicionado.[/green]")


@block_app.command("list")
def block_list(system: str = typer.Option(..., "--system", "-s", envvar="RBD_SYSTEM")):
    """Lista blocos de um sistema."""
    data = _req("GET", f"/systems/{system}/blocks")
    if not data:
        console.print("[yellow]Nenhum bloco encontrado.[/yellow]")
        return
    table = Table("Bloco", "Modelo", "Falha", "Reparo", "TTF/TBF", "TTR", "Feas", "Custo", show_lines=True)
    for block in data:
        table.add_row(
            block["name"],
            block.get("model_type", "—"),
            str(block.get("failure_process") or "—").replace("_", " "),
            str(block.get("repair_process") or "—").replace("_", " "),
            str(len(block.get("ttf") or [])),
            str(len(block.get("repair_times") or [])),
            f"{float(block.get('feasibility') or 0.0):.2f}",
            f"R$ {block['custo_pmm']:,.2f}" if block.get("custo_pmm") is not None else "—",
        )
    console.print(table)


@block_app.command("update")
def block_update(
    block: str = typer.Argument(..., help="Nome atual do bloco"),
    system: str = typer.Option(..., "--system", "-s", envvar="RBD_SYSTEM"),
    name: Optional[str] = typer.Option(None, "--name", "-n", help="Novo nome"),
    model_type: Optional[str] = typer.Option(None, "--model", help="Novo tipo de modelo"),
    ttf: Optional[str] = typer.Option(None, "--ttf", "-t", help="Substitui TTFs por esta lista"),
    tbf: Optional[str] = typer.Option(None, "--tbf", help="Alias de --ttf"),
    suspended: Optional[str] = typer.Option(None, "--suspended", help="Substitui suspensões por esta lista"),
    repairable: Optional[bool] = typer.Option(None, "--repairable/--non-repairable", help="Atualiza semântica reparável"),
    repair_times: Optional[str] = typer.Option(None, "--repair-times", help="Substitui tempos de reparo por esta lista"),
    ttr: Optional[str] = typer.Option(None, "--ttr", help="Alias de --repair-times"),
    repair_policy: Optional[str] = typer.Option(None, "--repair-policy", help="Política de reparo"),
    repair_effectiveness_q: Optional[float] = typer.Option(None, "--repair-effectiveness-q", help="Efetividade q"),
    feasibility: Optional[float] = typer.Option(None, "--feasibility", "-f", help="Feasibility [0, 1)"),
    r_max: Optional[float] = typer.Option(None, "--r-max", help="R máximo atingível"),
    custo_pmm: Optional[float] = typer.Option(None, "--custo-pmm", help="Custo PMM"),
    codigo_bom: Optional[str] = typer.Option(None, "--codigo-bom", help="Código BOM"),
):
    """Atualiza um bloco preservando campos omitidos."""
    _exclusive_aliases(ttf, tbf, "--ttf", "--tbf")
    _exclusive_aliases(repair_times, ttr, "--repair-times", "--ttr")

    current = _find_block(system, block)
    payload = {
        "name": current["name"],
        "model_type": current.get("model_type"),
        "failure_process": current.get("failure_process"),
        "repair_process": current.get("repair_process"),
        "ttf": current.get("ttf") or [],
        "suspended": current.get("suspended") or [],
        "repairable": bool(current.get("repairable")),
        "repair_times": current.get("repair_times") or [],
        "repair_policy": current.get("repair_policy") or "perfect_repair",
        "repair_effectiveness_q": current.get("repair_effectiveness_q"),
        "feasibility": current.get("feasibility", 0.5),
        "r_max": current.get("r_max", 1.0),
        "custo_pmm": current.get("custo_pmm"),
        "corrective_cost": current.get("corrective_cost"),
        "codigo_bom": current.get("codigo_bom"),
    }
    updates = {
        "name": name,
        "model_type": model_type,
        "repairable": repairable,
        "repair_policy": repair_policy,
        "repair_effectiveness_q": repair_effectiveness_q,
        "feasibility": feasibility,
        "r_max": r_max,
        "custo_pmm": custo_pmm,
        "codigo_bom": codigo_bom,
    }
    payload.update({key: value for key, value in updates.items() if value is not None})
    if ttf or tbf:
        payload["ttf"] = _parse_float_csv(ttf or tbf, "TTFs")
    if suspended is not None:
        payload["suspended"] = _parse_float_csv(suspended, "Suspensões")
    if repair_times or ttr:
        payload["repair_times"] = _parse_float_csv(repair_times or ttr, "repair-times")

    updated = _req("PATCH", f"/systems/{system}/blocks/{block}", json=payload)
    console.print(f"[green]✓ Bloco '{block}' atualizado como '{updated['name']}'.[/green]")


@block_app.command("delete")
def block_delete(
    block: str = typer.Argument(..., help="Nome do bloco"),
    system: str = typer.Option(..., "--system", "-s", envvar="RBD_SYSTEM"),
):
    """Remove um bloco, seus modos e snapshots."""
    typer.confirm(f"Remover bloco '{block}' do sistema '{system}'?", abort=True)
    _req("DELETE", f"/systems/{system}/blocks/{block}")
    console.print(f"[green]✓ Bloco '{block}' removido.[/green]")


@block_app.command("append-ttf")
def block_append_ttf(
    block:  str = typer.Argument(..., help="Nome do bloco"),
    system: str = typer.Option(..., "--system", "-s", envvar="RBD_SYSTEM"),
    ttf:    str = typer.Option(..., "--ttf", "-t", help="Novos TTFs separados por vírgula"),
):
    """Acrescenta novos TTFs ao histórico direto de um bloco."""
    ttf_list = _parse_float_csv(ttf, "TTFs")

    data = _req("PATCH", f"/systems/{system}/blocks/{block}/ttf", json={"ttf": ttf_list})
    total = len(data["ttf"])
    kind = "reparável" if data.get("repairable") else "não reparável"
    console.print(
        f"[green]✓ {len(ttf_list)} TTF(s) adicionado(s) ao bloco '{block}' "
        f"({kind}). Total: {total} registros.[/green]"
    )
    if data.get("repairable"):
        console.print("[dim]No próximo rbd calc, o Crow-AMSAA será reajustado com a série atualizada.[/dim]")


@block_app.command("update-cost")
def block_update_cost(
    block:      str            = typer.Argument(..., help="Nome do bloco"),
    system:     str            = typer.Option(...,   "--system",     "-s", envvar="RBD_SYSTEM"),
    custo_pmm:  float          = typer.Option(...,   "--custo-pmm",  help="Novo custo PMM (R$)"),
    codigo_bom: Optional[str]  = typer.Option(None,  "--codigo-bom", help="Código no BOM"),
):
    """Atualiza o custo PMM de um bloco existente."""
    _req("PATCH", f"/systems/{system}/blocks/{block}/cost",
         json={"custo_pmm": custo_pmm, "codigo_bom": codigo_bom})
    console.print(f"[green]✓ Custo de '{block}' atualizado: R$ {custo_pmm:,.2f}[/green]")



# Critérios objetivos para derivar feasibility
# Cada critério contribui com um peso — soma resulta em feasibility [0, 1)
_FEASIBILITY_CRITERIA = [
    {
        "key":      "spare_parts",
        "question": "Disponibilidade de sobressalente",
        "options":  ["Em estoque (pronto)", "Prazo curto (<1 semana)", "Prazo longo (>1 semana)", "Sob encomenda / único fornecedor"],
        "weights":  [0.00, 0.05, 0.15, 0.30],
    },
    {
        "key":      "plant_shutdown",
        "question": "Requer parada de planta ou equipamento crítico",
        "options":  ["Não — intervenção em operação", "Parada programada de curta duração", "Parada longa ou não planejável"],
        "weights":  [0.00, 0.10, 0.25],
    },
    {
        "key":      "specialization",
        "question": "Especialização necessária para o serviço",
        "options":  ["Equipe própria treinada", "Terceiro com contrato ativo", "Terceiro especializado / mobilização longa"],
        "weights":  [0.00, 0.10, 0.20],
    },
    {
        "key":      "relative_cost",
        "question": "Custo estimado da intervenção em relação ao custo do componente",
        "options":  ["< 10% do custo", "10% a 50% do custo", "> 50% do custo"],
        "weights":  [0.00, 0.08, 0.15],
    },
    {
        "key":      "history",
        "question": "Histórico de melhoria bem-sucedida neste componente",
        "options":  ["Sim — melhoria comprovada em intervenções anteriores", "Sem histórico relevante", "Tentativas anteriores sem sucesso"],
        "weights":  [-0.05, 0.00, 0.10],
    },
]


def _run_feasibility_questionnaire(block_name: str) -> tuple[float, dict]:
    """
    Guia o usuário pelo questionário de ancoragem e retorna
    (feasibility_calculado, criteria_breakdown).
    """
    console.print()
    console.rule(f"[bold cyan]Questionário de Feasibility — {block_name}[/bold cyan]")
    console.print("  Responda cada critério para derivar o feasibility de forma objetiva.")
    console.print("  O valor final será calculado automaticamente.")
    console.print()

    total    = 0.0
    breakdown = {}

    for crit in _FEASIBILITY_CRITERIA:
        console.print(f"  [bold]{crit['question']}[/bold]")
        for i, opt in enumerate(crit["options"]):
            w = crit["weights"][i]
            sign = f"+{w:.2f}" if w >= 0 else f"{w:.2f}"
            console.print(f"    [{i+1}] {opt}  [dim]({sign})[/dim]")

        while True:
            raw = typer.prompt(f"  Escolha (1-{len(crit['options'])})")
            try:
                idx = int(raw) - 1
                if 0 <= idx < len(crit["options"]):
                    break
            except ValueError:
                pass
            console.print(f"  [red]Digite um número entre 1 e {len(crit['options'])}.[/red]")

        weight = crit["weights"][idx]
        total += weight
        breakdown[crit["key"]] = {
            "option":  crit["options"][idx],
            "weight":  weight,
        }
        console.print()

    # Clamp em [0.0, 0.95]
    feasibility = max(0.0, min(0.95, total))
    return feasibility, breakdown


@block_app.command("update-feasibility")
def block_update_feasibility(
    block:       str            = typer.Argument(..., help="Nome do bloco"),
    system:      str            = typer.Option(...,   "--system", "-s", envvar="RBD_SYSTEM"),
    value:       Optional[float]= typer.Option(None,  "--value",  "-v",
                                  help="Valor direto de feasibility [0, 1). "
                                       "Se omitido, inicia o questionário de ancoragem."),
):
    """
    Atualiza o feasibility de um bloco.

    Sem --value: inicia questionário interativo com critérios objetivos
    (disponibilidade de sobressalente, parada necessária, especialização,
    custo relativo, histórico de melhoria).

    Com --value: aceita o número diretamente — use quando já tem o valor
    derivado externamente ou quer forçar um valor específico.

    O feasibility afeta diretamente rbd optimize e rbd arinc-ic.
    Atualize sempre que houver mudança operacional relevante:
    novo fornecedor, novo contrato de manutenção, treinamento da equipe, etc.
    """
    criteria_breakdown = None

    if value is None:
        # Modo interativo — questionário de ancoragem
        feasibility, criteria_breakdown = _run_feasibility_questionnaire(block)
        console.print(f"  [bold]Feasibility calculado: {feasibility:.2f}[/bold]")
        console.print()
        console.print("  Decomposição por critério:")
        for k, v in criteria_breakdown.items():
            sign = f"+{v['weight']:.2f}" if v["weight"] >= 0 else f"{v['weight']:.2f}"
            console.print(f"    {k:<20} {v['option']:<45} [{sign}]")
        console.print()

        if not typer.confirm(f"  Confirmar feasibility={feasibility:.2f} para '{block}'?", default=True):
            console.print("[yellow]Operação cancelada.[/yellow]")
            raise typer.Exit(0)
    else:
        if not (0.0 <= value < 1.0):
            console.print("[red][ERROR] feasibility deve estar em [0, 1).[/red]")
            raise typer.Exit(1)
        feasibility = value

    _req("PATCH", f"/systems/{system}/blocks/{block}/feasibility",
         json={"feasibility": feasibility, "criteria_breakdown": criteria_breakdown})
    console.print(f"[green]✓ Feasibility de '{block}' atualizado para {feasibility:.2f}.[/green]")
    if feasibility > 0.75:
        console.print(f"[yellow]  ⚠  feasibility={feasibility:.2f} > 0.75 — este bloco será excluído "
                      f"do arinc-ic com f_max padrão (0.75).[/yellow]")


@block_app.command("history")
def block_history(
    block:  str = typer.Argument(..., help="Nome do bloco"),
    system: str = typer.Option(..., "--system", "-s", envvar="RBD_SYSTEM"),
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
        r_componente = sn.get("R_componente")
        r_equipamento = sn.get("R_equipamento")
        r_sistema = sn.get("R_sistema")
        timestamp = sn.get("time", "")
        t_analise = sn.get("t_analise", "")

        c_c = _color(r_componente or 0.0)
        c_e = _color(r_equipamento or 0.0)
        c_s = _color(r_sistema or 0.0)
        t_hist.add_row(
            str(timestamp)[:19].replace("T", " "),
            str(t_analise),
            f"[{c_c}]{r_componente:.4f}[/{c_c}]" if r_componente is not None else "—",
            f"[{c_e}]{r_equipamento:.4f}[/{c_e}]" if r_equipamento is not None else "—",
            f"[{c_s}]{r_sistema:.4f}[/{c_s}]" if r_sistema is not None else "—",
            f"{sn['mttf']:.1f}" if sn.get("mttf") is not None else "—",
            f"{sn['birnbaum_importance']:.4f}" if sn.get("birnbaum_importance") is not None else "—",
            f"{sn['criticality_importance']:.4f}" if sn.get("criticality_importance") is not None else "—",
            sn.get("dist", "—"),
        )
    console.print(t_hist)


@block_app.command("connect")
def block_connect(
    block:  str = typer.Argument(..., help="Nome do bloco"),
    system: str = typer.Option(..., "--system", "-s", envvar="RBD_SYSTEM"),
    gate:   str = typer.Option(..., "--gate",   "-g", help="Gate destino"),
):
    """Conecta bloco a um gate."""
    _req("POST", f"/systems/{system}/blocks/{block}/connect", json={"gate": gate})
    console.print(f"[green]✓ Bloco '{block}' → Gate '{gate}'.[/green]")


@block_app.command("append-suspended")
def block_append_suspended(
    block: str = typer.Argument(..., help="Nome do bloco"),
    system: str = typer.Option(..., "--system", "-s", envvar="RBD_SYSTEM"),
    suspended: str = typer.Option(..., "--suspended", help="Novas suspensões separadas por vírgula"),
):
    """Acrescenta tempos censurados ao histórico direto de um bloco."""
    values = _parse_float_csv(suspended, "Suspensões")
    data = _req("PATCH", f"/systems/{system}/blocks/{block}/suspended", json={"suspended": values})
    console.print(
        f"[green]✓ {len(values)} suspensão(ões) adicionada(s) ao bloco '{block}'. "
        f"Total: {len(data['suspended'])} registros.[/green]"
    )


@block_app.command("mode-add")
def mode_add(
    block:     str           = typer.Argument(..., help="Nome do bloco"),
    system:    str           = typer.Option(...,  "--system",    "-s", envvar="RBD_SYSTEM"),
    name:      str           = typer.Option(...,  "--name",      "-n", help="Nome do modo de falha"),
    ttf:       str           = typer.Option(...,  "--ttf",       "-t", help="TTFs separados por vírgula"),
    suspended: Optional[str] = typer.Option(None, "--suspended",       help="Tempos right-censored separados por vírgula"),
):
    """Adiciona um modo de falha a um bloco."""
    ttf_list = _parse_float_csv(ttf, "TTFs")
    suspended_list = _parse_float_csv(suspended, "Suspensões")

    _req("POST", f"/systems/{system}/blocks/{block}/modes",
         json={"name": name, "ttf": ttf_list, "suspended": suspended_list})
    n_sus = f" + {len(suspended_list)} suspensões" if suspended_list else ""
    console.print(f"[green]✓ Modo '{name}' adicionado ao bloco '{block}' ({len(ttf_list)} TTFs{n_sus}).[/green]")


@block_app.command("mode-list")
def mode_list(
    block:  str = typer.Argument(..., help="Nome do bloco"),
    system: str = typer.Option(..., "--system", "-s", envvar="RBD_SYSTEM"),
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
    system: str = typer.Option(..., "--system", "-s", envvar="RBD_SYSTEM"),
    name:   str = typer.Option(..., "--name", "-n", help="Nome do modo de falha"),
):
    """Remove um modo de falha de um bloco."""
    typer.confirm(f"Remover modo '{name}' do bloco '{block}'?", abort=True)
    _req("DELETE", f"/systems/{system}/blocks/{block}/modes/{name}")
    console.print(f"[green]✓ Modo '{name}' removido.[/green]")


@block_app.command("mode-append")
def mode_append(
    block:  str = typer.Argument(..., help="Nome do bloco"),
    system: str = typer.Option(..., "--system", "-s", envvar="RBD_SYSTEM"),
    name:   str = typer.Option(..., "--name",   "-n", help="Nome do modo de falha"),
    ttf:    str = typer.Option(..., "--ttf",    "-t", help="Novos TTFs separados por vírgula"),
):
    """Acrescenta novos TTFs ao histórico de um modo de falha existente."""
    ttf_list = _parse_float_csv(ttf, "TTFs")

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
    system: str = typer.Option(..., "--system", "-s", envvar="RBD_SYSTEM"),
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
def gate_list(system: str = typer.Option(..., "--system", "-s", envvar="RBD_SYSTEM")):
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


@gate_app.command("update")
def gate_update(
    gate: str = typer.Argument(..., help="Nome atual do gate"),
    system: str = typer.Option(..., "--system", "-s", envvar="RBD_SYSTEM"),
    name: Optional[str] = typer.Option(None, "--name", "-n", help="Novo nome"),
    type_: Optional[str] = typer.Option(None, "--type", "-t", help="series | parallel | koon"),
    k: Optional[int] = typer.Option(None, "--k", help="k para koon"),
):
    """Atualiza nome/tipo/k de um gate."""
    gates = _req("GET", f"/systems/{system}/gates")
    current = next((item for item in gates or [] if item["name"] == gate), None)
    if not current:
        console.print(f"[red][ERROR] Gate '{gate}' não existe no sistema '{system}'.[/red]")
        raise typer.Exit(1)
    next_type = type_ or current["type"]
    if next_type not in ("series", "parallel", "koon"):
        console.print("[red][ERROR] --type deve ser: series, parallel ou koon[/red]")
        raise typer.Exit(1)
    payload = {
        "name": name or current["name"],
        "type": next_type,
        "k": k if k is not None else current.get("k", 1),
    }
    updated = _req("PATCH", f"/systems/{system}/gates/{gate}", json=payload)
    console.print(f"[green]✓ Gate '{gate}' atualizado como '{updated['name']}' ({updated['type']}).[/green]")


@gate_app.command("delete")
def gate_delete(
    gate: str = typer.Argument(..., help="Nome do gate"),
    system: str = typer.Option(..., "--system", "-s", envvar="RBD_SYSTEM"),
):
    """Remove um gate e seus descendentes internos."""
    typer.confirm(f"Remover gate '{gate}' e seus descendentes no sistema '{system}'?", abort=True)
    _req("DELETE", f"/systems/{system}/gates/{gate}")
    console.print(f"[green]✓ Gate '{gate}' removido.[/green]")


@gate_app.command("root")
def gate_root(
    gate: str = typer.Argument(..., help="Gate que representa a raiz do sistema"),
    system: str = typer.Option(..., "--system", "-s", envvar="RBD_SYSTEM"),
):
    """Define um gate como raiz do próprio sistema."""
    _req("POST", f"/systems/{system}/gates/{gate}/connect", json={"target": system, "target_type": "system"})
    console.print(f"[green]✓ Gate '{gate}' definido como raiz de '{system}'.[/green]")


@gate_app.command("connect")
def gate_connect(
    gate:        str = typer.Argument(..., help="Gate origem"),
    system:      str = typer.Option(...,    "--system",      "-s", envvar="RBD_SYSTEM"),
    to:          str = typer.Option(...,    "--to",                help="Nome do destino (gate ou sistema)"),
    target_type: str = typer.Option("gate", "--target-type", "-T", help="gate | system"),
):
    """Conecta gate a outro gate. Use 'gate root' para raiz e 'system connect' para subsistemas."""
    if target_type not in ("gate", "system"):
        console.print("[red][ERROR] --target-type deve ser: gate ou system[/red]")
        raise typer.Exit(1)
    if target_type == "system":
        if to == system:
            console.print("[yellow]Dica: prefira 'rbd gate root' para definir a raiz do sistema.[/yellow]")
        else:
            console.print("[yellow]Dica: prefira 'rbd system connect' para plugar subsistemas.[/yellow]")
    _req("POST", f"/systems/{system}/gates/{gate}/connect",
         json={"target": to, "target_type": target_type})
    arrow = f"Sistema '{to}'" if target_type == "system" else f"Gate '{to}'"
    console.print(f"[green]✓ Gate '{gate}' → {arrow}.[/green]")


# ─────────────────────────────────────────────────────────────────────────────
# CALC
# ─────────────────────────────────────────────────────────────────────────────

# ─────────────────────────────────────────────────────────────────────────────
# HELPERS DE FORMATAÇÃO
# ─────────────────────────────────────────────────────────────────────────────

def _color(r: float) -> str:
    return "green" if r >= 0.9 else "yellow" if r >= 0.7 else "red"


def _bar(r: float, width: int = 25) -> str:
    filled = int(r * width)
    return "█" * filled + "░" * (width - filled)


@analyze_app.command("calc")
@app.command(hidden=True)
def calc(
    system: str           = typer.Argument(...,  help="Nome do sistema", metavar="SYSTEM", envvar="RBD_SYSTEM"),
    t:      float         = typer.Option(...,    "--t",     help="Instante t para R(t)"),
    bx:     float         = typer.Option(10.0,   "--bx",    help="Percentil Bx (ex: 10 para B10, 5 para B5)"),
    curve:  Optional[str] = typer.Option(None,   "--curve", help="Instantes adicionais ex: 500,1000,3000"),
):
    """Calcula R(t) e métricas do sistema."""
    params: dict = {"t": t, "bx": bx}
    if curve:
        params["curve"] = curve

    data = _req("GET", f"/systems/{system}/calc", params=params)

    console.rule(f"[bold cyan]RBD — {data['system']}[/bold cyan]")

    # ── Sistema não reparável ─────────────────────────────────────────────
    if data.get("blocks_nr"):
        t_block = Table(
            "Rank", "Bloco", "Modelo", "Falha", "Reparo", "Distribuição",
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
                b["name"],
                b.get("model_type", "—"),
                str(b.get("failure_process", "—")).replace("_", " "),
                str(b.get("repair_process", "—")).replace("_", " "),
                b["dist"],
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
        console.print("  [bold]Sistema (confiabilidade):[/bold]")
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
                console.print("  [dim]  Modos de falha (riscos competitivos):[/dim]")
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
            console.print("  [yellow]   Recomendado: coletar mais dados ou revisar a distribuição selecionada.[/yellow]")

    # ── Sistema reparável ─────────────────────────────────────────────────
    if data.get("blocks_r"):
        t_rga = Table(
            "Rank", "Bloco", "Tipo", "Falha", "Reparo", "Modelo",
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
                b["name"],
                b.get("model_type", "—"),
                str(b.get("failure_process", "—")).replace("_", " "),
                str(b.get("repair_process", "—")).replace("_", " "),
                b["model"],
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
        console.print("  [bold]Sistema (disponibilidade):[/bold]")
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


@analyze_app.command("summary")
@app.command(hidden=True)
def summary(
    system: str   = typer.Argument(...,       help="Nome do estudo/sistema", metavar="SYSTEM", envvar="RBD_SYSTEM"),
    t:      float = typer.Option(..., "--t",  help="Instante t para R(t)"),
):
    """Visão hierárquica do sistema por equipamento."""
    data = _req("GET", f"/systems/{system}/summary", params={"t": t})

    console.rule(f"[bold cyan]Sumário — {data['system']}  t={t}h[/bold cyan]")

    R_sys = data["R_sistema"]
    c_sys = _color(R_sys)
    console.print(f"  R_sistema = [{c_sys}]{R_sys:.6f} ({R_sys*100:.4f}%)[/{c_sys}]\n")

    def render(node: dict, indent: int = 0):
        pad  = "  " * indent
        pad2 = "  " * (indent + 1)
        c = _color(node["R_t"])
        gate_label = {"series": "SÉRIE", "parallel": "PARALELO", "koon": "k/n"}.get(node["gate_type"], node["gate_type"].upper())
        console.print(f"{pad}[bold cyan]◆ {node['name']}[/bold cyan]  [{gate_label}]  R=[{c}]{node['R_t']:.4f}[/{c}]")

        for b in node.get("blocks", []):
            cb = _color(b["R_t"])
            fp = str(b.get("failure_process", "—")).replace("_", " ")
            rp = str(b.get("repair_process", "—")).replace("_", " ")
            console.print(
                f"{pad2}■ [bold]{b['name']}[/bold]  "
                f"({b.get('model_type', '—')} | falha={fp} | reparo={rp})  "
                f"R=[{cb}]{b['R_t']:.4f}[/{cb}]  {b['dist']}"
            )
            for fm in b.get("failure_modes", []):
                cf = _color(fm["R_t"])
                console.print(f"{pad2}  ◦ {fm['name']:<22} R=[{cf}]{fm['R_t']:.4f}[/{cf}]  {fm['dist']}")

        for child in node.get("children", []):
            render(child, indent + 1)

    render(data["root"])


@analyze_app.command("criteria")
@app.command(hidden=True)
def criteria(
    system: str   = typer.Argument(...,        help="Nome do sistema", metavar="SYSTEM", envvar="RBD_SYSTEM"),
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
        "λ(t)", "IB", "CI", "Feasibility",
        show_lines=True, title="Critérios para PROMETHEE II"
    )

    for rank, comp in enumerate(data["components"], 1):
        ic = "red" if rank == 1 else "yellow" if rank == 2 else "white"
        c  = _color(comp["R_t"])
        feas     = comp.get("feasibility", None)
        feas_str = f"{feas:.2f}" if feas is not None else "—"
        c_feas   = "red" if feas and feas > 0.75 else "yellow" if feas and feas > 0.5 else "green"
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
            f"[{c_feas}]{feas_str}[/{c_feas}]",
        )
    console.print(t_crit)
    console.print()
    console.print(f"[dim]Dica: consuma GET /systems/{system}/criteria para integrar com PROMETHEE II.[/dim]")


@allocate_app.command("optimize")
@app.command(hidden=True)
def optimize(
    system:   str   = typer.Argument(...,        help="Nome do sistema", metavar="SYSTEM", envvar="RBD_SYSTEM"),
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
    console.print(f"  Índice de custo normalizado = {data['total_cost']:.4g}")
    console.print(f"  Viável     = {feasible_tag}")
    console.print()

    t_alloc = Table(
        "Rank", "Bloco", "R_atual", "R_meta", "ΔR (ganho)", "Feasibility", "Índice custo", "IB",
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


def _render_bocpd(system: str, block: str, metric: str, data: dict) -> None:
    console.rule(f"[bold cyan]BOCPD — {block} ({system})  métrica={metric}[/bold cyan]")
    console.print(f"  Pontos analisados : {data['n_points']}")
    console.print(f"  λ hazard          : {data['hazard_lambda']}")
    console.print(f"  Changepoints      : {data['n_changepoints']}")

    if data["detected"]:
        console.print(f"  Detectados em t   : {data['detected']}")
    else:
        console.print("  [green]Nenhum changepoint detectado — regime estável.[/green]")

    console.print()
    if data["regimes"]:
        t_reg = Table("Regime", "Início", "Fim", "N", "Média", "Std", "Tendência", show_lines=True)
        for i, r in enumerate(data["regimes"]):
            trend_color = "green" if r["trend"] == "caindo" else "red" if r["trend"] == "subindo" else "yellow"
            t_reg.add_row(
                f"#{i+1}",
                str(r["start"]), str(r["end"]), str(r["n"]),
                f"{r['mean']:.4f}", f"{r['std']:.4f}",
                f"[{trend_color}]{r['trend']}[/{trend_color}]",
            )
        console.print(t_reg)
        console.print()
        console.print("[dim]Tendência crescente em CI = componente ficando mais crítico.[/dim]")
        console.print("[dim]Tendência decrescente em CI = componente melhorando no contexto do sistema.[/dim]")


@app.command(hidden=True)
def bocpd(
    system:        str   = typer.Argument(...,                   help="Nome do sistema", metavar="SYSTEM", envvar="RBD_SYSTEM"),
    block:         str   = typer.Option(...,  "--block",  "-b",  help="Nome do bloco"),
    metric:        str   = typer.Option("criticality_importance", "--metric", "-m",
                                        help="criticality_importance | birnbaum_importance | R_componente | mttf | beta_crow | ttf"),
    hazard_lambda: float = typer.Option(50.0, "--lambda",        help="Duração esperada do run (nº observações)"),
):
    """Atalho legado para 'block bocpd'."""
    data = _req("GET", f"/systems/{system}/blocks/{block}/bocpd",
                params={"metric": metric, "hazard_lambda": hazard_lambda})
    _render_bocpd(system, block, metric, data)


@block_app.command("bocpd")
def block_bocpd(
    block:         str   = typer.Argument(...,                   help="Nome do bloco"),
    system:        str   = typer.Option(...,  "--system", "-s",  help="Nome do sistema", envvar="RBD_SYSTEM"),
    metric:        str   = typer.Option("criticality_importance", "--metric", "-m",
                                        help="criticality_importance | birnbaum_importance | R_componente | mttf | beta_crow | ttf"),
    hazard_lambda: float = typer.Option(50.0, "--lambda",        help="Duração esperada do run (nº observações)"),
):
    """Detecta mudanças de regime de degradação de um bloco."""
    data = _req("GET", f"/systems/{system}/blocks/{block}/bocpd",
                params={"metric": metric, "hazard_lambda": hazard_lambda})
    _render_bocpd(system, block, metric, data)


@analyze_app.command("importance-curve")
@app.command("importance-curve", hidden=True)
def importance_curve_cmd(
    system:   str = typer.Argument(...,            help="Nome do sistema", metavar="SYSTEM", envvar="RBD_SYSTEM"),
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




@allocate_app.command("arinc")
@app.command(hidden=True)
def arinc(
    system:      str   = typer.Argument(...,            help="Nome do sistema", metavar="SYSTEM", envvar="RBD_SYSTEM"),
    t:           float = typer.Option(...,  "--t",      help="Instante t para avaliação (horas)"),
    mtbf_target: float = typer.Option(...,  "--mtbf-target", help="MTBF alvo do sistema em horas (ex: 2000)"),
):
    """Alocação ARINC clássica — distribui requisito de MTBF pelo histórico de falhas."""
    data = _req("GET", f"/systems/{system}/arinc",
                params={"t": t, "mtbf_target": mtbf_target})

    console.rule(f"[bold cyan]Alocação ARINC — {data['system']}  t={t}h[/bold cyan]")

    console.print(f"  MTBF alvo sistema    = {data['mtbf_system_req']:,.0f} h")
    console.print(f"  λ alvo sistema       = {data['lambda_system_req']:.4e} f/h")
    console.print(f"  MTBF histórico impl. = {data['mtbf_system_hist']:,.0f} h")
    console.print(f"  λ histórica sistema  = {data['lambda_system_hist']:.4e} f/h")
    console.print(f"  R após alocação      = {data['R_system_allocated']:.4f}")
    console.print()

    t_arinc = Table(
        "Rank", "Bloco", "λ histórica", "Peso", "λ alvo",
        "MTBF atual", "MTBF alvo", "Gap",
        show_lines=True,
    )
    for rank, b in enumerate(data["blocks"], 1):
        gap     = b["gap"]
        c_gap   = "green" if gap <= 0 else "red"
        ic      = "red" if rank == 1 else "yellow" if rank == 2 else "white"
        t_arinc.add_row(
            f"[{ic}]#{rank}[/{ic}]",
            b["name"],
            f"{b['lambda_hist']:.4e}",
            f"{b['weight']:.4f}",
            f"{b['lambda_target']:.4e}",
            f"{b['mtbf_current']:,.0f} h",
            f"{b['mtbf_target']:,.0f} h",
            f"[{c_gap}]{gap:+,.0f} h[/{c_gap}]",
        )
    console.print(t_arinc)
    console.print()
    console.print("[dim]Gap > 0 → MTBF alvo acima do atual — revisar periodicidade do plano PM[/dim]")
    console.print("[dim]Gap < 0 → MTBF alvo abaixo do atual — pode relaxar frequência de manutenção[/dim]")
    console.print()
    console.print("[dim]Para alocação com Criticality Importance e Feasibility: rbd arinc-ic[/dim]")


@allocate_app.command("arinc-ic")
@app.command("arinc-ic", hidden=True)
def arinc_ic(
    system:      str   = typer.Argument(...,            help="Nome do sistema", metavar="SYSTEM", envvar="RBD_SYSTEM"),
    t:           float = typer.Option(...,  "--t",      help="Instante t para avaliação (horas)"),
    mtbf_target: float = typer.Option(...,  "--mtbf-target", help="MTBF alvo do sistema em horas (ex: 2000)"),
    f_max:       float = typer.Option(0.75, "--f-max",  help="Limiar de feasibility — blocos acima são excluídos (padrão 0.75)"),
):
    """Alocação ARINC-IC — pondera por Criticality Importance e Feasibility."""
    data = _req("GET", f"/systems/{system}/arinc-ic",
                params={"t": t, "mtbf_target": mtbf_target, "f_max": f_max})

    console.rule(f"[bold cyan]Alocação ARINC-IC — {data['system']}  t={t}h[/bold cyan]")

    c_sys = _color(data["R_system"])
    console.print(f"  R_sistema atual  = [{c_sys}]{data['R_system']:.4f}[/{c_sys}]")
    console.print(f"  R após alocação  = {data['R_system_allocated']:.4f}")
    console.print(f"  MTBF alvo sistema= {data['mtbf_system_req']:,.0f} h")
    console.print(f"  Limiar feasibility= {data['feasibility_threshold']}")
    console.print()

    # ── Blocos ativos ────────────────────────────────────────────────────
    actives = data["blocks_active"]
    if actives:
        console.print(f"[bold]Blocos elegíveis ({len(actives)}):[/bold]")
        t_act = Table(
            "Rank", "Bloco", "CI(t)", "Feas", "Peso",
            "MTBF atual", "MTBF alvo", "Gap PM",
            "R atual", "R alvo", "ΔR", "CAPEX?",
            show_lines=True,
        )
        for rank, b in enumerate(actives, 1):
            # só exibe com destaque blocos com peso significativo
            ic = "red" if rank == 1 else "yellow" if rank == 2 else "white"
            gap     = b["mtbf_gap"]
            delta_r = b["delta_R"]
            c_gap   = "green" if gap <= 0 else "red"
            c_dr    = "red" if b["capex_signal"] else "green" if delta_r <= 0 else "yellow"
            capex   = "[red]SIM[/red]" if b["capex_signal"] else "[green]não[/green]"
            t_act.add_row(
                f"[{ic}]#{rank}[/{ic}]",
                b["name"],
                f"{b['ic']:.4f}",
                f"{b['feasibility']:.2f}",
                f"{b['weight']:.4f}",
                f"{b['mtbf_current']:,.0f} h",
                f"{b['mtbf_target']:,.0f} h" if b["mtbf_target"] < 1e9 else "—",
                f"[{c_gap}]{gap:+,.0f} h[/{c_gap}]" if abs(gap) < 1e9 else "—",
                f"{b['R_current']:.4f}",
                f"{b['R_target']:.4f}",
                f"[{c_dr}]{delta_r:+.4f}[/{c_dr}]",
                capex,
            )
        console.print(t_act)
        console.print()

        # Interpretações detalhadas
        console.rule("[dim]Interpretações[/dim]")
        for b in actives:
            if b["weight"] < 1e-6:
                continue  # omite blocos sem peso — já explicado na tabela
            ic_label = "red" if b["ic"] > 0.5 else "yellow" if b["ic"] > 0.1 else "white"
            console.print(f"  [bold][{ic_label}]{b['name']}[/{ic_label}][/bold]  "
                          f"(CI={b['ic']:.4f}, peso={b['weight']:.4f})")
            console.print(f"    [cyan]PM:[/cyan]      {b['pm_interpretation']}")
            console.print(f"    [magenta]Projeto:[/magenta] {b['project_interpretation']}")
            console.print()

    # ── Blocos excluídos ─────────────────────────────────────────────────
    excluded = data["blocks_excluded"]
    if excluded:
        console.print()
        console.print(f"[yellow]Blocos excluídos por feasibility > {data['feasibility_threshold']} ({len(excluded)}):[/yellow]")
        t_exc = Table("Bloco", "Feasibility", "CI(t)", "Motivo", show_lines=False)
        for b in excluded:
            t_exc.add_row(
                b["name"],
                f"{b['feasibility']:.2f}",
                f"{b['ic']:.4f}",
                "Melhoria considerada inviável — fora do escopo de otimização",
            )
        console.print(t_exc)
        console.print()

    # ── Nota metodológica ────────────────────────────────────────────────
    console.print(f"[dim]{data['method_note']}[/dim]")



@ram_app.command("simulate")
@app.command(hidden=True)
def simulate(
    system:     str   = typer.Argument(...,              help="Nome do sistema", metavar="SYSTEM", envvar="RBD_SYSTEM"),
    T:          float = typer.Option(...,  "--T",        help="Horizonte de simulação em horas (ex: 8760 = 1 ano)"),
    n_sim:      int   = typer.Option(10_000, "--n-sim",  help="Número de iterações MCS (padrão 10.000)"),
    n_points:   int   = typer.Option(50,   "--n-points", help="Pontos nas curvas R(t) e A(t)"),
    confidence: float = typer.Option(0.90, "--confidence", help="Nível do IC (padrão 0.90)"),
    workers:    int   = typer.Option(-1,   "--workers",  help="Workers paralelos (-1 = todos os cores)"),
    seed:       Optional[int] = typer.Option(None, "--seed", help="Semente para reprodutibilidade"),
    timeout:    float = typer.Option(SIM_TIMEOUT, "--timeout", help="Timeout HTTP em segundos para simulações longas"),
):
    """Simulação RAM via Monte Carlo — R(t), A(t), M(t), ENF com IC."""
    params: dict = {
        "T_missao":   T,
        "n_sim":      n_sim,
        "n_points":   n_points,
        "confidence": confidence,
        "n_workers":  workers,
    }
    if seed is not None:
        params["seed"] = seed

    console.print(f"[dim]Rodando MCS: N={n_sim:,} iterações, T={T:.0f}h, workers={workers}...[/dim]")
    data = _req("GET", f"/systems/{system}/simulate", params=params, timeout=timeout)

    ic_pct = int(data["confidence"] * 100)

    console.rule(f"[bold cyan]Simulação RAM — {data['system']}  T={data['T_missao']:.0f}h[/bold cyan]")

    # ── Cabeçalho ────────────────────────────────────────────────────────────
    c_a = _color(data["A_mean"])
    console.print(f"  Iterações  : {data['n_sim']:,}  |  Workers: {data['n_workers']}  |  Tempo: {data['elapsed_s']:.2f}s")
    console.print(f"  IC         : {ic_pct}%  (percentis {(1-data['confidence'])/2*100:.1f}% / {(1-(1-data['confidence'])/2)*100:.1f}%)")
    console.print()

    # ── Disponibilidade ───────────────────────────────────────────────────────
    console.print("  [bold]Disponibilidade média (sistema):[/bold]")
    console.print(f"  A_mean = [{c_a}]{data['A_mean']*100:.4f}%[/{c_a}]  "
                  f"IC{ic_pct}% = [{data['A_p_lo']*100:.4f}%, {data['A_p_hi']*100:.4f}%]  "
                  f"{_bar(data['A_mean'])}")
    console.print()

    # ── ENF e MTTR ────────────────────────────────────────────────────────────
    console.print(f"  ENF sistema    = {data['ENF_system']:.2f} falhas em {data['T_missao']:.0f}h")
    console.print(f"  MTTR simulado  = {data['MTTR_sim']:.1f} h")
    console.print()

    # ── Por bloco ────────────────────────────────────────────────────────────
    console.rule("[dim]Por componente[/dim]")
    t_blk = Table(
        "Rank", "Componente",
        "Reparo", "Política", "A sim", "MTTF sim", "MTTF analítico", "Δ%",
        "ENF", "Downtime contrib.",
        show_lines=True,
    )
    for rank, b in enumerate(data["blocks"], 1):
        ic  = "red" if rank == 1 else "yellow" if rank == 2 else "white"
        mttf_s = f"{b['mttf_sim']:,.0f} h" if b["mttf_sim"] else "∞"
        a_sim = b.get("availability_mean")
        a_s = f"[{_color(a_sim)}]{a_sim*100:.4f}%[/{_color(a_sim)}]" if a_sim is not None else "—"
        delta  = b["mttf_delta_pct"]
        c_d    = "red" if delta is not None and delta > 30 else "yellow" if delta is not None and delta > 10 else "green"
        delta_s = f"[{c_d}]{delta:.1f}%[/{c_d}]" if delta is not None else "—"
        t_blk.add_row(
            f"[{ic}]#{rank}[/{ic}]",
            b["name"],
            str(b.get("repair_source") or b.get("repair_process") or "—").replace("_", " "),
            f"{str(b.get('repair_policy', 'perfect_repair')).replace('_', ' ')} q={float(b.get('repair_effectiveness_q', 0.0)):g}",
            a_s,
            mttf_s,
            f"{b['mttf_analytic']:,.0f} h",
            delta_s,
            f"{b['enf']:.3f}",
            f"{b['downtime_contrib_pct']:.1f}%",
        )
    console.print(t_blk)
    console.print()

    # ── Curva R(t) e A(t) — amostra de pontos ────────────────────────────────
    console.rule("[dim]Curvas R(t) e A(t)[/dim]")
    t_pts  = data["t_points"]
    r_mean = data["R_mean"]
    a_mean = data["A_mean_curve"]
    r_plo  = data["R_p_lo"]
    r_phi  = data["R_p_hi"]

    # Seleciona ~8 pontos representativos
    step  = max(1, len(t_pts) // 8)
    idxs  = list(range(0, len(t_pts), step)) + [len(t_pts) - 1]
    idxs  = sorted(set(idxs))

    t_curve = Table("t (h)", "R_mean", f"IC{ic_pct}% R", "A_mean", show_lines=False)
    for idx in idxs:
        c = _color(r_mean[idx])
        t_curve.add_row(
            f"{t_pts[idx]:,.0f}",
            f"[{c}]{r_mean[idx]:.4f}[/{c}]",
            f"[{c_a}][{r_plo[idx]:.4f}, {r_phi[idx]:.4f}][/{c_a}]",
            f"{a_mean[idx]:.4f}",
        )
    console.print(t_curve)
    console.print()

    # ── M(t) — percentis de reparo ────────────────────────────────────────────
    if data.get("M_cdf_times") and len(data["M_cdf_times"]) > 1:
        console.rule("[dim]Maintainability M(t)[/dim]")
        m_times  = data["M_cdf_times"]
        m_values = data["M_cdf_values"]
        # Interpola percentis 50, 80, 90, 95
        t_m = Table("Percentil", "TTR (h)", show_lines=False)
        for pct in [0.50, 0.80, 0.90, 0.95]:
            idx = min(range(len(m_values)), key=lambda i: abs(m_values[i] - pct))
            t_m.add_row(f"M{int(pct*100)}", f"{m_times[idx]:.1f} h")
        console.print(t_m)
        console.print()

    console.print(f"[dim]{data['method_note']}[/dim]")



@ram_app.command("diagram")
@app.command(hidden=True)
def diagram(
    system: str            = typer.Argument(..., help="Nome do sistema", metavar="SYSTEM", envvar="RBD_SYSTEM"),
    t:      float          = typer.Option(...,   "--t",      help="Instante t para métricas R(t)"),
    output: Optional[str]  = typer.Option(None,  "--output", "-o",
                             help="Arquivo de saída .svg (padrão: {system}_t{t}.svg)"),
):
    """Gera diagrama RBD em SVG — retângulos com métricas e colorização por R(t)."""
    out_file = output or f"{system}_t{int(t)}.svg"

    console.print(f"[dim]Gerando diagrama RBD para {system} em t={t:.0f}h...[/dim]")

    try:
        r = _get(f"/systems/{system}/diagram", params={"t": t}, timeout=30)
    except httpx.ConnectError:
        console.print(f"[red][ERROR] Não foi possível conectar à API em {API_URL}[/red]")
        raise typer.Exit(1)

    if not r.is_success:
        try:
            detail = r.json().get("detail", r.text)
        except Exception:
            detail = r.text or f"HTTP {r.status_code}"
        console.print(f"[red][ERROR] {detail}[/red]")
        raise typer.Exit(1)

    with open(out_file, "w", encoding="utf-8") as f:
        f.write(r.text)

    console.print(f"[green]✓ Diagrama salvo em: {out_file}[/green]")
    console.print("[dim]  Abra em qualquer navegador ou visualizador SVG.[/dim]")
    console.print(f"[dim]  Para PDF: inkscape --export-pdf={out_file.replace('.svg','.pdf')} {out_file}[/dim]")



@ram_app.command("report")
@app.command(hidden=True)
def report(
    system:      str            = typer.Argument(...,            help="Nome do sistema", metavar="SYSTEM", envvar="RBD_SYSTEM"),
    t:           float          = typer.Option(...,  "--t",      help="Instante t para avaliação"),
    mtbf_target: Optional[float]= typer.Option(None, "--mtbf-target", help="MTBF alvo para ARINC-IC (opcional)"),
    f_max:       float          = typer.Option(0.75, "--f-max",  help="Limiar feasibility ARINC-IC"),
    n_sim:       int            = typer.Option(0,    "--n-sim",  help="Iterações MCS (0 = sem simulação)"),
    analyst:     str            = typer.Option("",   "--analyst",help="Nome do analista"),
    company:     str            = typer.Option("",   "--company",help="Empresa / Unidade"),
    output:      Optional[str]  = typer.Option(None, "--output", "-o",
                                  help="Arquivo PDF de saída (padrão: {system}_t{t}.pdf)"),
):
    """Gera relatório PDF completo — diagrama RBD, métricas, ARINC-IC e simulação RAM."""
    import os
    if output:
        out_file = output
    else:
        os.makedirs("reports", exist_ok=True)
        out_file = os.path.join("reports", f"{system}_t{int(t)}.pdf")

    params: dict = {"t": t, "f_max": f_max, "n_sim": n_sim}
    if mtbf_target:
        params["mtbf_target"] = mtbf_target
    if analyst:
        params["analyst"] = analyst
    if company:
        params["company"] = company

    sections = ["diagrama", "métricas"]
    if mtbf_target:
        sections.append("ARINC-IC")
    if n_sim > 0:
        sections.append(f"RAM N={n_sim:,}")

    console.print(f"[dim]Gerando relatório: {' + '.join(sections)}...[/dim]")
    if n_sim > 0:
        console.print(f"[dim]Simulação MCS em andamento ({n_sim:,} iterações)...[/dim]")

    try:
        r = _get(f"/systems/{system}/report", params=params, timeout=300)
    except httpx.ConnectError:
        console.print(f"[red][ERROR] Não foi possível conectar à API em {API_URL}[/red]")
        raise typer.Exit(1)

    if not r.is_success:
        try:
            detail = r.json().get("detail", r.text)
        except Exception:
            detail = r.text or f"HTTP {r.status_code}"
        console.print(f"[red][ERROR] {detail}[/red]")
        raise typer.Exit(1)

    with open(out_file, "wb") as f:
        f.write(r.content)

    size_kb = len(r.content) / 1024
    console.print(f"[green]✓ Relatório salvo em: {out_file}  ({size_kb:.1f} KB)[/green]")
    console.print(f"  Seções: {', '.join(sections)}")


if __name__ == "__main__":
    app()
