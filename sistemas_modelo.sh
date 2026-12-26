#!/usr/bin/env bash
# =============================================================================
# sistemas_modelo.sh
# Sistemas didáticos que demonstram cada funcionalidade da CLI rbd.
#
# Uso:
#   bash sistemas_modelo.sh                        # cria todos os sistemas
#   bash sistemas_modelo.sh --grupo system         # só um grupo
#   bash sistemas_modelo.sh --grupo block,gate     # múltiplos grupos
#   bash sistemas_modelo.sh --limpar               # deleta todos
#
# Pré-requisito: rbd instalado e API rodando.
# =============================================================================

set -euo pipefail

SEP="═══════════════════════════════════════════════════════════════════"
SUBSEP="───────────────────────────────────────────────────────────────"

# ── Parâmetros ────────────────────────────────────────────────────────────────
GRUPOS="todos"
LIMPAR=false

for arg in "$@"; do
    case "$arg" in
        --limpar) LIMPAR=true ;;
        --grupo=*) GRUPOS="${arg#*=}" ;;
        --grupo) shift; GRUPOS="$1" ;;
    esac
done

# ── Utilitário de limpeza ─────────────────────────────────────────────────────
SISTEMAS_CRIADOS=()

_limpar() {
    echo ""
    echo "$SEP"
    echo " Limpando todos os sistemas modelo..."
    echo "$SEP"
    for s in "${SISTEMAS_CRIADOS[@]}"; do
        rbd system delete "$s" 2>/dev/null && echo "  ✓ $s removido" || echo "  — $s não existe"
    done
    echo ""
    exit 0
}

$LIMPAR && _limpar

_encerra() {
    echo ""
    echo "$SEP"
    echo " Sistemas modelo criados:"
    for s in "${SISTEMAS_CRIADOS[@]}"; do
        echo "   • $s"
    done
    echo ""
    echo " Para remover: bash sistemas_modelo.sh --limpar"
    echo "$SEP"
}

# ── 1. SYSTEM — CRUD básico de sistemas ───────────────────────────────────────
# Comandos: system create, system list, system delete
# Modelo: sistema mínimo para demonstrar o ciclo de vida de um sistema.
demo_system() {
    local G="DEMO_System"
    echo ""
    echo "$SEP"
    echo " GRUPO: system — CRUD de sistemas"
    echo " Sistema: $G"
    echo "$SEP"

    rbd system create "$G"
    echo "  ✓ system create: $G"

    echo ""
    echo "$SUBSEP"
    echo " rbd system list"
    echo "$SUBSEP"
    rbd system list

    echo ""
    echo "$SUBSEP"
    echo " rbd system delete (arquiva)"
    echo "$SUBSEP"
    rbd system delete "$G" <<< "y"
    echo "  ✓ system delete: arquivado com preservação de dados"

    echo ""
    echo "→ Use: rbd system list para ver sistemas ativos"
    echo "→ Use: rbd system create <nome>  para criar novo"
    echo "→ Use: rbd system delete <nome>  para arquivar"

    echo ""
    echo "✓ Grupo system concluído."
}

# ── 2. BLOCK — Componente não reparável ───────────────────────────────────────
# Comandos: block add, block list, block append-ttf, block history, block connect
# Modelo: rolamento em série com fitting Weibull, calc, summary, criteria.
demo_block() {
    local G="DEMO_Block"
    SISTEMAS_CRIADOS+=("$G")
    echo ""
    echo "$SEP"
    echo " GRUPO: block — Componente não reparável"
    echo " Sistema: $G"
    echo "$SEP"

    echo ""
    echo "[criar]"
    rbd system create "$G"
    rbd gate add "G_ROOT" -s "$G" --type series
    rbd gate connect "G_ROOT" -s "$G" --to "$G" --target-type system

    echo ""
    echo "[block add] Rolamento com 8 TTFs — fitting Weibull/Lognormal"
    rbd block add "Rolamento" -s "$G" \
        --ttf 12500,9800,14200,11000,13600,10500,15000,11800 \
        --feasibility 0.30 \
        --r-max 0.99 \
        --custo-pmm 450
    rbd block connect "Rolamento" -s "$G" --gate "G_ROOT"

    echo ""
    echo "[block list]"
    rbd block list -s "$G"

    echo ""
    echo "[block append-ttf] Adicionando mais 2 TTFs"
    rbd block append-ttf "Rolamento" -s "$G" --ttf 13500,14200

    echo ""
    echo "[calc] Cálculo em t=8760h (1 ano)"
    rbd calc "$G" --t 8760 --bx 10 --curve 4380,8760,13140,17520

    echo ""
    echo "[summary]"
    rbd summary "$G" --t 8760

    echo ""
    echo "[criteria]"
    rbd criteria "$G" --t 8760 --bx 10

    echo ""
    echo "[block history]"
    rbd block history "Rolamento" -s "$G"

    echo ""
    echo "→ block add: cria bloco com TTFs e parâmetros"
    echo "→ block list: lista blocos do sistema"
    echo "→ block append-ttf: adiciona TTFs ao histórico"
    echo "→ block history: mostra snapshots temporais"
    echo "→ calc / summary / criteria: análise de confiabilidade"

    echo ""
    echo "✓ Grupo block concluído."
}

