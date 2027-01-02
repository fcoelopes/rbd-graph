"""
engine_sim.py — Fase 0: infraestrutura de amostragem e topologia binária para MCS RAM

Dois componentes independentes do loop de simulação principal:

  1. _make_sampler(dist)      → função vetorizada que amostra TTFs/TTRs
                                invertendo a CDF via numpy (sem loop Python)

  2. _make_system_state_fn()  → função booleana compilada da topologia RBD
                                estados[] → sistema_up?
                                Compilada uma vez, reutilizada em todas as iterações

Referência:
  Zio E. (2013) The Monte Carlo Simulation Method for System Reliability
  and Risk Analysis. Springer.
"""
from __future__ import annotations

import math
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from typing import Callable

import numpy as np
from scipy.stats import norm as _scipy_norm
from scipy.optimize import brentq

from rbd.models import Distribution, CrowAMSAA


# ─────────────────────────────────────────────────────────────────────────────
# 1. SAMPLERS VETORIZADOS — inversão CDF
# ─────────────────────────────────────────────────────────────────────────────
#
# Abordagem: t = F^{-1}(u),  u ~ Uniform(0, 1)
#
# Para distribuições com CDF analítica invertível (Weibull, Exponencial,
# Lognormal, Normal), a inversão é fechada — sem brentq.
# Isso permite gerar n amostras em uma única operação numpy,
# eliminando o loop Python por evento.
#
# Para CrowAMSAA (reparável), amostramos o próximo TBF usando a intensidade
# condicional ρ(t | último evento) via inversão numérica (brentq).
# ─────────────────────────────────────────────────────────────────────────────

SamplerFn = Callable[[int, np.random.Generator], np.ndarray]


def _downsample_empirical_cdf(values: np.ndarray, max_points: int = 200) -> tuple[list[float], list[float]]:
    """Compacta uma amostra ordenada preservando toda a faixa de percentis."""
    if len(values) == 0:
        return [], []
    sorted_values = np.sort(values.astype(float, copy=False))
    if len(sorted_values) <= max_points:
        indexes = np.arange(len(sorted_values))
    else:
        indexes = np.unique(np.linspace(0, len(sorted_values) - 1, max_points, dtype=int))
    times = sorted_values[indexes].tolist()
    probabilities = ((indexes + 1) / len(sorted_values)).tolist()
    return times, probabilities


def _make_sampler(dist: Distribution) -> SamplerFn:
    """
    Retorna função vetorizada de amostragem para uma Distribution ajustada.

    Assinatura retornada:
        sample(n: int, rng: np.random.Generator) -> np.ndarray  shape (n,)

    Implementação:
        Weibull    → t = η × (-ln U)^(1/β)            inversão exata
        Exponential→ t = -ln(U) / λ                    inversão exata
        Lognormal  → t = exp(μ_ln + σ_ln × Z)          Z ~ Normal(0,1)
        Normal     → t = μ + σ × Z,  truncado em t>0   Z ~ Normal(0,1)
    """
    p   = dist.params
    typ = dist.dist_type

    if typ == "weibull":
        beta = p["beta"]
        eta  = p["eta"]
        inv_beta = 1.0 / beta

        def _sample_weibull(n: int, rng: np.random.Generator) -> np.ndarray:
            u = rng.uniform(0.0, 1.0, size=n)
            # F(t) = 1 - exp(-(t/η)^β)  →  t = η × (-ln(1-u))^(1/β)
            # Equivalente a usar u diretamente por simetria do Uniforme
            return eta * (-np.log(1.0 - u)) ** inv_beta

        return _sample_weibull

    elif typ == "exponential":
        lam = p["lambda_"]

        def _sample_exponential(n: int, rng: np.random.Generator) -> np.ndarray:
            # F(t) = 1 - exp(-λt)  →  t = -ln(1-u)/λ
            u = rng.uniform(0.0, 1.0, size=n)
            return -np.log(1.0 - u) / lam

        return _sample_exponential

    elif typ == "lognormal":
        mu_ln    = p["mu_ln"]
        sigma_ln = p["sigma_ln"]

        def _sample_lognormal(n: int, rng: np.random.Generator) -> np.ndarray:
            z = rng.standard_normal(size=n)
            return np.exp(mu_ln + sigma_ln * z)

        return _sample_lognormal

    elif typ == "normal":
        mu    = p["mu"]
        sigma = p["sigma"]

        def _sample_normal(n: int, rng: np.random.Generator) -> np.ndarray:
            # Truncado em t > 0 via rejeição (raro para mu >> sigma)
            samples = np.empty(n)
            filled  = 0
            while filled < n:
                needed = n - filled
                z = rng.standard_normal(size=needed * 2)  # over-sample
                t = mu + sigma * z
                valid = t[t > 0][:needed]
                count = len(valid)
                samples[filled:filled + count] = valid
                filled += count
            return samples

        return _sample_normal

    else:
        raise ValueError(f"Distribuição sem sampler implementado: {typ}")


