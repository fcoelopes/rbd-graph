#!/usr/bin/env bash
# =============================================================================
# criar_exemplo.sh
# Script de validação do rbd-graph com 13 cenários progressivos
#
# Cenário 1: Componente único — métricas de confiabilidade (Weibull, MTTF, Bx)
# Cenário 2: Componente reparável — Crow-AMSAA com tendência de deterioração
# Cenário 3: 3 componentes reparáveis em série — disponibilidade e RAM
# Cenário 4: Topologia mista — série com redundância paralela — análise RAM
# Cenário 5: k-out-of-n 2/3 — valida Poisson-binomial para componentes não idênticos
# Cenário 6: Modos de falha competitivos — modos + censura right-censored
# Cenário 7: Reparáveis em paralelo — disponibilidade com redundância ativa
# Cenário 8: Compressor_C101 — exemplo ARINC clássico do arinc_sample.sh
# Cenário 9: Compressor_C101_Redundante — variação com instrumentação redundante
# Cenário 10: Paralelo(3) em série com k-out-of-n(2/4) e bloco final
# Cenário 11: Série de 3 exponenciais conhecidos — validação manual de R(t)
# Cenário 12: Políticas de reparo e idade virtual — perfeito, mínimo e Kijima
# Cenário 13: Equipamento reparável com modos de falha competitivos
#
# Uso:
#   bash criar_exemplo.sh
#   bash criar_exemplo.sh --cenario 2   # executa só o cenário 2
#   bash criar_exemplo.sh --limpar      # deleta todos os sistemas criados
#
# Pré-requisito:
#   docker compose up -d --build
#   pip install -e .  (ou uv run)
# =============================================================================

set -e

# ── Parâmetros ────────────────────────────────────────────────────────────────
CENARIO="${2:-todos}"   # --cenario N ou "todos"
LIMPAR=false
[[ "${1}" == "--limpar" ]] && LIMPAR=true
[[ "${2}" == "--limpar" ]] && LIMPAR=true
[[ "${1}" == "--cenario" ]] && CENARIO="${2}"

SEP="================================================="
SUBSEP="-------------------------------------------------"

# ── Limpeza ───────────────────────────────────────────────────────────────────
if $LIMPAR; then
    echo ""
    echo "$SEP"
    echo " Limpando sistemas de validação..."
    echo "$SEP"
    for SYS in \
        VAL_C1_Rolamento \
        VAL_C2_Motor \
        VAL_C3_BombaSerie \
        VAL_C4_Compressor \
        VAL_C5_UPS_Koon \
        VAL_C6_Selo_Modos \
        VAL_C7_Geradores_Paralelo \
        Compressor_C101 \
        Compressor_C101_Redundante \
        VAL_C10_Paralelo_Koon_Serie \
        VAL_C11_Serie_Exponencial_Known \
        VAL_C12_Reparo_Virtual_Kijima \
        VAL_C13_Reparavel_Modos_Falha; do
        rbd system delete "$SYS" 2>/dev/null && echo "  ✓ $SYS deletado" || echo "  — $SYS não existe"
    done
    echo ""
    exit 0
fi

# =============================================================================
# CENÁRIO 1 — Componente único, não reparável
# Objetivo: validar fitting (Weibull/Lognormal/Normal), MTTF, B10, λ(t),
#           IB, CI, curva R(t), alocação ARINC
#
# Contexto: rolamento de esfera em ventilador industrial
# TTFs (h): 8 amostras com dispersão moderada — Weibull β≈2.5 esperado
# =============================================================================
run_cenario_1() {
    SYS="VAL_C1_Rolamento"
    echo ""
    echo "$SEP"
    echo " CENÁRIO 1 — Componente único (não reparável)"
    echo " Sistema: $SYS"
    echo "$SEP"

    echo ""
    echo "[1/3] Criando sistema e estrutura..."
    rbd system create "$SYS"

    rbd gate add "G_ROOT" -s "$SYS" --type series
    rbd gate connect "G_ROOT" -s "$SYS" --to "$SYS" --target-type system

    # Rolamento com 8 TTFs — desgaste por fadiga, Weibull típico
    rbd block add "Rolamento_6205" -s "$SYS" \
        --ttf 12500,9800,14200,11000,13600,10500,15000,11800 \
        --feasibility 0.30 \
        --r-max 0.99 \
        --custo-pmm 450
    rbd block connect "Rolamento_6205" -s "$SYS" --gate "G_ROOT"

    echo ""
    echo "[2/3] Calculando métricas de confiabilidade..."
    echo ""
    echo "$SUBSEP"
    echo " Calc em t=8.760h (1 ano)"
    echo "$SUBSEP"
    rbd calc "$SYS" --t 8760 --bx 10 --curve 4380,8760,13140,17520

    echo ""
    echo "$SUBSEP"
    echo " Sumário hierárquico"
    echo "$SUBSEP"
    rbd summary "$SYS" --t 8760

    echo ""
    echo "$SUBSEP"
    echo " Critérios PROMETHEE II"
    echo "$SUBSEP"
    rbd criteria "$SYS" --t 8760 --bx 10

    echo ""
    echo "[3/3] Alocação ARINC (meta MTBF sistema = 15.000h)..."
    echo ""
    echo "$SUBSEP"
    echo " ARINC clássico"
    echo "$SUBSEP"
    rbd arinc "$SYS" --t 8760 --mtbf-target 15000

    echo ""
    echo "$SUBSEP"
    echo " ARINC-IC"
    echo "$SUBSEP"
    rbd arinc-ic "$SYS" --t 8760 --mtbf-target 15000

    echo ""
    echo "✓ Cenário 1 concluído."
}