# ── 3. BLOCK REPARÁVEL — Crow-AMSAA e políticas de reparo ─────────────────────
# Comandos: block add --repairable, repair-policy, simulate
# Modelo: motor com TBFs decrescentes (deterioração β>1).
demo_block_repair() {
    local G="DEMO_Block_Reparavel"
    SISTEMAS_CRIADOS+=("$G")
    echo ""
    echo "$SEP"
    echo " GRUPO: block reparável — Crow-AMSAA + políticas de reparo"
    echo " Sistema: $G"
    echo "$SEP"

    echo ""
    echo "[criar]"
    rbd system create "$G"
    rbd gate add "G_ROOT" -s "$G" --type series
    rbd gate connect "G_ROOT" -s "$G" --to "$G" --target-type system

    echo ""
    echo "[block add --repairable] Motor com TBFs decrescentes"
    echo "  TBFs: 3200→1200h indicam deterioração (β>1 esperado)"
    echo "  repair_times: tempos de reparo reais"
    echo "  <<< \"Y\" responde \"sim\" ao aviso de semântica TBF"
    rbd block add "Motor_15kW" -s "$G" \
        --ttf 3200,2800,2400,2100,1800,1500,1200 \
        --repair-times 24,18,32,20,28,16,36 \
        --repairable \
        --feasibility 0.55 \
        --custo-pmm 12000 <<< "Y"
    rbd block connect "Motor_15kW" -s "$G" --gate "G_ROOT"

    echo ""
    echo "[calc] Crow-AMSAA: β e tendência"
    rbd calc "$G" --t 15000

    echo ""
    echo "[criteria] Disponibilidade e intensidade"
    rbd criteria "$G" --t 15000

    echo ""
    echo "→ Bloco reparável usa Crow-AMSAA (NHPP Power Law)"
    echo "→ β < 1 = melhoria, β ~ 1 = estável, β > 1 = deterioração"
    echo "→ repair-policy: perfect_repair | minimal_repair | imperfect_kijima_i | imperfect_kijima_ii"
    echo "→ repair-effectiveness-q: 0=perfeito, 1=mínimo, 0<q<1=Kijima"

    echo ""
    echo "✓ Grupo block reparável concluído."
}

# ── 4. FAILURE MODES — Modos de falha competitivos ────────────────────────────
# Comandos: mode-add, mode-list, mode-append, mode-delete
# Modelo: selo mecânico com 2 modos de falha concorrentes + censura.
demo_failure_modes() {
    local G="DEMO_FailureModes"
    SISTEMAS_CRIADOS+=("$G")
    echo ""
    echo "$SEP"
    echo " GRUPO: failure modes — Modos de falha competitivos"
    echo " Sistema: $G"
    echo "$SEP"

    echo ""
    echo "[criar]"
    rbd system create "$G"
    rbd gate add "G_ROOT" -s "$G" --type series
    rbd gate connect "G_ROOT" -s "$G" --to "$G" --target-type system

    echo ""
    echo "[block add] Selo mecânico sem TTF direto (modos definirão)"
    rbd block add "Selo_Mecanico" -s "$G" \
        --feasibility 0.60 \
        --r-max 0.99 \
        --custo-pmm 18500
    rbd block connect "Selo_Mecanico" -s "$G" --gate "G_ROOT"

    echo ""
    echo "[mode-add] Desgaste da face — TTF + censura"
    rbd block mode-add "Selo_Mecanico" -s "$G" \
        --name "Desgaste_Face" \
        --ttf 4200,3800,5100,4600,3900 \
        --suspended 6200,7000

    echo ""
    echo "[mode-add] Falha da mola — segundo modo concorrente"
    rbd block mode-add "Selo_Mecanico" -s "$G" \
        --name "Falha_Mola" \
        --ttf 8500,9200,7800,10100 \
        --suspended 11000

    echo ""
    echo "[mode-list]"
    rbd block mode-list "Selo_Mecanico" -s "$G"

    echo ""
    echo "[calc] R(t) com riscos competitivos"
    rbd calc "$G" --t 4000 --bx 10 --curve 2000,4000,6000,8000

    echo ""
    echo "[summary] Cada modo aparece na hierarquia"
    rbd summary "$G" --t 4000

    echo ""
    echo "[mode-append] Adiciona mais 1 TTF ao modo Desgaste_Face"
    rbd block mode-append "Selo_Mecanico" -s "$G" \
        --name "Desgaste_Face" --ttf 3650

    echo ""
    echo "→ mode-add: adiciona modo de falha a um bloco"
    echo "→ mode-append: acrescenta TTFs ao histórico do modo"
    echo "→ mode-list: lista modos com TTFs e censura"
    echo "→ mode-delete: remove um modo de falha"
    echo "→ O menor TTF sorteado entre os modos define a falha do bloco"

    echo ""
    echo "✓ Grupo failure modes concluído."
}