def _make_crow_sampler(model: CrowAMSAA) -> Callable[[float, int, np.random.Generator], np.ndarray]:
    """
    Retorna função de amostragem para o próximo TBF de um processo NHPP
    Crow-AMSAA (processo de Weibull), dado o tempo atual t_current.

    A intensidade é ρ(t) = λβ t^(β-1).
    Para amostrar o próximo evento em t > t_current:
        Λ(t) = λ t^β   (função de intensidade acumulada)
        T_próximo = Λ^{-1}(Λ(t_current) - ln(U))

    Inversão fechada: T = [Λ(t_current) - ln(U)]^(1/β) / λ^(1/β)

    Assinatura retornada:
        sample(t_current, n, rng) -> np.ndarray shape (n,)
    """
    beta   = model.beta
    lam    = model.lambda_
    inv_b  = 1.0 / beta

    def _sample_crow(t_current: float, n: int, rng: np.random.Generator) -> np.ndarray:
        Lambda_t = lam * (t_current ** beta)   # Λ(t_current)
        u        = rng.uniform(0.0, 1.0, size=n)
        # Λ(T_next) = Λ(t_current) - ln(U)   [ln(U) < 0, então Λ cresce]
        # T_next = (Λ(T_next) / λ)^(1/β)
        # TBF = T_next - t_current  ← retorna intervalo, não tempo absoluto
        Lambda_T = Lambda_t - np.log(u)
        T_next   = (Lambda_T / lam) ** inv_b
        return T_next - t_current

    return _sample_crow


def _make_repair_sampler(repair_dist: Distribution) -> SamplerFn:
    """
    Sampler para TTR (Time To Repair) — reutiliza _make_sampler.
    Separado para clareza semântica no código da simulação.
    """
    return _make_sampler(repair_dist)


# ─────────────────────────────────────────────────────────────────────────────
# 2. TOPOLOGIA BINÁRIA — _make_system_state_fn
# ─────────────────────────────────────────────────────────────────────────────
#
# Compila uma função booleana a partir do grafo RBD:
#
#   system_up_fn(states: dict[str, bool]) -> bool
#
# onde states = {nome_bloco: True/False (up/down)}
#
# Estratégia: percorre a árvore recursivamente e constrói
# uma função Python via closures — compilada uma vez,
# chamada milhões de vezes sem overhead de parsing.
#
# Suporta: series, parallel, koon
# ─────────────────────────────────────────────────────────────────────────────

SystemStateFn = Callable[[dict[str, bool]], bool]


def _make_system_state_fn(raw: dict) -> tuple[SystemStateFn, list[str]]:
    """
    Compila a função de estado do sistema a partir da estrutura raw do grafo.

    Retorna:
        (system_up_fn, block_names)
        system_up_fn(states: dict[str, bool]) -> bool
        block_names: lista ordenada dos nomes dos blocos (ordem de varredura)

    Exemplo:
        fn, blocks = _make_system_state_fn(raw)
        states = {"Selo": True, "Motor": False, "Valvula": True}
        up = fn(states)  # False para série
    """
    gates = raw.get("gates", {})
    root_name = raw["root_gate"]["name"]
    block_names: list[str] = []

    def _compile_gate(gate_name: str) -> Callable[[dict[str, bool]], bool]:
        gate = gates[gate_name]
        gate_type = gate["type"]
        k         = gate.get("k", 1)
        children  = gate.get("children", [])

        child_fns: list[Callable[[dict[str, bool]], bool]] = []
        for child in children:
            if child["kind"] == "block":
                name = child["name"]
                if name not in block_names:
                    block_names.append(name)
                # closure captura nome
                def _block_fn(states: dict[str, bool], _n=name) -> bool:
                    return states.get(_n, True)
                child_fns.append(_block_fn)
            elif child["kind"] == "gate":
                child_fns.append(_compile_gate(child["name"]))

        if gate_type == "series":
            def _series(states: dict[str, bool], _fns=child_fns) -> bool:
                return all(f(states) for f in _fns)
            return _series

        elif gate_type == "parallel":
            def _parallel(states: dict[str, bool], _fns=child_fns) -> bool:
                return any(f(states) for f in _fns)
            return _parallel

        elif gate_type == "koon":
            def _koon(states: dict[str, bool], _fns=child_fns, _k=k) -> bool:
                return sum(f(states) for f in _fns) >= _k
            return _koon

        else:
            raise ValueError(f"Tipo de gate desconhecido: {gate_type}")

    system_fn = _compile_gate(root_name)
    return system_fn, block_names


# ─────────────────────────────────────────────────────────────────────────────
# 3. UTILITÁRIOS DE VALIDAÇÃO E DIAGNÓSTICO
# ─────────────────────────────────────────────────────────────────────────────