# =============================================================================
# CENÁRIO 2 — Componente reparável, Crow-AMSAA
# Objetivo: validar fitting NHPP, β, tendência, BOCPD
#
# Contexto: motor elétrico de 15kW em linha de produção
# TBFs (h): 7 intervalos com tendência decrescente → β > 1 (deterioração)
# repair_times (h): tempos de intervenção elétrica
# =============================================================================
run_cenario_2() {
    SYS="VAL_C2_Motor"
    echo ""
    echo "$SEP"
    echo " CENÁRIO 2 — Componente reparável (Crow-AMSAA)"
    echo " Sistema: $SYS"
    echo "$SEP"

    echo ""
    echo "[1/3] Criando sistema e estrutura..."
    rbd system create "$SYS"

    rbd gate add "G_ROOT" -s "$SYS" --type series
    rbd gate connect "G_ROOT" -s "$SYS" --to "$SYS" --target-type system

    # Motor com TBFs decrescentes — deterioração clara (β > 1 esperado)
    # Confirmar semântica: estes são TBFs sequenciais do mesmo motor
    rbd block add "Motor_15kW" -s "$SYS" \
        --ttf 3200,2800,2400,2100,1800,1500,1200 \
        --repair-times 24,18,32,20,28,16,36 \
        --repairable \
        --feasibility 0.55 \
        --custo-pmm 12000 <<< "Y"
    # <<< "Y" responde "sim" automaticamente ao aviso interativo do --repairable

    rbd block connect "Motor_15kW" -s "$SYS" --gate "G_ROOT"

    echo ""
    echo "[2/3] Calculando métricas Crow-AMSAA..."
    echo ""
    echo "$SUBSEP"
    echo " Calc em t=15.000h (T_operacao acumulado)"
    echo "$SUBSEP"
    rbd calc "$SYS" --t 15000

    echo ""
    echo "$SUBSEP"
    echo " Critérios (inclui β e disponibilidade)"
    echo "$SUBSEP"
    rbd criteria "$SYS" --t 15000

    echo ""
    echo "[3/3] Calculando mais dois pontos para simular histórico de snapshots..."
    rbd calc "$SYS" --t 10000
    rbd calc "$SYS" --t 13000
    rbd calc "$SYS" --t 15000
    rbd calc "$SYS" --t 18000

    echo ""
    echo "$SUBSEP"
    echo " BOCPD — detecção de mudança de regime"
    echo "$SUBSEP"
    rbd bocpd "$SYS" --block "Motor_15kW" --metric criticality_importance --lambda 3

    echo ""
    echo "✓ Cenário 2 concluído."
}

# =============================================================================
# CENÁRIO 3 — 3 componentes reparáveis em série
# Objetivo: validar disponibilidade de sistema série, simulação RAM,
#           MTTF simulado vs analítico, M(t), ENF por bloco
#
# Contexto: conjunto moto-bomba centrífuga
#   Bomba → Acoplamento → Motor
# repair_times: tempos reais de reparo em horas
# =============================================================================
run_cenario_3() {
    SYS="VAL_C3_BombaSerie"
    echo ""
    echo "$SEP"
    echo " CENÁRIO 3 — 3 componentes reparáveis em série"
    echo " Sistema: $SYS"
    echo "$SEP"

    echo ""
    echo "[1/3] Criando sistema e estrutura..."
    rbd system create "$SYS"

    rbd gate add "G_ROOT" -s "$SYS" --type series
    rbd gate connect "G_ROOT" -s "$SYS" --to "$SYS" --target-type system

    # Bomba centrífuga — TBFs com leve deterioração (β ≈ 1.3)
    rbd block add "Bomba_CB100" -s "$SYS" \
        --ttf 5200,4800,4400,4100,3800,3500 \
        --repair-times 8,12,10,6,14,9 \
        --repairable \
        --feasibility 0.50 \
        --custo-pmm 8500 <<< "Y"
    rbd block connect "Bomba_CB100" -s "$SYS" --gate "G_ROOT"

    # Acoplamento — TBFs estáveis (β ≈ 1.0, quase HPP)
    rbd block add "Acoplamento" -s "$SYS" \
        --ttf 9800,10200,9500,10800,9900,10500 \
        --repair-times 2,3,2,4,2,3 \
        --repairable \
        --feasibility 0.20 \
        --custo-pmm 1200 <<< "Y"
    rbd block connect "Acoplamento" -s "$SYS" --gate "G_ROOT"

    # Motor — TBFs estáveis com leve tendência de melhoria (β < 1)
    rbd block add "Motor_Bomba" -s "$SYS" \
        --ttf 7200,7800,8400,8900,9500,10200 \
        --repair-times 18,24,20,16,28,22 \
        --repairable \
        --feasibility 0.45 \
        --custo-pmm 15000 <<< "Y"
    rbd block connect "Motor_Bomba" -s "$SYS" --gate "G_ROOT"

    echo ""
    echo "[2/3] Calculando métricas analíticas..."
    echo ""
    echo "$SUBSEP"
    echo " Calc em t=8.760h"
    echo "$SUBSEP"
    rbd calc "$SYS" --t 8760

    echo ""
    echo "$SUBSEP"
    echo " Critérios — disponibilidade por bloco"
    echo "$SUBSEP"
    rbd criteria "$SYS" --t 8760

    echo ""
    echo "[3/3] Simulação RAM (N=5.000, T=8.760h = 1 ano)..."
    echo ""
    echo "$SUBSEP"
    echo " rbd simulate"
    echo "$SUBSEP"
    rbd simulate "$SYS" \
        --T 8760 \
        --n-sim 5000 \
        --n-points 12 \
        --seed 42

    echo ""
    echo "✓ Cenário 3 concluído."
}