# ── 5. GATES — Topologia: série, paralelo, k-out-of-n ─────────────────────────
# Comandos: gate add, gate list, gate connect (gate-to-gate, gate-to-system)
# Modelo: sistema com redundância paralela + 2-out-of-4.
demo_gates() {
    local G="DEMO_Gates"
    SISTEMAS_CRIADOS+=("$G")
    echo ""
    echo "$SEP"
    echo " GRUPO: gates — Série, Paralelo, k-out-of-n"
    echo " Topologia: Fonte → (BombaA ∥ BombaB) → 2-out-of-4 sensores"
    echo " Sistema: $G"
    echo "$SEP"

    echo ""
    echo "[criar]"
    rbd system create "$G"

    echo ""
    echo "[gate add] Três gates: série raiz, paralelo bombas, koon sensores"
    rbd gate add "G_ROOT" -s "$G" --type series
    rbd gate add "G_BOMBAS" -s "$G" --type parallel
    rbd gate add "G_SENSORES" -s "$G" --type koon --k 2

    echo ""
    echo "[gate connect] Hierarquia: G_BOMBAS + G_SENSORES → G_ROOT"
    rbd gate connect "G_BOMBAS" -s "$G" --to "G_ROOT" --target-type gate
    rbd gate connect "G_SENSORES" -s "$G" --to "G_ROOT" --target-type gate
    rbd gate connect "G_ROOT" -s "$G" --to "$G" --target-type system

    echo ""
    echo "[gate list]"
    rbd gate list -s "$G"

    echo ""
    echo "[block add] Fonte única em série"
    rbd block add "Fonte" -s "$G" \
        --ttf 14000,15500,13200,14800,16000 \
        --feasibility 0.25 --r-max 0.995 --custo-pmm 5200
    rbd block connect "Fonte" -s "$G" --gate "G_ROOT"

    echo ""
    echo "[block add] Bombas em paralelo (redundância ativa)"
    rbd block add "Bomba_A" -s "$G" \
        --ttf 4200,3800,5100,4600,3900 \
        --feasibility 0.55 --r-max 0.99 --custo-pmm 9500
    rbd block connect "Bomba_A" -s "$G" --gate "G_BOMBAS"

    rbd block add "Bomba_B" -s "$G" \
        --ttf 5500,6200,4900,5800,6500 \
        --feasibility 0.55 --r-max 0.99 --custo-pmm 9500
    rbd block connect "Bomba_B" -s "$G" --gate "G_BOMBAS"

    echo ""
    echo "[block add] Sensores 2-out-of-4"
    for i in 1 2 3 4; do
        rbd block add "Sensor_$i" -s "$G" \
            --ttf $((RANDOM % 3000 + 7000)),$((RANDOM % 3000 + 8000)) \
            --feasibility 0.35 --r-max 0.99 --custo-pmm 1200
        rbd block connect "Sensor_$i" -s "$G" --gate "G_SENSORES"
    done

    echo ""
    echo "[calc] R(t) com topologia mista (série + paralelo + koon)"
    rbd calc "$G" --t 8760 --bx 10

    echo ""
    echo "[summary] Hierarquia completa exibida"
    rbd summary "$G" --t 8760

    echo ""
    echo "→ gate add --type series|parallel|koon [--k N]"
    echo "→ gate connect --to destino --target-type gate|system"
    echo "→ series: todos devem funcionar"
    echo "→ parallel: ao menos 1 funciona (redundância OR)"
    echo "→ koon --k N: ao menos N de M devem funcionar"

    echo ""
    echo "✓ Grupo gates concluído."
}