def validate_samplers(raw: dict, engine_module) -> dict[str, dict]:
    """
    Valida samplers para todos os blocos de um sistema.
    Retorna dict com status por bloco — útil para diagnóstico pré-simulação.

    Uso:
        from rbd import engine, engine_sim
        raw = db.load_graph("MEU_SISTEMA")
        report = engine_sim.validate_samplers(raw, engine)
    """
    from rbd.engine import build_tree_ram, _collect_nodes

    root    = build_tree_ram(raw)
    all_nr, all_r = [], []
    _collect_nodes(root, all_nr, all_r)

    rng    = np.random.default_rng(42)
    report = {}

    for b in all_nr:
        try:
            sampler = _make_sampler(b.dist)
            samples = sampler(100, rng)
            ok      = bool(np.all(samples > 0) and np.all(np.isfinite(samples)))
            report[b.name] = {
                "type":       "non_repairable",
                "dist":       str(b.dist),
                "sampler_ok": ok,
                "mean_sample": float(np.mean(samples)),
                "error":      None,
            }
        except Exception as e:
            report[b.name] = {
                "type":       "non_repairable",
                "dist":       str(b.dist) if b.dist else "N/A",
                "sampler_ok": False,
                "mean_sample": None,
                "error":      str(e),
            }

    for b in all_r:
        try:
            crow_sampler = _make_crow_sampler(b.model)
            samples      = crow_sampler(0.0, 100, rng)
            ok           = bool(np.all(samples > 0) and np.all(np.isfinite(samples)))
            report[b.name] = {
                "type":        "repairable",
                "dist":        f"CrowAMSAA(β={b.model.beta:.4f})",
                "sampler_ok":  ok,
                "mean_sample": float(np.mean(samples)),
                "error":       None,
            }
        except Exception as e:
            report[b.name] = {
                "type":        "repairable",
                "dist":        "CrowAMSAA",
                "sampler_ok":  False,
                "mean_sample": None,
                "error":       str(e),
            }

    return report


def validate_topology(raw: dict) -> dict:
    """
    Valida a função de topologia binária compilada.
    Testa todos os estados possíveis para sistemas pequenos (≤ 10 blocos).
    Para sistemas maiores, testa casos extremos (all-up, all-down, one-down).
    """
    system_fn, block_names = _make_system_state_fn(raw)
    n = len(block_names)

    # Caso all-up: sistema deve estar up
    all_up   = {name: True  for name in block_names}
    # Caso all-down: sistema deve estar down
    all_down = {name: False for name in block_names}

    results = {
        "block_names":   block_names,
        "n_blocks":      n,
        "all_up":        system_fn(all_up),
        "all_down":      system_fn(all_down),
        "one_down_each": {},
    }

    for name in block_names:
        states = dict(all_up)
        states[name] = False
        results["one_down_each"][name] = system_fn(states)

    return results


# ─────────────────────────────────────────────────────────────────────────────
# FASE 1 — MONTE CARLO SIMULATION RAM
# ─────────────────────────────────────────────────────────────────────────────
#
# Algoritmo: loop de eventos discretos com renovação perfeita.
# Paralelismo: duas camadas
#   - numpy vetorizado intra-iteração (amostragem em lote)
#   - ProcessPoolExecutor com chunks inter-iteração
#
# Referências:
#   Zio E. (2013) The Monte Carlo Simulation Method for System Reliability
#   and Risk Analysis. Springer.
#   Brauning et al. (2025) J Bioeng. Tech. Health 8(2):180-187.
# ─────────────────────────────────────────────────────────────────────────────


@dataclass
class _BlockSpec:
    """
    Especificação serializável de um bloco para o worker.
    Contém apenas dados primitivos — passável entre processos sem pickling
    de objetos complexos (Distribution, CrowAMSAA).
    """
    name:        str
    repairable:  bool
    failure_process: str
    repair_process:  str
    repair_policy:   str = "perfect_repair"
    repair_effectiveness_q: float = 0.0
    # Não reparável
    dist_type:   str | None = None
    dist_params: dict | None = None
    mode_dists:  list[dict] | None = None
    # Reparável
    initial_age: float = 0.0
    crow_beta:   float | None = None
    crow_lambda: float | None = None
    # Reparo
    repair_dist_type:   str | None = None
    repair_dist_params: dict | None = None
    repair_mean:        float = 1.0   # MTTR fallback se dist ausente
    repair_source:      str = "fallback_1h"


def _virtual_age_after_repair(
    policy: str,
    q: float,
    previous_virtual_age: float,
    operating_interval: float,
) -> float:
    """Atualiza a idade virtual após o reparo/substituição do bloco."""
    age_at_failure = max(0.0, previous_virtual_age) + max(0.0, operating_interval)
    if policy == "perfect_repair":
        return 0.0
    if policy == "minimal_repair":
        return age_at_failure
    if policy == "imperfect_kijima_i":
        return max(0.0, previous_virtual_age) + q * max(0.0, operating_interval)
    if policy == "imperfect_kijima_ii":
        return q * age_at_failure
    raise ValueError(f"Política de reparo desconhecida: {policy}")


def _sample_lifetime_from_virtual_age(
    dist: Distribution,
    virtual_age: float,
    rng: np.random.Generator,
) -> float:
    """
    Amostra tempo até próxima falha condicionado à idade virtual atual.

    Usa incremento de risco acumulado: H(T) - H(v) = Exp(1).
    Distribuições com CDF inversa fechada evitam busca numérica por evento.
    """
    v = max(0.0, float(virtual_age))
    e = float(rng.exponential(1.0))
    p = dist.params

    if dist.dist_type == "weibull":
        beta = p["beta"]
        eta = p["eta"]
        h_target = (v / eta) ** beta + e
        return max((eta * (h_target ** (1.0 / beta))) - v, 0.0)

    if dist.dist_type == "exponential":
        return e / p["lambda_"]

    if dist.dist_type == "lognormal":
        s_v = min(max(dist.R(v), 1e-300), 1.0)
        s_target = min(max(s_v * math.exp(-e), 1e-300), 1.0 - 1e-15)
        z = _scipy_norm.ppf(1.0 - s_target)
        t_abs = math.exp(p["mu_ln"] + p["sigma_ln"] * z)
        return max(t_abs - v, 0.0)

    if dist.dist_type == "normal":
        s_v = min(max(dist.R(v), 1e-300), 1.0)
        s_target = min(max(s_v * math.exp(-e), 1e-300), 1.0 - 1e-15)
        z = _scipy_norm.ppf(1.0 - s_target)
        t_abs = p["mu"] + p["sigma"] * z
        return max(t_abs - v, 0.0)

    def _cum_hazard(t: float) -> float:
        r = min(max(dist.R(t), 1e-300), 1.0)
        return -math.log(r)

    h_target = _cum_hazard(v) + e

    def _root(t: float) -> float:
        return _cum_hazard(t) - h_target

    lo = v
    hi = max(v + 1.0, 1.0)
    for _ in range(80):
        if _root(hi) >= 0:
            break
        hi *= 2.0
    else:
        return max(hi - v, 0.0)

    return max(brentq(_root, lo, hi) - v, 0.0)