# =============================================================================
# CENÁRIO 4 — Topologia mista: série com redundância paralela
# Objetivo: validar IB/CI em topologia complexa, ARINC-IC, simulação RAM
#           com redundância ativa
#
# Topologia:
#   Sistema = Filtro_Entrada [série] → Grupo_Bombas [paralelo] → Valvula_Saida [série]
#   Grupo_Bombas = Bomba_A ∥ Bomba_B  (redundância ativa — qualquer uma garante operação)
#
#   G_ROOT (série)
#     ├── Filtro_Entrada
#     ├── G_BOMBAS (paralelo)
#     │   ├── Bomba_A
#     │   └── Bomba_B
#     └── Valvula_Saida
# =============================================================================
run_cenario_4() {
    SYS="VAL_C4_Compressor"
    echo ""
    echo "$SEP"
    echo " CENÁRIO 4 — Série com redundância paralela"
    echo " Topologia: Filtro → (BombaA ∥ BombaB) → Válvula"
    echo " Sistema: $SYS"
    echo "$SEP"

    echo ""
    echo "[1/4] Criando sistema e topologia..."
    rbd system create "$SYS"

    # Gate raiz: série
    rbd gate add "G_ROOT" -s "$SYS" --type series
    rbd gate connect "G_ROOT" -s "$SYS" --to "$SYS" --target-type system

    # Sub-gate: paralelo das bombas
    rbd gate add "G_BOMBAS" -s "$SYS" --type parallel
    rbd gate connect "G_BOMBAS" -s "$SYS" --to "G_ROOT" --target-type gate

    echo ""
    echo "[2/4] Criando blocos..."

    # Filtro de entrada — componente simples, não reparável
    rbd block add "Filtro_Entrada" -s "$SYS" \
        --ttf 18000,21000,16500,19500,22000,17000 \
        --repair-times 4,6,5,4,7,5 \
        --feasibility 0.15 \
        --r-max 0.99 \
        --custo-pmm 800
    rbd block connect "Filtro_Entrada" -s "$SYS" --gate "G_ROOT"

    # Bomba A — MTTF menor (mais crítica)
    rbd block add "Bomba_A" -s "$SYS" \
        --ttf 4200,3800,5100,4600,3900,4400,5200 \
        --repair-times 8,12,10,6,14,9,11 \
        --feasibility 0.55 \
        --r-max 0.99 \
        --custo-pmm 9500
    rbd block connect "Bomba_A" -s "$SYS" --gate "G_BOMBAS"

    # Bomba B — MTTF maior (reserva quente)
    rbd block add "Bomba_B" -s "$SYS" \
        --ttf 5500,6200,4900,5800,6500,5100,6000 \
        --repair-times 8,12,10,6,14,9,11 \
        --feasibility 0.55 \
        --r-max 0.99 \
        --custo-pmm 9500
    rbd block connect "Bomba_B" -s "$SYS" --gate "G_BOMBAS"

    # Válvula de saída — alta confiabilidade
    rbd block add "Valvula_Saida" -s "$SYS" \
        --ttf 25000,28000,22000,26000,30000,24000 \
        --repair-times 2,3,2,3,2,4 \
        --feasibility 0.20 \
        --r-max 0.99 \
        --custo-pmm 2200
    rbd block connect "Valvula_Saida" -s "$SYS" --gate "G_ROOT"

    echo ""
    echo "[3/4] Calculando métricas analíticas..."
    echo ""
    echo "$SUBSEP"
    echo " Calc em t=8.760h — IB e CI com topologia mista"
    echo "$SUBSEP"
    rbd calc "$SYS" --t 8760 --bx 10

    echo ""
    echo "$SUBSEP"
    echo " Sumário hierárquico — visualiza a redundância"
    echo "$SUBSEP"
    rbd summary "$SYS" --t 8760

    echo ""
    echo "$SUBSEP"
    echo " Critérios — IB diferenciado pela topologia paralela"
    echo "$SUBSEP"
    rbd criteria "$SYS" --t 8760

    echo ""
    echo "$SUBSEP"
    echo " Curva de importância ao longo do tempo"
    echo "$SUBSEP"
    rbd importance-curve "$SYS" --n-points 24

    echo ""
    echo "$SUBSEP"
    echo " ARINC-IC (meta MTBF = 20.000h, f_max = 0.50)"
    echo "$SUBSEP"
    rbd arinc-ic "$SYS" --t 8760 --mtbf-target 20000 --f-max 0.50

    echo ""
    echo "$SUBSEP"
    echo " Alocação otimizada (R_target = 0.95)"
    echo "$SUBSEP"
    rbd optimize "$SYS" --t 8760 --target 0.95

    echo ""
    echo "[4/4] Simulação RAM (N=5.000, T=8.760h)..."
    echo "$SUBSEP"
    echo " rbd simulate — captura efeito da redundância em A(t)"
    echo "$SUBSEP"
    rbd simulate "$SYS" \
        --T 8760 \
        --n-sim 5000 \
        --n-points 12 \
        --seed 42

    echo ""
    echo "✓ Cenário 4 concluído."
}

# =============================================================================
# CENÁRIO 5 — k-out-of-n não idêntico: UPS 2 de 3
# Objetivo: validar gate koon com componentes não idênticos usando DP
#           Poisson-binomial (sem explosão combinatória).
#
# Topologia:
#   Sistema = 2-out-of-3 módulos UPS independentes
# =============================================================================
run_cenario_5() {
    SYS="VAL_C5_UPS_Koon"
    echo ""
    echo "$SEP"
    echo " CENÁRIO 5 — k-out-of-n 2/3 (UPS não idênticos)"
    echo " Sistema: $SYS"
    echo "$SEP"

    echo ""
    echo "[1/3] Criando sistema e gate 2-out-of-3..."
    rbd system create "$SYS"

    rbd gate add "G_ROOT" -s "$SYS" --type koon --k 2
    rbd gate connect "G_ROOT" -s "$SYS" --to "$SYS" --target-type system

    echo ""
    echo "[2/3] Criando módulos UPS com TTFs diferentes..."

    rbd block add "UPS_A" -s "$SYS" \
        --ttf 18000,21000,19500,22500,24000,20500 \
        --feasibility 0.35 \
        --r-max 0.995 \
        --custo-pmm 28000
    rbd block connect "UPS_A" -s "$SYS" --gate "G_ROOT"

    rbd block add "UPS_B" -s "$SYS" \
        --ttf 15000,16800,14200,17600,16000,15400 \
        --feasibility 0.45 \
        --r-max 0.990 \
        --custo-pmm 26000
    rbd block connect "UPS_B" -s "$SYS" --gate "G_ROOT"

    rbd block add "UPS_C" -s "$SYS" \
        --ttf 12000,13500,11800,14200,12600,13100 \
        --feasibility 0.55 \
        --r-max 0.985 \
        --custo-pmm 24000
    rbd block connect "UPS_C" -s "$SYS" --gate "G_ROOT"

    echo ""
    echo "[3/3] Calculando confiabilidade k-out-of-n..."
    echo "$SUBSEP"
    rbd calc "$SYS" --t 8760 --bx 10 --curve 4380,8760,13140,17520

    echo ""
    echo "$SUBSEP"
    echo " Sumário — gate 2/3"
    echo "$SUBSEP"
    rbd summary "$SYS" --t 8760

    echo ""
    echo "$SUBSEP"
    echo " Otimização — R_target = 0.98"
    echo "$SUBSEP"
    rbd optimize "$SYS" --t 8760 --target 0.98

    echo ""
    echo "✓ Cenário 5 concluído."
}