# ── 6. ARINC — Alocação ARINC e ARINC-IC ──────────────────────────────────────
# Comandos: arinc, arinc-ic
# Modelo: Compressor com 5 componentes em série — mesmo do arinc_sample.sh.
demo_arinc() {
    local G="DEMO_ARINC"
    SISTEMAS_CRIADOS+=("$G")
    echo ""
    echo "$SEP"
    echo " GRUPO: ARINC — Alocação clássica e ARINC-IC"
    echo " Sistema: $G (5 componentes em série)"
    echo "$SEP"

    echo ""
    echo "[criar]"
    rbd system create "$G"
    rbd gate add "G_ROOT" -s "$G" --type series
    rbd gate connect "G_ROOT" -s "$G" --to "$G" --target-type system

    echo ""
    echo "[block add] 5 blocos com MTTFs diferentes"
    declare -A BLOCOS=(
        ["Selo_Mecanico"]="4200,3800,5100,4600,3900,4400,5200,3700:0.60:18500"
        ["Valvula_Descarga"]="6100,5800,6700,5500,6300,7100,5900,6500:0.50:9200"
        ["Mancal_Radial"]="8500,9200,7800,10100,8800,9500,7600,9800:0.40:12000"
        ["Motor_Eletrico"]="15000,17500,14200,16800,18000,15500,16200:0.30:45000"
        ["Instrumentacao"]="22000,25000,19500,23000,28000,21000:0.20:6800"
    )
    for bloco in "${!BLOCOS[@]}"; do
        IFS=':' read -r ttf feas custo <<< "${BLOCOS[$bloco]}"
        rbd block add "$bloco" -s "$G" \
            --ttf "$ttf" --feasibility "$feas" --r-max 0.99 --custo-pmm "$custo"
        rbd block connect "$bloco" -s "$G" --gate "G_ROOT"
    done

    echo ""
    echo "[calc] Métricas base para ARINC"
    rbd calc "$G" --t 4000 --bx 10

    echo ""
    echo "[arinc] MTBF alvo do sistema = 2.000h"
    echo "  W_i = λ_hist_i / Σλ  →  λ_target_i = W_i × λ_system"
    echo "  gap = MTBF_target - MTBF_current  (>0 = precisa melhorar)"
    rbd arinc "$G" --t 4000 --mtbf-target 2000

    echo ""
    echo "[arinc-ic] Com Criticality Importance e Feasibility"
    echo "  W_i = CI_i × (1 - f_i)  (exclui blocos com feasibility > f_max)"
    echo "  f_max padrão = 0.75"
    rbd arinc-ic "$G" --t 4000 --mtbf-target 2000

    echo ""
    echo "→ arinc: alocação proporcional às taxas históricas"
    echo "→ arinc-ic: pondera por CI e feasibility"
    echo "→ gap > 0: revisar periodicidade PM; gap < 0: pode relaxar"
    echo "→ blocos com feasibility > f_max são excluídos (inviáveis)"

    echo ""
    echo "✓ Grupo ARINC concluído."
}

# ── 7. OPTIMIZE — Alocação otimizada ──────────────────────────────────────────
# Comandos: optimize
# Modelo: mesmo compressor, com target de R(t).
demo_optimize() {
    local G="DEMO_Optimize"
    SISTEMAS_CRIADOS+=("$G")
    echo ""
    echo "$SEP"
    echo " GRUPO: optimize — Alocação otimizada de confiabilidade"
    echo " Sistema: $G"
    echo "$SEP"

    echo ""
    echo "[criar] Reaproveita dados do compressor ARINC"
    rbd system create "$G"
    rbd gate add "G_ROOT" -s "$G" --type series
    rbd gate connect "G_ROOT" -s "$G" --to "$G" --target-type system

    for bloco in Selo Valvula Mancal Motor Instrumentacao; do
        rbd block add "$bloco" -s "$G" \
            --ttf $((RANDOM % 5000 + 3000)),$((RANDOM % 5000 + 4000)) \
            --feasibility 0.$(($(shuf -i 2-6 -n1)))0 \
            --r-max 0.99 --custo-pmm $((RANDOM % 40000 + 5000))
        rbd block connect "$bloco" -s "$G" --gate "G_ROOT"
    done

    echo ""
    echo "[calc] Estado atual"
    rbd calc "$G" --t 4000

    echo ""
    echo "[optimize] Meta: R_sistema = 0.95 em t=4000h"
    echo "  Aloca ganhos de R(t) por bloco minimizando custo"
    echo "  Respeita feasibility (custo maior se difícil de melhorar)"
    rbd optimize "$G" --t 4000 --target 0.95

    echo ""
    echo "→ optimize: distribui R_target entre blocos via SLSQP"
    echo "→ R_current < R_target → gap positivo exige melhoria"
    echo "→ Custo = f(feasibility, ΔR): mais caro se inviável"
    echo "→ feasible=false se R_target > R_max_sistema"

    echo ""
    echo "✓ Grupo optimize concluído."
}