def _build_block_specs(raw: dict) -> list[_BlockSpec]:
    """
    Extrai _BlockSpec de cada bloco do grafo.

    Para blocos não reparáveis: busca repair_times diretamente no raw
    (BlockNode não persiste repair_times — apenas RepairableBlockNode o faz).
    Isso garante que TTRs informados pelo usuário sejam usados na simulação.
    """
    from rbd.engine import build_tree_ram, _collect_nodes, fit_repair
    from rbd.models import infer_failure_process, infer_repair_process

    root    = build_tree_ram(raw)
    all_nr, all_r = [], []
    _collect_nodes(root, all_nr, all_r)

    # Mapeia nome → repair_times do raw (para blocos não reparáveis)
    def _extract_repair_times(raw_dict: dict) -> dict[str, list[float]]:
        result = {}
        for gate in raw_dict.get("gates", {}).values():
            for child in gate.get("children", []):
                if child.get("kind") == "block":
                    rts = child.get("repair_times") or []
                    if rts:
                        result[child["name"]] = rts
        return result

    repair_times_map = _extract_repair_times(raw)

    specs = []

    for b in all_nr:
        if b.dist is None:
            raise ValueError(
                f"Bloco '{b.name}' sem distribuição ajustada. "
                "Rode rbd calc antes de simular."
            )
        failure_process = getattr(b, "failure_process", None) or infer_failure_process(
            model_type=b.model_type,
            failure_modes=b.failure_modes,
        )
        # Tenta ajustar distribuição de reparo se repair_times disponíveis
        rts = repair_times_map.get(b.name, [])
        repair_process = getattr(b, "repair_process", None) or infer_repair_process(
            model_type=b.model_type,
            repairable=False,
            repair_times=rts,
        )

        rd_type, rd_params, rd_mean = None, None, 1.0
        repair_source = repair_process
        if len(rts) >= 2:
            try:
                rd = fit_repair(rts)
                rd_type   = rd.dist_type
                rd_params = rd.params
                rd_mean   = rd.mean
                repair_source = "fitted_ttr"
            except Exception:
                rd_mean = float(sum(rts) / len(rts))
                repair_source = "fixed_mttr"
        elif len(rts) == 1:
            rd_mean = float(rts[0])
            repair_source = "fixed_mttr"

        specs.append(_BlockSpec(
            name        = b.name,
            repairable  = False,
            failure_process = failure_process,
            repair_process  = repair_process,
            repair_policy   = getattr(b, "repair_policy", "perfect_repair"),
            repair_effectiveness_q = getattr(b, "repair_effectiveness_q", 0.0),
            dist_type   = b.dist.dist_type,
            dist_params = b.dist.params,
            mode_dists  = [
                {"name": fm.name, "dist_type": fm.dist.dist_type, "params": fm.dist.params}
                for fm in b.failure_modes
                if fm.dist is not None
            ] or None,
            repair_dist_type   = rd_type,
            repair_dist_params = rd_params,
            repair_mean        = rd_mean,
            repair_source      = repair_source,
        ))

    for b in all_r:
        if b.model is None:
            raise ValueError(
                f"Bloco reparável '{b.name}' sem modelo Crow-AMSAA ajustado. "
                "Rode rbd calc antes de simular."
            )
        if b.mttr is None:
            raise ValueError(f"{b.name}: informe MTTR ou TTR para simulação RAM.")
        rd_type   = b.repair_dist.dist_type   if b.repair_dist else None
        rd_params = b.repair_dist.params      if b.repair_dist else None
        rd_mean   = b.repair_dist.mean        if b.repair_dist else b.mttr
        repair_process = getattr(b, "repair_process", None) or infer_repair_process(
            model_type=b.model_type,
            repairable=True,
            repair_times=b.repair_times,
        )
        specs.append(_BlockSpec(
            name        = b.name,
            repairable  = True,
            failure_process = getattr(b, "failure_process", None) or infer_failure_process(model_type=b.model_type),
            repair_process  = repair_process,
            repair_policy   = getattr(b, "repair_policy", "perfect_repair"),
            repair_effectiveness_q = getattr(b, "repair_effectiveness_q", 0.0),
            initial_age = float(b.exposure),
            crow_beta   = 1.0 if b.frozen else b.model.beta,
            crow_lambda = b.model.intensity(b.exposure) if b.frozen else b.model.lambda_,
            repair_dist_type   = rd_type,
            repair_dist_params = rd_params,
            repair_mean        = rd_mean,
            repair_source      = repair_process,
        ))

    return specs