# =============================================================================
# CENÁRIO 6 — Modos de falha competitivos + censura
# Objetivo: validar failure modes, suspended/right-censored e priors Bayesianos.
#
# Contexto: selo mecânico com dois mecanismos de falha concorrentes:
#   - Desgaste_Face
#   - Falha_Mola
# =============================================================================
run_cenario_6() {
    SYS="VAL_C6_Selo_Modos"
    echo ""
    echo "$SEP"
    echo " CENÁRIO 6 — Modos de falha competitivos + censura"
    echo " Sistema: $SYS"
    echo "$SEP"

    echo ""
    echo "[1/4] Criando sistema e bloco sem TTF direto..."
    rbd system create "$SYS"

    rbd gate add "G_ROOT" -s "$SYS" --type series
    rbd gate connect "G_ROOT" -s "$SYS" --to "$SYS" --target-type system

    rbd block add "Selo_Mecanico_FM" -s "$SYS" \
        --feasibility 0.60 \
        --r-max 0.99 \
        --custo-pmm 18500 \
        --codigo-bom "SEL-CART-022"
    rbd block connect "Selo_Mecanico_FM" -s "$SYS" --gate "G_ROOT"

    echo ""
    echo "[2/4] Adicionando modos de falha concorrentes..."
    rbd block mode-add "Selo_Mecanico_FM" -s "$SYS" \
        --name "Desgaste_Face" \
        --ttf 4200,3800,5100,4600,3900 \
        --suspended 6200,7000

    rbd block mode-add "Selo_Mecanico_FM" -s "$SYS" \
        --name "Falha_Mola" \
        --ttf 8500,9200,7800,10100 \
        --suspended 11000,12500

    echo ""
    echo "[3/4] Calculando e inicializando priors dos modos..."
    echo "$SUBSEP"
    rbd calc "$SYS" --t 4000 --bx 10 --curve 2000,4000,6000,8000

    echo ""
    echo "$SUBSEP"
    echo " Sumário com modos de falha"
    echo "$SUBSEP"
    rbd summary "$SYS" --t 4000

    echo ""
    echo "[4/4] Append incremental e histórico..."
    rbd block mode-append "Selo_Mecanico_FM" -s "$SYS" --name "Desgaste_Face" --ttf 3650
    rbd calc "$SYS" --t 4500 --bx 10
    rbd block history "Selo_Mecanico_FM" -s "$SYS"

    echo ""
    echo "✓ Cenário 6 concluído."
}

# =============================================================================
# CENÁRIO 7 — Reparáveis em paralelo
# Objetivo: validar disponibilidade em redundância ativa com componentes reparáveis.
#
# Topologia:
#   Sistema = Gerador_A ∥ Gerador_B
# =============================================================================
run_cenario_7() {
    SYS="VAL_C7_Geradores_Paralelo"
    echo ""
    echo "$SEP"
    echo " CENÁRIO 7 — Reparáveis em paralelo (disponibilidade)"
    echo " Sistema: $SYS"
    echo "$SEP"

    echo ""
    echo "[1/3] Criando sistema e gate paralelo..."
    rbd system create "$SYS"

    rbd gate add "G_ROOT" -s "$SYS" --type parallel
    rbd gate connect "G_ROOT" -s "$SYS" --to "$SYS" --target-type system

    echo ""
    echo "[2/3] Criando geradores reparáveis..."
    rbd block add "Gerador_A" -s "$SYS" \
        --ttf 3600,3400,3200,3000,2800,2600 \
        --repair-times 10,12,9,14,11,13 \
        --repairable \
        --feasibility 0.50 \
        --custo-pmm 65000 <<< "Y"
    rbd block connect "Gerador_A" -s "$SYS" --gate "G_ROOT"

    rbd block add "Gerador_B" -s "$SYS" \
        --ttf 4200,4500,4100,4700,4300,4900 \
        --repair-times 8,10,9,11,10,12 \
        --repairable \
        --feasibility 0.45 \
        --custo-pmm 67000 <<< "Y"
    rbd block connect "Gerador_B" -s "$SYS" --gate "G_ROOT"

    echo ""
    echo "[3/3] Calculando disponibilidade e simulação RAM leve..."
    echo "$SUBSEP"
    rbd calc "$SYS" --t 8760

    echo ""
    echo "$SUBSEP"
    echo " Critérios de disponibilidade"
    echo "$SUBSEP"
    rbd criteria "$SYS" --t 8760

    echo ""
    echo "$SUBSEP"
    echo " Simulação RAM leve"
    echo "$SUBSEP"
    rbd simulate "$SYS" \
        --T 8760 \
        --n-sim 2000 \
        --n-points 12 \
        --seed 77

    echo ""
    echo "✓ Cenário 7 concluído."
}

# =============================================================================
# CENÁRIO 8 — Compressor_C101 do arinc_sample.sh
# Objetivo: reproduzir o exemplo ARINC clássico em série para comparação.
#
# Topologia:
#   Selo_Mecanico → Valvula_Descarga → Mancal_Radial → Motor_Eletrico → Instrumentacao
# =============================================================================
run_cenario_8() {
    SYS="Compressor_C101"
    echo ""
    echo "$SEP"
    echo " CENÁRIO 8 — Compressor_C101 (ARINC clássico)"
    echo " Sistema: $SYS"
    echo "$SEP"

    echo ""
    echo "[1/4] Criando sistema e gate raiz série..."
    rbd system create "$SYS"

    rbd gate add "G_ROOT" -s "$SYS" --type series
    rbd gate connect "G_ROOT" -s "$SYS" --to "$SYS" --target-type system

    echo ""
    echo "[2/4] Criando blocos do compressor..."

    rbd block add "Selo_Mecanico" -s "$SYS" \
        --ttf 4200,3800,5100,4600,3900,4400,5200,3700 \
        --feasibility 0.60 \
        --r-max 0.99 \
        --custo-pmm 18500
    rbd block connect "Selo_Mecanico" -s "$SYS" --gate "G_ROOT"

    rbd block add "Valvula_Descarga" -s "$SYS" \
        --ttf 6100,5800,6700,5500,6300,7100,5900,6500 \
        --feasibility 0.50 \
        --r-max 0.99 \
        --custo-pmm 9200
    rbd block connect "Valvula_Descarga" -s "$SYS" --gate "G_ROOT"

    rbd block add "Mancal_Radial" -s "$SYS" \
        --ttf 8500,9200,7800,10100,8800,9500,7600,9800 \
        --feasibility 0.40 \
        --r-max 0.99 \
        --custo-pmm 12000
    rbd block connect "Mancal_Radial" -s "$SYS" --gate "G_ROOT"

    rbd block add "Motor_Eletrico" -s "$SYS" \
        --ttf 15000,17500,14200,16800,18000,15500,16200 \
        --feasibility 0.30 \
        --r-max 0.99 \
        --custo-pmm 45000
    rbd block connect "Motor_Eletrico" -s "$SYS" --gate "G_ROOT"

    rbd block add "Instrumentacao" -s "$SYS" \
        --ttf 22000,25000,19500,23000,28000,21000 \
        --feasibility 0.20 \
        --r-max 0.99 \
        --custo-pmm 6800
    rbd block connect "Instrumentacao" -s "$SYS" --gate "G_ROOT"

    echo ""
    echo "[3/4] Calculando métricas base..."
    echo "$SUBSEP"
    echo " Cálculo em t=4.000h"
    echo "$SUBSEP"
    rbd calc "$SYS" --t 4000 --bx 10

    echo ""
    echo "$SUBSEP"
    echo " Sumário hierárquico"
    echo "$SUBSEP"
    rbd summary "$SYS" --t 4000

    echo ""
    echo "$SUBSEP"
    echo " Critérios PROMETHEE / CI"
    echo "$SUBSEP"
    rbd criteria "$SYS" --t 4000 --bx 10

    echo ""
    echo "[4/4] Rodando alocações ARINC..."
    echo "$SUBSEP"
    echo " ARINC clássico — meta MTBF sistema = 2.000h"
    echo "$SUBSEP"
    rbd arinc "$SYS" --t 4000 --mtbf-target 2000

    echo ""
    echo "$SUBSEP"
    echo " ARINC-IC — meta MTBF sistema = 2.000h"
    echo "$SUBSEP"
    rbd arinc-ic "$SYS" --t 5000 --mtbf-target 2000

    echo ""
    echo "$SUBSEP"
    echo " ARINC-IC — meta MTBF sistema = 1.800h"
    echo "$SUBSEP"
    rbd arinc-ic "$SYS" --t 4000 --mtbf-target 1800

    echo ""
    echo "$SUBSEP"
    echo " Alocação otimizada — R_target = 0.95"
    echo "$SUBSEP"
    rbd optimize "$SYS" --t 5000 --target 0.95

    echo ""
    echo "✓ Cenário 8 concluído."
}