# ── 8. BOCPD — Detecção de mudança de regime ──────────────────────────────────
# Comandos: bocpd
# Modelo: componente reparável com múltiplos snapshots históricos.
demo_bocpd() {
    local G="DEMO_BOCPD"
    SISTEMAS_CRIADOS+=("$G")
    echo ""
    echo "$SEP"
    echo " GRUPO: BOCPD — Bayesian Online Changepoint Detection"
    echo " Sistema: $G"
    echo "$SEP"

    echo ""
    echo "[criar]"
    rbd system create "$G"
    rbd gate add "G_ROOT" -s "$G" --type series
    rbd gate connect "G_ROOT" -s "$G" --to "$G" --target-type system

    echo ""
    echo "[block add] Componente reparável com TBFs decrescentes"
    rbd block add "Compressor" -s "$G" \
        --ttf 5000,4700,4300,3900,3500,3100,2700,2400,2100,1800 \
        --repair-times 8,10,9,11,10,12,9,10,11,10 \
        --repairable <<< "Y"
    rbd block connect "Compressor" -s "$G" --gate "G_ROOT"

    echo ""
    echo "[calc × 5] Gerando histórico de snapshots para BOCPD"
    for t in 2000 4000 6000 8000 10000; do
        rbd calc "$G" --t "$t"
    done

    echo ""
    echo "[bocpd] Detecta mudanças em criticality_importance"
    rbd bocpd "$G" --block "Compressor" --metric criticality_importance --lambda 3

    echo ""
    echo "→ bocpd: detecta mudanças de regime na série temporal"
    echo "→ --metric: criticality_importance | birnbaum_importance | R_componente | mttf | beta_crow | ttf"
    echo "→ --lambda: hazard rate — expectativa de duração do run (em nº obs)"
    echo "→ Requer ≥3 snapshots (calc em múltiplos t)"

    echo ""
    echo "✓ Grupo BOCPD concluído."
}

# ── 9. IMPORTANCE CURVE — IB(t) e CI(t) ao longo do tempo ─────────────────────
# Comandos: importance-curve
# Modelo: sistema série com 3 blocos — mostra evolução da criticidade.
demo_importance_curve() {
    local G="DEMO_ImportCurve"
    SISTEMAS_CRIADOS+=("$G")
    echo ""
    echo "$SEP"
    echo " GRUPO: importance-curve — IB(t) e CI(t) dinâmicos"
    echo " Sistema: $G"
    echo "$SEP"

    echo ""
    echo "[criar]"
    rbd system create "$G"
    rbd gate add "G_ROOT" -s "$G" --type series
    rbd gate connect "G_ROOT" -s "$G" --to "$G" --target-type system

    echo ""
    echo "[block add] 3 blocos com MTTFs diferentes"
    rbd block add "Componente_Critico" -s "$G" \
        --ttf 5000,4500,5500,4800,5200 \
        --feasibility 0.60 --r-max 0.99 --custo-pmm 25000
    rbd block connect "Componente_Critico" -s "$G" --gate "G_ROOT"

    rbd block add "Componente_Medio" -s "$G" \
        --ttf 12000,11000,13000,11500,12500 \
        --feasibility 0.40 --r-max 0.99 --custo-pmm 12000
    rbd block connect "Componente_Medio" -s "$G" --gate "G_ROOT"

    rbd block add "Componente_Robusto" -s "$G" \
        --ttf 30000,28000,32000,29000,31000 \
        --feasibility 0.20 --r-max 0.99 --custo-pmm 5000
    rbd block connect "Componente_Robusto" -s "$G" --gate "G_ROOT"

    echo ""
    echo "[importance-curve] 30 pontos ao longo da vida útil"
    rbd importance-curve "$G" --n-points 30

    echo ""
    echo "→ importance-curve: mostra IB(t) e CI(t) em múltiplos t"
    echo "→ CI alto = componente mais crítico para o sistema"
    echo "→ IB captura sensibilidade estrutural (topologia)"
    echo "→ Útil para priorizar ações PM ao longo do ciclo de vida"

    echo ""
    echo "✓ Grupo importance-curve concluído."
}