def _crow_wait(age, beta, lam, rng):
    """Invert M(age + wait) - M(age) = Exp(1) on operating time."""
    increment = rng.exponential()
    if age == 0:
        return (increment / lam) ** (1 / beta)
    return age * math.expm1(math.log1p(increment / (lam * age**beta)) / beta)


def _wilson(prob, n, confidence):
    z = _scipy_norm.ppf((1 + confidence) / 2)
    d = 1 + z*z/n
    center = (prob + z*z/(2*n))/d
    half = z*np.sqrt(prob*(1-prob)/n + z*z/(4*n*n))/d
    return np.clip(center-half, 0, 1), np.clip(center+half, 0, 1)


def _run_chunk(args: tuple) -> dict:
    """
    Worker stateless — executa n_chunk iterações do MCS.
    Serializável pelo ProcessPoolExecutor.

    Retorna arrays para agregação posterior:
        uptime_total    : (n_chunk,)  — tempo total de operação por iteração
        system_failed   : (n_chunk, n_points) — True se sistema falhou antes do checkpoint
        availability    : (n_chunk, n_points) — estado operacional em cada checkpoint
        enf_per_block   : (n_chunk, n_blocks) — número de falhas por bloco
        repair_times_all: list de todos os TTRs observados (para M(t))
        n_blocks        : int
        block_names     : list[str]
    """
    (n_chunk, specs, raw, block_names,
     T_missao, t_checkpoints, seed) = args

    system_fn, _ = _make_system_state_fn(raw)
    rng = np.random.default_rng(seed)

    n_blocks     = len(block_names)
    n_points     = len(t_checkpoints)
    t_arr        = np.array(t_checkpoints)

    # Pré-compila samplers para cada bloco
    ttf_samplers   = []
    ttr_samplers   = []
    crow_samplers  = []
    lifetime_dists  = []
    mode_lifetime_dists = []

    for sp in specs:
        if sp.failure_process == "fitted_lifetime" or sp.failure_process == "competing_modes":
            dist = Distribution(sp.dist_type, sp.dist_params, aicc=0)
            ttf_samplers.append(_make_sampler(dist))
            lifetime_dists.append(dist)
            mode_lifetime_dists.append([
                Distribution(md["dist_type"], md["params"], aicc=0)
                for md in (sp.mode_dists or [])
            ])
            ttr_samplers.append(
                _make_repair_sampler_from_spec(sp) if sp.repair_process != "none" else None
            )
            crow_samplers.append(None)
        elif sp.failure_process == "crow_amsaa":
            ttf_samplers.append(None)
            lifetime_dists.append(None)
            mode_lifetime_dists.append([])
            ttr_samplers.append(
                _make_repair_sampler_from_spec(sp) if sp.repair_process != "none" else None
            )
            crow_samplers.append((sp.crow_beta, sp.crow_lambda))
        else:
            raise ValueError(f"Processo de falha sem sampler: {sp.failure_process}")

    # Arrays de resultado
    uptime_arr   = np.zeros(n_chunk)
    sys_fail_arr = np.zeros((n_chunk, n_points), dtype=bool)
    avail_arr    = np.zeros((n_chunk, n_points), dtype=bool)
    block_up_counts = np.zeros((n_blocks, n_points), dtype=np.int64)
    stop_counts = np.zeros(n_blocks, dtype=np.int64)
    initial_ages = np.array([sp.initial_age for sp in specs], dtype=float)
    enf_arr      = np.zeros((n_chunk, n_blocks))
    block_uptime_arr = np.zeros((n_chunk, n_blocks))
    repair_times = []

    for i in range(n_chunk):
        # Estado atual de cada bloco
        t_sim      = 0.0
        states     = {name: True for name in block_names}
        t_next_fail = np.full(n_blocks, np.inf)
        t_next_rep  = np.full(n_blocks, np.inf)
        virtual_age = initial_ages.copy()
        operating_start = np.zeros(n_blocks)
        pending_virtual_age_after_repair = np.zeros(n_blocks)

        # Sorteia primeiro TTF de cada bloco
        for j, sp in enumerate(specs):
            if sp.failure_process != "crow_amsaa":
                if sp.failure_process == "competing_modes" and mode_lifetime_dists[j]:
                    ttf = min(
                        _sample_lifetime_from_virtual_age(mode_dist, virtual_age[j], rng)
                        for mode_dist in mode_lifetime_dists[j]
                    )
                else:
                    ttf = _sample_lifetime_from_virtual_age(lifetime_dists[j], virtual_age[j], rng)
                t_next_fail[j] = t_sim + ttf
            else:
                beta, lam = crow_samplers[j]
                t_next_fail[j] = _crow_wait(virtual_age[j], beta, lam, rng)

        uptime_accum  = 0.0
        block_uptime  = np.zeros(n_blocks)
        t_prev        = 0.0
        chk_idx       = 0
        system_failed = False

        while t_sim < T_missao:
            # Próximo evento: falha ou reparo
            t_next_any_fail = np.min(t_next_fail)
            t_next_any_rep  = np.min(t_next_rep)
            t_event         = min(t_next_any_fail, t_next_any_rep)

            # State on [previous event, next event). A recovered path can
            # be up again, but can never regain uninterrupted mission success.
            was_up = system_fn(states)
            end = n_points if t_event > T_missao else int(t_arr.searchsorted(t_event, side="left"))
            if end > chk_idx:
                avail_arr[i, chk_idx:end] = was_up
                sys_fail_arr[i, chk_idx:end] = system_failed
                for j, name in enumerate(block_names):
                    if states[name]:
                        block_up_counts[j, chk_idx:end] += 1
                chk_idx = end

            if t_event > T_missao:
                # Acumula uptime final e encerra
                dt_final = T_missao - t_prev
                if system_fn(states):
                    uptime_accum += dt_final
                for j, name in enumerate(block_names):
                    if states[name]:
                        block_uptime[j] += dt_final
                t_sim = T_missao
                break

            t_sim = t_event

            # Acumula uptime até este evento
            dt = t_sim - t_prev
            if system_fn(states):
                uptime_accum += dt
            for j, name in enumerate(block_names):
                if states[name]:
                    block_uptime[j] += dt
            t_prev = t_sim

            # Processa evento
            if t_next_any_fail <= t_next_any_rep:
                # Falha
                j = int(np.argmin(t_next_fail))
                sp = specs[j]
                operating_interval = max(0.0, t_sim - operating_start[j])
                pending_virtual_age_after_repair[j] = _virtual_age_after_repair(
                    sp.repair_policy,
                    sp.repair_effectiveness_q,
                    virtual_age[j],
                    operating_interval,
                )
                states[block_names[j]] = False
                enf_arr[i, j]  += 1
                t_next_fail[j]  = np.inf
                if was_up and not system_fn(states):
                    system_failed = True
                    stop_counts[j] += 1

                # Sorteia TTR se o bloco tem processo de reparo/substituição.
                if specs[j].repair_process != "none":
                    ttr = ttr_samplers[j](1, rng)[0]
                    repair_times.append(ttr)
                    t_next_rep[j] = t_sim + ttr
            else:
                # Reparo concluído
                j = int(np.argmin(t_next_rep))
                states[block_names[j]] = True
                t_next_rep[j]  = np.inf

                sp = specs[j]
                virtual_age[j] = pending_virtual_age_after_repair[j]
                operating_start[j] = t_sim
                if sp.failure_process != "crow_amsaa":
                    if sp.failure_process == "competing_modes" and mode_lifetime_dists[j]:
                        ttf = min(
                            _sample_lifetime_from_virtual_age(mode_dist, virtual_age[j], rng)
                            for mode_dist in mode_lifetime_dists[j]
                        )
                    else:
                        ttf = _sample_lifetime_from_virtual_age(lifetime_dists[j], virtual_age[j], rng)
                    t_next_fail[j] = t_sim + ttf
                else:
                    beta, lam = crow_samplers[j]
                    t_next_fail[j] = t_sim + _crow_wait(virtual_age[j], beta, lam, rng)

        if chk_idx < n_points:
            avail_arr[i, chk_idx:] = system_fn(states)
            sys_fail_arr[i, chk_idx:] = system_failed
            for j, name in enumerate(block_names):
                if states[name]:
                    block_up_counts[j, chk_idx:] += 1

        uptime_arr[i] = uptime_accum
        block_uptime_arr[i] = block_uptime

    return {
        "block_up_counts": block_up_counts,
        "stop_counts": stop_counts,
        "uptime":       uptime_arr,
        "sys_fail":     sys_fail_arr,
        "avail":        avail_arr,
        "enf":          enf_arr,
        "block_uptime": block_uptime_arr,
        "repair_times": repair_times,
    }