# =============================================================================
# CENÁRIO 9 — Compressor_C101 com instrumentação redundante
# Objetivo: comparar com o Compressor_C101 original e observar impacto de
#           redundância em R_sistema, CI, ARINC-IC e otimização.
#
# Topologia:
#   G_ROOT série:
#     Selo_Mecanico, Valvula_Descarga, Mancal_Radial, Motor_Eletrico,
#     G_INSTRUMENTACAO paralelo:
#       Instrumentacao_Primaria ∥ Instrumentacao_Backup
# =============================================================================
run_cenario_9() {
    SYS="Compressor_C101_Redundante"
    echo ""
    echo "$SEP"
    echo " CENÁRIO 9 — Compressor_C101 com instrumentação redundante"
    echo " Sistema: $SYS"
    echo "$SEP"

    echo ""
    echo "[1/4] Criando sistema e gates..."
    rbd system create "$SYS"

    rbd gate add "G_ROOT" -s "$SYS" --type series
    rbd gate connect "G_ROOT" -s "$SYS" --to "$SYS" --target-type system

    rbd gate add "G_INSTRUMENTACAO" -s "$SYS" --type parallel
    rbd gate connect "G_INSTRUMENTACAO" -s "$SYS" --to "G_ROOT" --target-type gate

    echo ""
    echo "[2/4] Criando blocos do compressor..."

    rbd block add "Selo_Mecanico" -s "$SYS" \
        --ttf 4200,3800,5100,4600,3900,4400,5200,3700 \
        --feasibility 0.60 \
        --r-max 0.99 \
        --custo-pmm 18500
    rbd block connect "Selo_Mecanico" -s "$SYS" --gate "G_ROOT"

    rbd block add "Valvula_Descarga" -s "$SYS" \
        --ttf 6100,5800,6700,5500,6300,7100,5900,6500 \
        --feasibility 0.50 \
        --r-max 0.99 \
        --custo-pmm 9200
    rbd block connect "Valvula_Descarga" -s "$SYS" --gate "G_ROOT"

    rbd block add "Mancal_Radial" -s "$SYS" \
        --ttf 8500,9200,7800,10100,8800,9500,7600,9800 \
        --feasibility 0.40 \
        --r-max 0.99 \
        --custo-pmm 12000
    rbd block connect "Mancal_Radial" -s "$SYS" --gate "G_ROOT"

    rbd block add "Motor_Eletrico" -s "$SYS" \
        --ttf 15000,17500,14200,16800,18000,15500,16200 \
        --feasibility 0.30 \
        --r-max 0.99 \
        --custo-pmm 45000
    rbd block connect "Motor_Eletrico" -s "$SYS" --gate "G_ROOT"

    rbd block add "Instrumentacao_Primaria" -s "$SYS" \
        --ttf 22000,25000,19500,23000,28000,21000 \
        --feasibility 0.20 \
        --r-max 0.99 \
        --custo-pmm 6800
    rbd block connect "Instrumentacao_Primaria" -s "$SYS" --gate "G_INSTRUMENTACAO"

    rbd block add "Instrumentacao_Backup" -s "$SYS" \
        --ttf 26000,29000,24000,27500,31000,25500 \
        --feasibility 0.25 \
        --r-max 0.99 \
        --custo-pmm 7200
    rbd block connect "Instrumentacao_Backup" -s "$SYS" --gate "G_INSTRUMENTACAO"

    echo ""
    echo "[3/4] Calculando métricas para comparação..."
    echo "$SUBSEP"
    rbd calc "$SYS" --t 4000 --bx 10 --curve 2000,4000,6000,8000

    echo ""
    echo "$SUBSEP"
    echo " Sumário — instrumentação em paralelo"
    echo "$SUBSEP"
    rbd summary "$SYS" --t 4000

    echo ""
    echo "$SUBSEP"
    echo " Critérios — compare CI da instrumentação com o cenário 8"
    echo "$SUBSEP"
    rbd criteria "$SYS" --t 4000 --bx 10

    echo ""
    echo "[4/4] ARINC e otimização na variação redundante..."
    echo "$SUBSEP"
    echo " ARINC clássico — meta MTBF sistema = 2.000h"
    echo "$SUBSEP"
    rbd arinc "$SYS" --t 4000 --mtbf-target 2000

    echo ""
    echo "$SUBSEP"
    echo " ARINC-IC — meta MTBF sistema = 2.000h"
    echo "$SUBSEP"
    rbd arinc-ic "$SYS" --t 5000 --mtbf-target 2000

    echo ""
    echo "$SUBSEP"
    echo " Alocação otimizada — R_target = 0.95"
    echo "$SUBSEP"
    rbd optimize "$SYS" --t 5000 --target 0.95

    echo ""
    echo "✓ Cenário 9 concluído."
}