# ── 10. SIMULATE — Simulação RAM Monte Carlo ──────────────────────────────────
# Comandos: simulate
# Modelo: 2 componentes reparáveis em paralelo.
demo_simulate() {
    local G="DEMO_Simulate"
    SISTEMAS_CRIADOS+=("$G")
    echo ""
    echo "$SEP"
    echo " GRUPO: simulate — Simulação RAM Monte Carlo"
    echo " Sistema: $G (2 geradores em paralelo)"
    echo "$SEP"

    echo ""
    echo "[criar]"
    rbd system create "$G"
    rbd gate add "G_ROOT" -s "$G" --type parallel
    rbd gate connect "G_ROOT" -s "$G" --to "$G" --target-type system

    echo ""
    echo "[block add] Geradores reparáveis"
    rbd block add "Gerador_A" -s "$G" \
        --ttf 3600,3400,3200,3000,2800,2600 \
        --repair-times 10,12,9,14,11,13 \
        --repairable <<< "Y"
    rbd block connect "Gerador_A" -s "$G" --gate "G_ROOT"

    rbd block add "Gerador_B" -s "$G" \
        --ttf 4200,4500,4100,4700,4300,4900 \
        --repair-times 8,10,9,11,10,12 \
        --repairable <<< "Y"
    rbd block connect "Gerador_B" -s "$G" --gate "G_ROOT"

    echo ""
    echo "[simulate] T=8760h (1 ano), N=5.000 simulações"
    echo "  Retorna: A_mean, IC 90%, ENF, MTTF_sim vs MTTF_analítico"
    rbd simulate "$G" --T 8760 --n-sim 5000 --n-points 12 --seed 42

    echo ""
    echo "→ simulate: Monte Carlo com TTF/TTR amostrados das distribuições"
    echo "→ --T: horizonte de simulação (horas)"
    echo "→ --n-sim: número de iterações (100-100.000)"
    echo "→ --seed: semente para reprodutibilidade"
    echo "→ A_mean: disponibilidade média com IC"
    echo "→ ENF: número esperado de falhas por bloco"

    echo ""
    echo "✓ Grupo simulate concluído."
}

# ── 11. REPORT — Relatório PDF ────────────────────────────────────────────────
# Comandos: report
# Modelo: sistema simples que gera relatório completo.
demo_report() {
    local G="DEMO_Report"
    SISTEMAS_CRIADOS+=("$G")
    echo ""
    echo "$SEP"
    echo " GRUPO: report — Relatório PDF"
    echo " Sistema: $G"
    echo "$SEP"

    echo ""
    echo "[criar]"
    rbd system create "$G"
    rbd gate add "G_ROOT" -s "$G" --type series
    rbd gate connect "G_ROOT" -s "$G" --to "$G" --target-type system

    rbd block add "Bomba" -s "$G" \
        --ttf 5200,4800,4400,4100,3800,3500 \
        --repair-times 8,12,10,6,14,9 \
        --repairable <<< "Y"
    rbd block connect "Bomba" -s "$G" --gate "G_ROOT"

    rbd block add "Motor" -s "$G" \
        --ttf 7200,7800,8400,8900,9500,10200 \
        --repair-times 18,24,20,16,28,22 \
        --repairable <<< "Y"
    rbd block connect "Motor" -s "$G" --gate "G_ROOT"

    echo ""
    echo "[calc] Pré-requisito para o relatório"
    rbd calc "$G" --t 8760

    echo ""
    echo "[report] Gera PDF com diagrama, métricas, ARINC e simulação"
    echo "  Arquivo salvo: ${G}_t8760.pdf"
    rbd report "$G" --t 8760 --mtbf-target 10000 --n-sim 2000 \
        --analyst "Seu Nome" --company "Sua Empresa"

    echo ""
    echo "→ report: relatório completo em PDF"
    echo "→ Inclui: capa, diagrama RBD, métricas, ARINC-IC, RAM"
    echo "→ --mtbf-target: opcional — inclui seção ARINC-IC"
    echo "→ --n-sim: opcional — inclui simulação RAM"

    echo ""
    echo "✓ Grupo report concluído."
}