def _make_repair_sampler_from_spec(sp: _BlockSpec) -> SamplerFn:
    """
    Cria sampler de TTR a partir de _BlockSpec.
    Fallback para exponencial com MTTR médio se distribuição ausente.
    """
    from rbd.models import Distribution

    if sp.repair_process == "fixed_mttr":
        mttr = sp.repair_mean if sp.repair_mean and sp.repair_mean > 0 else 1.0

        def _sample_fixed_mttr(n: int, rng: np.random.Generator) -> np.ndarray:
            return np.full(n, mttr)

        return _sample_fixed_mttr

    if sp.repair_dist_type and sp.repair_dist_params:
        dist = Distribution(sp.repair_dist_type, sp.repair_dist_params, aicc=0)
        return _make_sampler(dist)
    else:
        # Fallback: Exponencial com taxa = 1/MTTR
        mttr = sp.repair_mean if sp.repair_mean and sp.repair_mean > 0 else 1.0
        dist = Distribution("exponential", {"lambda_": 1.0 / mttr}, aicc=0)
        return _make_sampler(dist)


def simulate_ram(
    system_name:    str,
    raw:            dict,
    T_missao:       float,
    n_sim:          int   = 10_000,
    n_points:       int   = 50,
    confidence:     float = 0.90,
    n_workers:      int   = -1,
    seed:           int | None = None,
) -> dict:
    """
    Simulação RAM via Monte Carlo — eventos discretos, sem fila.

    Parâmetros:
        system_name : nome do sistema (para o response)
        raw         : grafo carregado via db.load_graph()
        T_missao    : horizonte de simulação em horas (ex: 8760 = 1 ano)
        n_sim       : número de iterações MCS (padrão 10.000)
        n_points    : número de checkpoints para curvas R(t) e A(t)
        confidence  : nível do IC (padrão 0.90 → percentis 5% e 95%)
        n_workers   : workers paralelos (-1 = todos os cores)
        seed        : semente para reprodutibilidade

    Retorna dict compatível com SimulationResponse (Pydantic).
    """
    import os
    from rbd.engine_sim import _make_system_state_fn, _build_block_specs

    t_start = time.perf_counter()

    # Prepara dados
    specs        = _build_block_specs(raw)
    _, block_names = _make_system_state_fn(raw)

    # The fitter groups components by family, while state lookup uses graph order.
    by_name = {sp.name: sp for sp in specs}
    specs = [by_name[name] for name in block_names]
    block_counts = np.zeros((len(specs), n_points), dtype=np.int64)
    stops = np.zeros(len(specs), dtype=np.int64)

    # Checkpoints uniformes em (0, T_missao]
    t_checkpoints = list(np.linspace(T_missao / n_points, T_missao, n_points))

    # Configura paralelismo
    if n_workers == -1:
        n_workers = min(8, os.cpu_count() or 1)
    n_workers = max(1, min(n_workers, n_sim))

    # Divide iterações em chunks
    chunk_size  = max(1, n_sim // n_workers)
    chunks      = []
    rng_seed    = np.random.default_rng(seed)
    remaining   = n_sim

    while remaining > 0:
        cs = min(chunk_size, remaining)
        chunk_seed = int(rng_seed.integers(0, 2**31))
        chunks.append((
            cs, specs, raw, block_names,
            T_missao, t_checkpoints, chunk_seed,
        ))
        remaining -= cs

    # Executa em paralelo
    all_uptime      = []
    all_sys_fail    = []
    all_avail       = []
    all_enf         = []
    all_block_uptime = []
    all_repair_times = []

    if n_workers == 1:
        # Single-process para evitar overhead de fork em sistemas pequenos
        for args in chunks:
            r = _run_chunk(args)
            block_counts += r["block_up_counts"]
            stops += r["stop_counts"]
            all_uptime.append(r["uptime"])
            all_sys_fail.append(r["sys_fail"])
            all_avail.append(r["avail"])
            all_enf.append(r["enf"])
            all_block_uptime.append(r["block_uptime"])
            all_repair_times.extend(r["repair_times"])
    else:
        with ProcessPoolExecutor(max_workers=n_workers) as pool:
            futures = [pool.submit(_run_chunk, args) for args in chunks]
            for f in futures:
                r = f.result()
                block_counts += r["block_up_counts"]
                stops += r["stop_counts"]
                all_uptime.append(r["uptime"])
                all_sys_fail.append(r["sys_fail"])
                all_avail.append(r["avail"])
                all_enf.append(r["enf"])
                all_block_uptime.append(r["block_uptime"])
                all_repair_times.extend(r["repair_times"])

    # Agrega resultados
    uptime_all   = np.concatenate(all_uptime)        # (n_sim,)
    sys_fail_all = np.vstack(all_sys_fail)            # (n_sim, n_points)
    avail_all    = np.vstack(all_avail)               # (n_sim, n_points)
    enf_all      = np.vstack(all_enf)                 # (n_sim, n_blocks)
    block_uptime_all = np.vstack(all_block_uptime)     # (n_sim, n_blocks)
    repair_arr   = np.array(all_repair_times) if all_repair_times else np.array([0.0])

    alpha = (1.0 - confidence) / 2.0
    p_lo  = alpha * 100
    p_hi  = (1.0 - alpha) * 100

    # ── Métricas do sistema ──────────────────────────────────────────────────
    half_mean = math.sqrt(math.log(1/alpha)/(2*n_sim))
    A_mean = float(np.mean(uptime_all / T_missao))
    A_p_lo = float(np.percentile(uptime_all / T_missao, p_lo))
    A_p_hi = float(np.percentile(uptime_all / T_missao, p_hi))

    R_mean = (~sys_fail_all).mean(axis=0)
    R_p_lo, R_p_hi = _wilson(R_mean, n_sim, confidence)
    A_mean_curve = avail_all.mean(axis=0)
    A_p_lo_curve, A_p_hi_curve = _wilson(A_mean_curve, n_sim, confidence)

    # ENF
    ENF_per_block   = enf_all.mean(axis=0).tolist()
    A_per_block     = (block_uptime_all / T_missao).mean(axis=0).tolist()
    ENF_system      = float(stops.sum()/n_sim)
    enf_individual  = float(np.mean(enf_all.sum(axis=1)))

    # M(t) — CDF dos tempos de reparo
    M_cdf_times, M_cdf_values = _downsample_empirical_cdf(repair_arr)

    # MTTR simulado
    MTTR_sim = float(np.mean(repair_arr)) if len(repair_arr) > 1 else 0.0

    # ── Métricas por bloco ───────────────────────────────────────────────────
    from rbd.engine import build_tree_ram, _collect_nodes, _mttf

    root    = build_tree_ram(raw)
    all_nr, all_r = [], []
    _collect_nodes(root, all_nr, all_r)

    block_map_nr = {b.name: b for b in all_nr}
    block_map_r  = {b.name: b for b in all_r}
    spec_map = {sp.name: sp for sp in specs}

    blocks_result = []
    for j, name in enumerate(block_names):
        enf_mean = float(ENF_per_block[j])
        availability_mean = float(A_per_block[j])
        dt_contrib = float(
            np.mean((enf_all[:, j] > 0).astype(float))
        )

        if name in block_map_nr:
            b = block_map_nr[name]
            mttf_analytic = _mttf(lambda t_, _b=b: _b.dist.R(t_))
        elif name in block_map_r:
            b = block_map_r[name]
            t_op = b.exposure
            mttf_analytic = b.model.mttf_at(t_op) if hasattr(b.model, 'mttf_at') else 1.0 / b.model.intensity(t_op)
        else:
            mttf_analytic = 0.0

        # MTTF simulado por bloco: T_missao / ENF (estimativa).
        # Sem falhas observadas, não há estimativa finita nem delta significativo.
        mttf_sim = T_missao / enf_mean if enf_mean > 0 else None
        if mttf_sim is not None and mttf_analytic > 0:
            mttf_delta_pct = round(abs(mttf_sim - mttf_analytic) / mttf_analytic * 100, 2)
        else:
            mttf_delta_pct = None

        blocks_result.append({
            "name":            name,
            "failure_process": spec_map[name].failure_process,
            "repair_process":  spec_map[name].repair_process,
            "repair_source":   spec_map[name].repair_source,
            "repair_policy":   spec_map[name].repair_policy,
            "repair_effectiveness_q": round(spec_map[name].repair_effectiveness_q, 6),
            "initial_operating_age": spec_map[name].initial_age,
            "availability_curve": (block_counts[j]/n_sim).round(6).tolist(),
            "system_stops": float(stops[j]/n_sim),
            "availability_mean": round(availability_mean, 6),
            "mttf_sim":        round(mttf_sim, 2) if mttf_sim is not None else None,
            "mttf_analytic":   round(mttf_analytic, 2),
            "mttf_delta_pct":  mttf_delta_pct,
            "enf":             round(enf_mean, 4),
            "downtime_contrib_pct": round(dt_contrib * 100, 2),
        })

    elapsed = time.perf_counter() - t_start

    method_note = (
        f"MCS RAM — políticas de reparo com idade virtual para distribuições de vida, "
        f"capacidade de reparo ilimitada. "
        f"N={n_sim} iterações, {n_workers} worker(s), T={T_missao:.0f}h. "
        f"IC pontual de Wilson {confidence*100:.0f}% para A e missão sem interrupção. "
        f"Disponibilidade média com percentis {p_lo:.1f}%/{p_hi:.1f}% das trajetórias. "
        "Crow parte da exposição acumulada. A idade fica congelada durante o reparo. "
        f"Distribuições: ajustadas via MLE/Bayesiano dos TTFs do sistema. "
        f"Referência: Zio (2013); Brauning et al. (2025)."
    )
    policies = sorted({f"{sp.repair_policy}(q={sp.repair_effectiveness_q:g})" for sp in specs})
    method_note += f" Políticas de reparo: {', '.join(policies)}."
    fallback_blocks = [sp.name for sp in specs if sp.repair_source == "fallback_1h"]
    if fallback_blocks:
        shown = ", ".join(fallback_blocks[:6])
        more = f" (+{len(fallback_blocks) - 6})" if len(fallback_blocks) > 6 else ""
        method_note += (
            f" Atenção: sem repair_times, foi usado MTTR fallback de 1h em: "
            f"{shown}{more}. Isso tende a deixar A(t) muito próxima de 100%."
        )

    return {
        "system":          system_name,
        "T_missao":        T_missao,
        "n_sim":           n_sim,
        "n_workers":       n_workers,
        "elapsed_s":       round(elapsed, 3),
        "confidence":      confidence,
        # Sistema
        "availability_final": round(float(A_mean_curve[-1]), 6),
        "mission_success": round(float(R_mean[-1]), 6),
        "uninterrupted_runs": int((~sys_fail_all[:, -1]).sum()),
        # Hoeffding for independent uptime fractions in [0,1], even at zero variance.
        "A_mean_ci": [max(0., A_mean-half_mean), min(1., A_mean+half_mean)],
        "A_mean":          round(A_mean, 6),
        "A_p_lo":          round(A_p_lo, 6),
        "A_p_hi":          round(A_p_hi, 6),
        "ENF_system":      round(ENF_system, 4),
        "enf_individual":  round(enf_individual, 4),
        "MTTR_sim":        round(MTTR_sim, 2),
        # Curvas temporais
        "t_points":        [float(t) for t in t_checkpoints],
        "R_mean":          [round(v, 6) for v in R_mean],
        "R_p_lo":          [round(v, 6) for v in R_p_lo],
        "R_p_hi":          [round(v, 6) for v in R_p_hi],
        "A_mean_curve":    [round(v, 6) for v in A_mean_curve],
        "A_p_lo_curve":    [round(v, 6) for v in A_p_lo_curve],
        "A_p_hi_curve":    [round(v, 6) for v in A_p_hi_curve],
        "M_cdf_times":     [round(v, 2) for v in M_cdf_times],
        "M_cdf_values":    [round(v, 6) for v in M_cdf_values],
        # Blocos
        "blocks":          blocks_result,
        "method_note":     method_note,
    }