# =============================================================================
# CENÁRIO 10 — Paralelo(3) em série com k-out-of-n(2/4) e bloco final
# Objetivo: validar topologia composta:
#   G_ROOT série:
#     G_PAR_3: A ∥ B ∥ C
#     G_KOON_2_DE_4: 2-out-of-4 módulos
#     Bloco_Final
#
# Observação: "koon 4 de 2" foi modelado como 2-out-of-4, que é a forma
# válida/usual do k-out-of-n para 4 componentes com requisito de 2 funcionando.
# =============================================================================
run_cenario_10() {
    SYS="VAL_C10_Paralelo_Koon_Serie"
    echo ""
    echo "$SEP"
    echo " CENÁRIO 10 — Paralelo(3) → 2-out-of-4 → Bloco final"
    echo " Sistema: $SYS"
    echo "$SEP"

    echo ""
    echo "[1/4] Criando sistema e gates compostos..."
    rbd system create "$SYS"

    rbd gate add "G_ROOT" -s "$SYS" --type series
    rbd gate connect "G_ROOT" -s "$SYS" --to "$SYS" --target-type system

    rbd gate add "G_PAR_3" -s "$SYS" --type parallel
    rbd gate connect "G_PAR_3" -s "$SYS" --to "G_ROOT" --target-type gate

    rbd gate add "G_KOON_2_DE_4" -s "$SYS" --type koon --k 2
    rbd gate connect "G_KOON_2_DE_4" -s "$SYS" --to "G_ROOT" --target-type gate

    echo ""
    echo "[2/4] Criando 3 blocos em paralelo..."

    rbd block add "Fonte_A" -s "$SYS" \
        --ttf 14000,15500,13200,14800,16000,15100 \
        --feasibility 0.25 \
        --r-max 0.995 \
        --custo-pmm 5200
    rbd block connect "Fonte_A" -s "$SYS" --gate "G_PAR_3"

    rbd block add "Fonte_B" -s "$SYS" \
        --ttf 12500,13800,11900,14200,13100,13600 \
        --feasibility 0.30 \
        --r-max 0.990 \
        --custo-pmm 5100
    rbd block connect "Fonte_B" -s "$SYS" --gate "G_PAR_3"

    rbd block add "Fonte_C" -s "$SYS" \
        --ttf 16500,17200,15800,18100,16900,17600 \
        --feasibility 0.20 \
        --r-max 0.995 \
        --custo-pmm 5600
    rbd block connect "Fonte_C" -s "$SYS" --gate "G_PAR_3"

    echo ""
    echo "[3/4] Criando gate 2-out-of-4 e bloco final..."

    rbd block add "Modulo_1" -s "$SYS" \
        --ttf 8000,9200,7600,8800,9500,8300 \
        --feasibility 0.45 \
        --r-max 0.990 \
        --custo-pmm 8800
    rbd block connect "Modulo_1" -s "$SYS" --gate "G_KOON_2_DE_4"

    rbd block add "Modulo_2" -s "$SYS" \
        --ttf 9000,9800,8600,10100,9300,9700 \
        --feasibility 0.40 \
        --r-max 0.990 \
        --custo-pmm 8900
    rbd block connect "Modulo_2" -s "$SYS" --gate "G_KOON_2_DE_4"

    rbd block add "Modulo_3" -s "$SYS" \
        --ttf 7000,7900,6800,8200,7600,8100 \
        --feasibility 0.55 \
        --r-max 0.985 \
        --custo-pmm 8300
    rbd block connect "Modulo_3" -s "$SYS" --gate "G_KOON_2_DE_4"

    rbd block add "Modulo_4" -s "$SYS" \
        --ttf 10500,11200,9900,11800,10900,11500 \
        --feasibility 0.35 \
        --r-max 0.995 \
        --custo-pmm 9100
    rbd block connect "Modulo_4" -s "$SYS" --gate "G_KOON_2_DE_4"

    rbd block add "Controlador_Final" -s "$SYS" \
        --ttf 12000,14000,15500,16000,18000,21500 \
        --feasibility 0.30 \
        --r-max 0.995 \
        --custo-pmm 12500
    rbd block connect "Controlador_Final" -s "$SYS" --gate "G_ROOT"

    echo ""
    echo "[4/4] Calculando métricas da topologia composta..."
    echo "$SUBSEP"
    rbd calc "$SYS" --t 8760 --bx 10 --curve 4380,8760,13140,17520

    echo ""
    echo "$SUBSEP"
    echo " Sumário hierárquico"
    echo "$SUBSEP"
    rbd summary "$SYS" --t 8760

    echo ""
    echo "$SUBSEP"
    echo " Critérios — impacto da redundância paralela e 2-out-of-4"
    echo "$SUBSEP"
    rbd criteria "$SYS" --t 8760 --bx 10

    echo ""
    echo "$SUBSEP"
    echo " Otimização — R_target = 0.97"
    echo "$SUBSEP"
    rbd optimize "$SYS" --t 8760 --target 0.97

    echo ""
    echo "✓ Cenário 10 concluído."
}