# ── 12. COST & FEASIBILITY — Atualização de custo e factibilidade ─────────────
# Comandos: block update-cost, block update-feasibility
# Modelo: componente único demonstrando update de parâmetros econômicos.
demo_cost_feasibility() {
    local G="DEMO_Custos"
    SISTEMAS_CRIADOS+=("$G")
    echo ""
    echo "$SEP"
    echo " GRUPO: cost & feasibility — Custos e factibilidade"
    echo " Sistema: $G"
    echo "$SEP"

    echo ""
    echo "[criar]"
    rbd system create "$G"
    rbd gate add "G_ROOT" -s "$G" --type series
    rbd gate connect "G_ROOT" -s "$G" --to "$G" --target-type system

    rbd block add "Bomba_CB100" -s "$G" \
        --ttf 5200,4800,4400,4100,3800,3500 \
        --repair-times 8,12,10,6,14,9 \
        --repairable \
        --feasibility 0.50 \
        --custo-pmm 8500 <<< "Y"
    rbd block connect "Bomba_CB100" -s "$G" --gate "G_ROOT"

    echo ""
    echo "[update-cost] Atualiza custo PMM e código BOM"
    echo "  Antes: custo_pmm=8500, sem codigo_bom"
    rbd block update-cost "Bomba_CB100" -s "$G" \
        --custo-pmm 9200 --codigo-bom "BOM-CB100-22"

    echo ""
    echo "[update-feasibility] Atualiza factibilidade"
    echo "  A factibilidade reflete dificuldade de melhoria:"
    echo "    0.00 = trivial, 0.50 = moderado, 0.95 = quase inviável"
    echo "  Afeta ARINC-IC (exclui se > f_max) e optimize (custo)"
    rbd block update-feasibility "Bomba_CB100" -s "$G" --value 0.35

    echo ""
    echo "[calc] Recalcula — custo_falha_esperado = F(t) × custo_pmm"
    rbd calc "$G" --t 8760

    echo ""
    echo "→ update-cost: atualiza custo_pmm e codigo_bom"
    echo "→ update-feasibility: ajusta factibilidade (0 a <1)"
    echo "→ Sem --value: inicia questionário interativo de ancoragem"
    echo "→ Feasibility alto → bloco excluído do ARINC-IC (f_max=0.75)"
    echo "→ Feasibility alto → custo de melhoria maior no optimize"

    echo ""
    echo "✓ Grupo cost & feasibility concluído."
}

# ── 13. COMPLETO — Sistema integrado com todos os conceitos ───────────────────
# Modelo: sistema realista que une série, paralelo, koon, reparáveis e modos.
demo_completo() {
    local G="DEMO_Completo"
    SISTEMAS_CRIADOS+=("$G")
    echo ""
    echo "$SEP"
    echo " GRUPO: completo — Sistema integrado (todos os conceitos)"
    echo " Topologia: (Fonte_AC ∥ NoBreak) → Motor → (Selo ∥ Backup)"
    echo "   → 2-out-of-3 Sensores → Controlador"
    echo " Sistema: $G"
    echo "$SEP"

    echo ""
    echo "[criar]"
    rbd system create "$G"

    # Gates
    rbd gate add "G_ROOT" -s "$G" --type series
    rbd gate add "G_ENERGIA" -s "$G" --type parallel
    rbd gate add "G_SELOS" -s "$G" --type parallel
    rbd gate add "G_SENSORES" -s "$G" --type koon --k 2

    rbd gate connect "G_ENERGIA" -s "$G" --to "G_ROOT" --target-type gate
    rbd gate connect "G_SELOS" -s "$G" --to "G_ROOT" --target-type gate
    rbd gate connect "G_SENSORES" -s "$G" --to "G_ROOT" --target-type gate
    rbd gate connect "G_ROOT" -s "$G" --to "$G" --target-type system

    # Energia (paralelo)
    rbd block add "Fonte_AC" -s "$G" \
        --ttf 18000,21000,19500,22500,24000 \
        --feasibility 0.30 --r-max 0.995 --custo-pmm 15000
    rbd block connect "Fonte_AC" -s "$G" --gate "G_ENERGIA"

    rbd block add "NoBreak" -s "$G" \
        --ttf 12000,13500,11800,14200,12600 \
        --feasibility 0.45 --r-max 0.990 --custo-pmm 28000
    rbd block connect "NoBreak" -s "$G" --gate "G_ENERGIA"

    # Motor em série (reparável)
    rbd block add "Motor" -s "$G" \
        --ttf 3200,2800,2400,2100,1800 \
        --repair-times 24,18,32,20,28 \
        --repairable <<< "Y"
    rbd block connect "Motor" -s "$G" --gate "G_ROOT"

    # Selos (paralelo)
    rbd block add "Selo_Principal" -s "$G" \
        --ttf 4200,3800,5100,4600,3900 \
        --feasibility 0.55 --r-max 0.99 --custo-pmm 8500
    rbd block connect "Selo_Principal" -s "$G" --gate "G_SELOS"

    rbd block add "Selo_Backup" -s "$G" \
        --ttf 5500,6200,4900,5800,6500 \
        --feasibility 0.50 --r-max 0.99 --custo-pmm 9200
    rbd block connect "Selo_Backup" -s "$G" --gate "G_SELOS"

    # Sensores 2-out-of-3 com modos de falha
    for i in 1 2 3; do
        rbd block add "Sensor_$i" -s "$G" \
            --ttf $((RANDOM % 2000 + 8000)),$((RANDOM % 2000 + 9000)) \
            --feasibility 0.35 --r-max 0.99 --custo-pmm 1800
        rbd block connect "Sensor_$i" -s "$G" --gate "G_SENSORES"
    done

    # Controlador final (série)
    rbd block add "Controlador" -s "$G" \
        --ttf 15000,17500,14200,16800,18000 \
        --feasibility 0.25 --r-max 0.995 --custo-pmm 32000
    rbd block connect "Controlador" -s "$G" --gate "G_ROOT"

    echo ""
    echo "[calc] Análise completa"
    rbd calc "$G" --t 8760 --bx 10 --curve 4380,8760,13140

    echo ""
    echo "[summary]"
    rbd summary "$G" --t 8760

    echo ""
    echo "[importance-curve]"
    rbd importance-curve "$G" --n-points 20

    echo ""
    echo "[arinc-ic]"
    rbd arinc-ic "$G" --t 8760 --mtbf-target 10000

    echo ""
    echo "[optimize]"
    rbd optimize "$G" --t 8760 --target 0.95

    echo ""
    echo "[simulate] Leve"
    rbd simulate "$G" --T 8760 --n-sim 2000 --n-points 10 --seed 42

    echo ""
    echo "✓ Grupo completo concluído."
}

# =============================================================================
# EXECUÇÃO
# =============================================================================
echo ""
echo "$SEP"
echo " rbd-graph — Sistemas Modelo por Funcionalidade"
echo ""
echo " Grupos disponíveis:"
echo "   system              CRUD de sistemas"
echo "   block               Bloco não reparável (calc, summary, criteria)"
echo "   block_repair        Bloco reparável (Crow-AMSAA, políticas)"
echo "   failure_modes       Modos de falha competitivos"
echo "   gates               Topologia série/paralelo/koon"
echo "   arinc               Alocação ARINC e ARINC-IC"
echo "   optimize            Alocação otimizada de confiabilidade"
echo "   bocpd               Detecção de mudança de regime"
echo "   importance_curve    Curva de importância IB(t)/CI(t)"
echo "   simulate            Simulação RAM Monte Carlo"
echo "   report              Relatório PDF"
echo "   cost_feasibility    Custos e factibilidade"
echo "   completo            Sistema integrado com todos os conceitos"
echo ""
echo " Uso: bash sistemas_modelo.sh [--grupo system,block,...]"
echo "      bash sistemas_modelo.sh --limpar"
echo "$SEP"

IFS=',' read -ra GRUPOS_SEL <<< "$GRUPOS"

exec_grupo() {
    local nome="$1"
    case "$nome" in
        system)            demo_system ;;
        block)             demo_block ;;
        block_repair)      demo_block_repair ;;
        failure_modes)     demo_failure_modes ;;
        gates)             demo_gates ;;
        arinc)             demo_arinc ;;
        optimize)          demo_optimize ;;
        bocpd)             demo_bocpd ;;
        importance_curve)  demo_importance_curve ;;
        simulate)          demo_simulate ;;
        report)            demo_report ;;
        cost_feasibility)  demo_cost_feasibility ;;
        completo)          demo_completo ;;
        *) echo "  [AVISO] Grupo desconhecido: $nome" ;;
    esac
}

if [[ "${GRUPOS_SEL[0]}" == "todos" ]]; then
    # system não cria sistema permanente (deleta no final), então executamos primeiro
    demo_system
    for g in block block_repair failure_modes gates arinc optimize bocpd importance_curve simulate report cost_feasibility completo; do
        exec_grupo "$g"
    done
else
    for g in "${GRUPOS_SEL[@]}"; do
        exec_grupo "$g"
    done
fi

_encerra