# =============================================================================
# CENÁRIO 11 — 3 componentes em série com R(t) conhecido
# Objetivo: validar manualmente a confiabilidade de uma série simples.
#
# Cada bloco usa TTFs idênticos para forçar ajuste exponencial:
#   Sensor_A:      MTTF = 10.000h  -> λ = 0,00010
#   Controlador_B: MTTF = 20.000h  -> λ = 0,00005
#   Atuador_C:     MTTF = 50.000h  -> λ = 0,00002
#
# Série:
#   R_sys(t) = exp[-t * (0,00010 + 0,00005 + 0,00002)]
#            = exp(-0,00017 t)
#
# Valores esperados:
#   t=1.000h   R ≈ 0,843665
#   t=5.000h   R ≈ 0,427415
#   t=10.000h  R ≈ 0,182684
# =============================================================================
run_cenario_11() {
    SYS="VAL_C11_Serie_Exponencial_Known"
    echo ""
    echo "$SEP"
    echo " CENÁRIO 11 — Série(3) com exponenciais conhecidos"
    echo " Sistema: $SYS"
    echo "$SEP"

    echo ""
    echo "[1/3] Criando sistema e gate série..."
    rbd system create "$SYS"

    rbd gate add "G_ROOT" -s "$SYS" --type series
    rbd gate connect "G_ROOT" -s "$SYS" --to "$SYS" --target-type system

    echo ""
    echo "[2/3] Criando 3 blocos com MTTFs conhecidos..."

    rbd block add "Sensor_A" -s "$SYS" \
        --model non_repairable \
        --ttf 10000,10000,10000,10000,10000 \
        --feasibility 0.20 \
        --r-max 0.995
    rbd block connect "Sensor_A" -s "$SYS" --gate "G_ROOT"

    rbd block add "Controlador_B" -s "$SYS" \
        --model non_repairable \
        --ttf 20000,20000,20000,20000,20000 \
        --feasibility 0.20 \
        --r-max 0.995
    rbd block connect "Controlador_B" -s "$SYS" --gate "G_ROOT"

    rbd block add "Atuador_C" -s "$SYS" \
        --model non_repairable \
        --ttf 50000,50000,50000,50000,50000 \
        --feasibility 0.20 \
        --r-max 0.995
    rbd block connect "Atuador_C" -s "$SYS" --gate "G_ROOT"

    echo ""
    echo "[3/3] Calculando e confrontando R(t)..."
    echo "$SUBSEP"
    echo " Esperado: R_sys(t) = exp(-0,00017 t)"
    echo "   t=1.000h   R ≈ 0,843665"
    echo "   t=5.000h   R ≈ 0,427415"
    echo "   t=10.000h  R ≈ 0,182684"
    echo "$SUBSEP"
    rbd calc "$SYS" --t 1000 --bx 10 --curve 1000,5000,10000

    echo ""
    echo "$SUBSEP"
    echo " Sumário hierárquico em t=5.000h"
    echo "$SUBSEP"
    rbd summary "$SYS" --t 5000

    echo ""
    echo "✓ Cenário 11 concluído."
}

# =============================================================================
# CENÁRIO 12 — Políticas de reparo e idade virtual
# Objetivo: validar a Fase 4 comparando políticas de reparo em itens
#           substituíveis/reparados com a mesma base de TTF/TTR.
#
# Topologia:
#   Sistema = 4 blocos em série
#
# Blocos:
#   - Item_Perfeito:       perfect_repair, q=0
#   - Item_Minimo:         minimal_repair, q=1
#   - Item_Kijima_I_q025:  Kijima I, q=0,25
#   - Item_Kijima_II_q060: Kijima II, q=0,60
#
# Interpretação esperada:
#   - perfect_repair renova o item após reparo;
#   - minimal_repair preserva toda a idade virtual;
#   - Kijima I rejuvenesce parcialmente o dano recente;
#   - Kijima II rejuvenesce parcialmente a idade virtual total.
# =============================================================================
run_cenario_12() {
    SYS="VAL_C12_Reparo_Virtual_Kijima"
    echo ""
    echo "$SEP"
    echo " CENÁRIO 12 — Políticas de reparo e idade virtual"
    echo " Sistema: $SYS"
    echo "$SEP"

    echo ""
    echo "[1/4] Criando sistema e gate série..."
    rbd system create "$SYS"

    rbd gate add "G_ROOT" -s "$SYS" --type series
    rbd gate connect "G_ROOT" -s "$SYS" --to "$SYS" --target-type system

    echo ""
    echo "[2/4] Criando blocos equivalentes com políticas diferentes..."

    # TTFs com envelhecimento/desgaste suficiente para a idade virtual aparecer
    # no RAM. repair-times único força TTR determinístico de 4h.
    rbd block add "Item_Perfeito" -s "$SYS" \
        --model replaceable \
        --failure-process fitted_lifetime \
        --repair-process fixed_mttr \
        --tbf 850,940,1040,1120,1260,1390 \
        --ttr 4 \
        --repair-policy perfect_repair \
        --repair-effectiveness-q 0 \
        --feasibility 0.30 \
        --r-max 0.99
    rbd block connect "Item_Perfeito" -s "$SYS" --gate "G_ROOT"

    rbd block add "Item_Minimo" -s "$SYS" \
        --model replaceable \
        --failure-process fitted_lifetime \
        --repair-process fixed_mttr \
        --tbf 850,940,1040,1120,1260,1390 \
        --ttr 4 \
        --repair-policy minimal_repair \
        --repair-effectiveness-q 1 \
        --feasibility 0.30 \
        --r-max 0.99
    rbd block connect "Item_Minimo" -s "$SYS" --gate "G_ROOT"

    rbd block add "Item_Kijima_I_q025" -s "$SYS" \
        --model replaceable \
        --failure-process fitted_lifetime \
        --repair-process fixed_mttr \
        --tbf 850,940,1040,1120,1260,1390 \
        --ttr 4 \
        --repair-policy imperfect_kijima_i \
        --repair-effectiveness-q 0.25 \
        --feasibility 0.30 \
        --r-max 0.99
    rbd block connect "Item_Kijima_I_q025" -s "$SYS" --gate "G_ROOT"

    rbd block add "Item_Kijima_II_q060" -s "$SYS" \
        --model replaceable \
        --failure-process fitted_lifetime \
        --repair-process fixed_mttr \
        --tbf 850,940,1040,1120,1260,1390 \
        --ttr 4 \
        --repair-policy imperfect_kijima_ii \
        --repair-effectiveness-q 0.60 \
        --feasibility 0.30 \
        --r-max 0.99
    rbd block connect "Item_Kijima_II_q060" -s "$SYS" --gate "G_ROOT"

    echo ""
    echo "[3/4] Cálculo analítico base em t=1.000h..."
    echo "$SUBSEP"
    rbd calc "$SYS" --t 1000 --bx 10 --curve 500,1000,2000,4000

    echo ""
    echo "$SUBSEP"
    echo " Sumário hierárquico — conferir model_type e processos"
    echo "$SUBSEP"
    rbd summary "$SYS" --t 1000

    echo ""
    echo "[4/4] Simulação RAM comparando idade virtual..."
    echo "$SUBSEP"
    echo " Observe na tabela: Reparo, Política, A sim, ENF e downtime por bloco."
    echo "$SUBSEP"
    rbd simulate "$SYS" \
        --T 5000 \
        --n-sim 10000 \
        --n-points 25 \
        --workers 1 \
        --seed 42

    echo ""
    echo "$SUBSEP"
    echo " Relatório PDF com a seção RAM e políticas de reparo"
    echo "$SUBSEP"
    rbd report "$SYS" --t 5000 --n-sim 5000

    echo ""
    echo "✓ Cenário 12 concluído."
}

# =============================================================================
# CENÁRIO 13 — Equipamento reparável com modos de falha competitivos
# Objetivo: validar repairable_failure_modes.
#
# Modelo:
#   - Modos competem para derrubar o equipamento.
#   - O menor TTF sorteado define a falha do equipamento.
#   - TTR e política de reparo são globais do equipamento.
#   - Idade virtual é global do bloco.
# =============================================================================
run_cenario_13() {
    SYS="VAL_C13_Reparavel_Modos_Falha"
    echo ""
    echo "$SEP"
    echo " CENÁRIO 13 — Reparável com modos de falha"
    echo " Sistema: $SYS"
    echo "$SEP"

    echo ""
    echo "[1/4] Criando sistema e gate série..."
    rbd system create "$SYS"

    rbd gate add "G_ROOT" -s "$SYS" --type series
    rbd gate connect "G_ROOT" -s "$SYS" --to "$SYS" --target-type system

    echo ""
    echo "[2/4] Criando equipamento reparável com TTR global..."
    rbd block add "Compressor_RFM" -s "$SYS" \
        --model repairable_failure_modes \
        --failure-process competing_modes \
        --repair-process fixed_mttr \
        --ttr 6 \
        --repair-policy imperfect_kijima_i \
        --repair-effectiveness-q 0.35 \
        --feasibility 0.45 \
        --r-max 0.99 \
        --custo-pmm 45000 \
        --codigo-bom "CMP-RFM-001"
    rbd block connect "Compressor_RFM" -s "$SYS" --gate "G_ROOT"

    echo ""
    echo "[3/4] Adicionando modos competitivos..."
    rbd block mode-add "Compressor_RFM" -s "$SYS" \
        --name "Falha_Selo" \
        --ttf 850,920,780,1010,890,950

    rbd block mode-add "Compressor_RFM" -s "$SYS" \
        --name "Falha_Mancal" \
        --ttf 1300,1450,1180,1520,1360,1480

    echo ""
    echo "$SUBSEP"
    echo " Calc analítico base — modos competitivos"
    echo "$SUBSEP"
    rbd calc "$SYS" --t 1000 --bx 10 --curve 500,1000,2000,4000

    echo ""
    echo "$SUBSEP"
    echo " Sumário — model_type, failure_process e repair_process"
    echo "$SUBSEP"
    rbd summary "$SYS" --t 1000

    echo ""
    echo "[4/4] Simulação RAM — reparo global após falha por modo..."
    echo "$SUBSEP"
    rbd simulate "$SYS" \
        --T 5000 \
        --n-sim 100000 \
        --n-points 50 \
        --workers 5 \
        --seed 42

    echo ""
    echo "$SUBSEP"
    echo " Relatório PDF"
    echo "$SUBSEP"
    rbd report "$SYS" --t 5000 --n-sim 5000

    echo ""
    echo "✓ Cenário 13 concluído."
}

# =============================================================================
# EXECUÇÃO
# =============================================================================
echo ""
echo "$SEP"
echo " rbd-graph — Script de Validação"
echo " 13 cenários progressivos de confiabilidade e RAM"
echo "$SEP"
echo ""
echo " Cenário 1: Rolamento único          — métricas de confiabilidade"
echo " Cenário 2: Motor reparável          — Crow-AMSAA + BOCPD"
echo " Cenário 3: Bomba+Acoplamento+Motor  — disponibilidade série + RAM"
echo " Cenário 4: Filtro+(BombaA∥BombaB)+Válvula — topologia mista + RAM"
echo " Cenário 5: UPS 2-out-of-3           — k-out-of-n não idêntico"
echo " Cenário 6: Selo com modos de falha  — competing risks + censura"
echo " Cenário 7: Geradores em paralelo    — reparáveis redundantes"
echo " Cenário 8: Compressor_C101          — exemplo ARINC original"
echo " Cenário 9: Compressor_C101_Redundante — variação com instrumentação ∥"
echo " Cenário 10: Paralelo(3) + 2-out-of-4 + bloco final — série composta"
echo " Cenário 11: Série(3) exponencial conhecida — validação manual de R(t)"
echo " Cenário 12: Reparo perfeito/mínimo/Kijima — idade virtual RAM"
echo " Cenário 13: Reparável com modos de falha — modos competitivos + RAM"
echo ""
echo " Uso: bash criar_exemplo.sh [--cenario N] [--limpar]"
echo "$SEP"

case "$CENARIO" in
    1) run_cenario_1 ;;
    2) run_cenario_2 ;;
    3) run_cenario_3 ;;
    4) run_cenario_4 ;;
    5) run_cenario_5 ;;
    6) run_cenario_6 ;;
    7) run_cenario_7 ;;
    8) run_cenario_8 ;;
    9) run_cenario_9 ;;
    10) run_cenario_10 ;;
    11) run_cenario_11 ;;
    12) run_cenario_12 ;;
    13) run_cenario_13 ;;
    todos)
        run_cenario_1
        run_cenario_2
        run_cenario_3
        run_cenario_4
        run_cenario_5
        run_cenario_6
        run_cenario_7
        run_cenario_8
        run_cenario_9
        run_cenario_10
        run_cenario_11
        run_cenario_12
        run_cenario_13
        ;;
    *)
        echo "[ERROR] Cenário inválido: '$CENARIO'. Use 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13 ou omita para todos."
        exit 1
        ;;
esac

echo ""
echo "$SEP"
echo " Validação concluída."
echo ""
echo " Sistemas criados:"
echo "   VAL_C1_Rolamento  — componente único não reparável"
echo "   VAL_C2_Motor      — componente reparável Crow-AMSAA"
echo "   VAL_C3_BombaSerie — 3 reparáveis em série"
echo "   VAL_C4_Compressor — série com redundância paralela"
echo "   VAL_C5_UPS_Koon   — UPS 2-out-of-3 não idêntico"
echo "   VAL_C6_Selo_Modos — modos de falha competitivos"
echo "   VAL_C7_Geradores_Paralelo — reparáveis em paralelo"
echo "   Compressor_C101   — exemplo ARINC original"
echo "   Compressor_C101_Redundante — variação com instrumentação redundante"
echo "   VAL_C10_Paralelo_Koon_Serie — paralelo(3) + 2-out-of-4 + bloco final"
echo "   VAL_C11_Serie_Exponencial_Known — série(3) com R(t) conhecido"
echo "   VAL_C12_Reparo_Virtual_Kijima — políticas de reparo e idade virtual"
echo "   VAL_C13_Reparavel_Modos_Falha — reparável com modos competitivos"
echo ""
echo " Para limpar: bash criar_exemplo.sh --limpar"
echo "$SEP"
