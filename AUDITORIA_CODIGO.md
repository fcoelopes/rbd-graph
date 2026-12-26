# Auditoria de Código — rbd-graph

**Data:** 26/06/2026
**Analisados:** 14 arquivos (models.py, main.py, engine.py, engine_sim.py, db.py, db_tsdb.py, auth.py, db_auth.py, cli.py, diagram.py, report.py, snapshots.py, get_ttf.py, test_engine.py)

---

## Top 10 Achados Mais Impactantes

| # | Arquivo | Categoria | Severidade | Descrição |
|---|---------|-----------|------------|-----------|
| 1 | `models.py` | DRY | **Alta** | `BlockCreate.normalize_model_type` e `BlockUpdate.normalize_model_type` são ~90% idênticos (aprox. 60 linhas duplicadas) |
| 2 | `engine.py` | DRY | **Alta** | `build_tree_analytic`, `build_tree_ram`, `build_tree` são 3 nomes para exatamente a mesma implementação |
| 3 | `main.py` | DRY | **Alta** | Pattern `_require_system` + `db.load_graph` + `HTTPException` repetido ~12 vezes — poderia ser um decorador ou middleware |
| 4 | `models.py` | DRY | **Média** | `SystemCreate.name_required` e `SystemUpdate.name_required` validadores idênticos |
| 5 | `models.py` | DRY | **Média** | `FailureModeAppend.ttf_valid` e `BlockTTFAppend.ttf_valid` validadores idênticos |
| 6 | `cli.py` | DRY | **Média** | `_req` e `_get` duplicam lógica de renovação de token JWT |
| 7 | `db.py` | DRY | **Média** | `infer_block_model_type`/`infer_failure_process`/`infer_repair_process` chamados repetidamente em `load_graph` com mesmos argumentos |
| 8 | `engine.py` | DRY | **Média** | `_repair_mean` e `_repair_dist_str` percorrem mesmas distribuições com match idêntico |
| 9 | `engine_sim.py` | Optimization | **Média** | Imports pesados (`ProcessPoolExecutor`, `numpy`) dentro de `_run_chunk` em vez de module-level |
| 10 | `engine.py` | Optimization | **Baixa** | `_mttf` usa `np.linspace(0, t_max, 10_000)` em vez de `scipy.integrate.quad` |

---

## models.py

### DRY — Alta Severidade

**models.py:313-351 vs 410-448** — `BlockCreate.normalize_model_type` e `BlockUpdate.normalize_model_type` são quase idênticos. A diferença principal é que `BlockUpdate` não tem inferência condicional de `failure_process`/`repair_process` (sempre sobrescreve). Extrair para método compartilhado ou mixin.

```python
# Atual: 2 métodos de ~40 linhas cada, 90% duplicados
def normalize_model_type(self) -> "BlockCreate":  # 313
def normalize_model_type(self) -> "BlockUpdate":  # 410
```

### DRY — Média Severidade

**models.py:220-228 vs 234-242** — `SystemCreate.name_required` e `SystemUpdate.name_required` validadores idênticos.

**models.py:515-522 vs 529-535** — `FailureModeAppend.ttf_valid` e `BlockTTFAppend.ttf_valid` validadores idênticos.

### Optimization — Baixa Severidade

**models.py:138-151** — `Distribution.R` usa `match` em cada chamada (~µs por chamada). Para simulação RAM com milhões de chamadas, usar dict dispatch seria ~2-3× mais rápido.

### Syntax — Baixa Severidade

**models.py:590-592** — Três linhas em branco consecutivas (PEP8: no máximo 2).

---

## main.py

### DRY — Alta Severidade

**main.py:328-329, 343-346, 427-430, 496-498, 514-516, 541-543, 571-573, 610-612, 649-651, 688-690, 1125-1127** — O pattern `_require_system` + `db.load_graph` + `except ValueError` se repete **~12 vezes**:

```python
_require_system(system)
try:
    raw = db.load_graph(system)
except ValueError as e:
    raise HTTPException(400, str(e))
```

Sugestão: Criar decorador `@with_graph` ou função `_load_graph_or_400(system)` que unifica o pattern.

### Optimization — Baixa Severidade

**main.py:277-284** — `_select_reliability_chart_blocks` é chamado em apenas 1 lugar (report endpoint) mas é função module-level.

**main.py:1089-1101** — `_all_block_ttf_series` varre todos os gates toda vez. Se chamado múltiplas vezes, poderia cachear.

### Typing — Média Severidade

**main.py:1226-1228** — `_require_system` sem return type hint:

```python
def _require_system(name: str):  # → deveria ter -> None
```

### Syntax — Baixa Severidade

**main.py:789** — Comentário `# Tenta TimescaleDB primeiro` em português, mas ~90% dos comentários estão em português — consistente, mas mistura com docstrings em inglês.

---

## engine.py

### DRY — Alta Severidade

**engine.py:654-666** — Três funções que são wrapping idêntico:

```python
def build_tree_analytic(raw: dict) -> GateNode:
    return _build_tree(raw)

def build_tree_ram(raw: dict) -> GateNode:
    return _build_tree(raw)

def build_tree(raw: dict) -> GateNode:
    return build_tree_analytic(raw)
```

Manter apenas `build_tree` com alias semântico ou parâmetro `mode=`.

### DRY — Média Severidade

**engine.py:136-147 vs 150-161** — `_repair_mean` e `_repair_dist_str` percorrem exatamente as mesmas 4 distribuições:

```python
def _repair_mean(dist_type: str, params: dict) -> float:  # 136
def _repair_dist_str(rd: RepairDistribution) -> str:        # 150
```

Poderiam compartilhar uma função de dispatch por tipo de distribuição.

### DRY — Média Severidade

**engine.py:1382-1437** — `_init_prior_from_mle` contém 5 branches de distribuição que espelham a estrutura de `fit_bayesian_update` (1358-1383).

### Optimization — Média Severidade

**engine.py:202-210** — `_mttf` usa `np.linspace(0, t_max, 10_000)` para integração numérica. Para maior precisão e performance, usar `scipy.integrate.quad`:

```python
def _mttf(R_func) -> float:
    # Atual: O(n) com 10.000 pontos → erro ~0.1-0.5%
    # Sugerido: scipy.integrate.quad → erro ~1e-6, O(1) adaptativo
```

### Syntax — Baixa Severidade

**engine.py:683** — Variável `all_r` (shadowing de list comprehension `all_r` na linha 682)

### Typing — Média Severidade

**engine.py:202, 213, 230** — Funções sem type hints:

```python
def _mttf(R_func) -> float:       # R_func sem tipo
def _bx_life(R_func, bx: float)  # R_func sem tipo
def _hazard(R_func, t: float)    # R_func sem tipo
```

---

## engine_sim.py

### Optimization — Média Severidade

**engine_sim.py:606-610** — Imports pesados dentro de `_run_chunk`, executados a cada chunk:

```python
def _run_chunk(args: tuple) -> dict:
    import numpy as np
    from rbd.engine_sim import (
        _make_sampler, _make_repair_sampler_from_spec, _make_system_state_fn,
        _sample_lifetime_from_virtual_age, _virtual_age_after_repair,
    )
```

Mover para module-level. São imports padrão, não condicionais.

### DRY — Baixa Severidade

**engine_sim.py:475-588** — `_build_block_specs` processa blocos NR (505-557) e R (559-586) com estrutura similar. A criação do `_BlockSpec` para ambos poderia ser unificada.

### Optimization — Baixa Severidade

**engine_sim.py:1019** — `sorted({f"{sp.repair_policy}(q={sp.repair_effectiveness_q:g})" for sp in specs})` cria set só para ordenar (set perde ordenação). Usar `sorted(set(...))` ou diretamente `sorted(..., key=lambda ...)`.

### Typing — Média Severidade

**engine_sim.py:475** — `_build_block_specs` sem return type:

```python
def _build_block_specs(raw: dict) -> list[_BlockSpec]:  # OK, tem tipo
```

Nota: este está correto, mas a maioria das funções auxiliares em engine_sim.py não tem type hints.

---

## db.py

### DRY — Média Severidade

**db.py:364-377, 404-419, 820-845, 826-845** — `infer_block_model_type` + `infer_failure_process` + `infer_repair_process` são chamados repetidamente em `append_block_ttf`, `list_blocks`, e `load_graph` com os mesmos argumentos.

Sugestão: Criar helper `_infer_all(model_type, repairable, repair_times, failure_modes) -> tuple` que retorna os 3 valores de uma vez.

### DRY — Média Severidade

**db.py:720-929** — `load_graph` contém funções aninhadas `_prefixed_name`, `_load_single`, `_expand_systems` que poderiam ser module-level para testabilidade.

### Optimization — Baixa Severidade

**db.py:742-872** — `_load_single` executa 2 queries Cypher separadas (root gate + children). Poderiam ser combinadas em uma única query.

### Typing — Baixa Severidade

**db.py:224-233** — `create_block` tem 15 parâmetros — considerar usar `BlockCreate` Pydantic model diretamente.

---

## db_tsdb.py

### Optimization — Baixa Severidade

**db_tsdb.py:38** — `ThreadedConnectionPool(minconn=1, maxconn=5)` — pool inicia com 1 conexão. Para cargas altas de calc, pode ser bottleneck.

### Typing — Baixa Severidade

**db_tsdb.py:108** — `save_snapshots` retorna `bool` mas não tem docstring indicando que False não é erro.

---

## auth.py

### Optimization — Baixa Severidade

**auth.py:80-85** — `create_access_token` serializa header e payload duas vezes (no signing_input e no decode). Ineficiente, mas aceitável para operação não-crítica em termos de performance.

### Syntax — Baixa Severidade

**auth.py:23, 67** — Linha 23 com 160+ caracteres. Quebrar em múltiplas linhas.

---

## db_auth.py

### Syntax — Média Severidade

**db_auth.py:43-84** — `ensure_schema` tem race condition: duas threads podem criar as tabelas simultaneamente. Usar `CREATE TABLE IF NOT EXISTS` mitiga, mas `ALTER TABLE` em paralelo pode causar deadlock.

### Optimization — Baixa Severidade

**db_auth.py:78-79** — `DELETE FROM revoked_tokens` e `DELETE FROM refresh_tokens` executados em toda chamada de `ensure_schema`. Mover para job periódico ou trigger.

---

## cli.py

### DRY — Média Severidade

**cli.py:105-120 vs 123-135** — `_request` e `_get` duplicam lógica de renovação de token e headers. `_request` poderia ser refatorado para usar `_get` internamente ou vice-versa.

### DRY — Baixa Severidade

**cli.py:361-363, 485-487** — Validação `if ttf and tbf` duplicada em `block_add` e `block_update`.

### Optimization — Baixa Severidade

**cli.py:298-322** — `render_gate` função recursiva aninhada executada a cada chamada de `system_topology`. Definir como função module-level.

---

## diagram.py

### Optimization — Média Severidade

**diagram.py:1029-1101** — `collect_diagram_metrics` reconstrói a árvore (`build_tree_analytic`, `_collect_nodes`) e depois reconstrói o LayoutTree. Duas travessias completas da árvore para a mesma finalidade.

### DRY — Baixa Severidade

**diagram.py:47-54 vs report.py:50-55** — `_r_color` em diagram.py e `_color_for_r` em report.py são a mesma lógica com implementação diferente.

---

## report.py

### Optimization — Média Severidade

**report.py:122, 161, 205** — `os.environ.get("MPLCONFIGDIR")` verificado em 3 funções diferentes (`_reliability_curves_chart`, `_ram_curves_chart`, `_availability_curve_chart`). Extrair para helper `_setup_matplotlib()`.

### DRY — Média Severidade

**report.py:111-149, 152-194, 197-251** — Três funções de chart matplotlib com ~70% de código duplicado (setup, savefig, tight_layout, plt.close). Extrair boilerplate para um decorador ou factory.

---

## get_ttf.py

### DRY — Baixa Severidade

**get_ttf.py:57-97** — `calcular_metricas` tem branches que replicam a estrutura de `gerar_ttf`. Poderiam compartilhar um dict de configuração por distribuição.

### Syntax — Baixa Severidade

**get_ttf.py:149** — Loop `for sub in [weibull, exponencial, lognormal, normal, gamma]` adiciona argumentos comuns. Funciona, mas referências a variáveis locais indefinidas no escopo do if __name__ == '__main__' — são definidas acima, então é seguro, mas quebra análise estática.

---

## test_engine.py

### DRY — Média Severidade

**test_engine.py:424-440** — `_gate_with_R` recria `Distribution("exponential", ...)` para cada bloco quando o valor R é conhecido. Poderia usar `_override_r` diretamente, similar ao `_birnbaum` pattern.

### Optimization — Baixa Severidade

**test_engine.py:273-278** — Enumeração exata de 2^n estados (`1 << len(rs)`) para validação. Com n=5 é aceitável, mas documentar que não deve ser usado para n > 10.

---

## Resumo por Categoria

| Categoria | Total | Alta | Média | Baixa |
|-----------|-------|------|-------|-------|
| DRY | 18 | 3 | 9 | 6 |
| Optimization | 11 | 0 | 5 | 6 |
| Syntax | 6 | 0 | 1 | 5 |
| Typing | 5 | 0 | 3 | 2 |
| **Total** | **40** | **3** | **18** | **19** |

---

## Revisão dos achados — 26/12/2026

A lista detalhada acima contém **41 itens**; o total original de 40 no resumo não corresponde à soma dos itens descritos. A tabela abaixo registra a decisão para cada um. **Corrigido** indica mudança no código; **Descartado** indica que a premissa não se confirmou ou que a alteração proposta não traz ganho demonstrável.

| Arquivo | Achado | Status | Resultado |
|---|---|---|---|
| `models.py` | Normalização duplicada de `BlockCreate`/`BlockUpdate` | Corrigido | Lógica compartilhada em `_normalize_block_semantics`, preservando a diferença entre criação e atualização. |
| `models.py` | Validadores de nome do sistema duplicados | Corrigido | Base `_SystemName` compartilhada. |
| `models.py` | Validadores de TTF de append duplicados | Corrigido | Validação compartilhada em `_validate_append_ttf`. |
| `models.py` | `Distribution.R` com `match` | Descartado | Trocar `match` por dicionário adicionaria chamada indireta por avaliação; a alegação de ganho de 2–3× não veio acompanhada de benchmark. |
| `models.py` | Linhas em branco extras | Corrigido | Removidas. |
| `main.py` | Carregamento de grafo repetido | Corrigido | Helper `_load_graph_or_400` centraliza a verificação e a conversão de erro. |
| `main.py` | `_select_reliability_chart_blocks` no nível do módulo | Descartado | Escopo da função não afeta seu custo de execução e facilita teste isolado. |
| `main.py` | Cache em `_all_block_ttf_series` | Descartado | Cada chamada percorre o grafo uma vez; cache exigiria invalidação quando o grafo muda. |
| `main.py` | Retorno de `_require_system` sem tipo | Corrigido | Adicionado `-> None`. |
| `main.py` | Comentário em português entre docstrings em inglês | Descartado | Não há erro de sintaxe nem convenção única no projeto; reescrever o comentário não altera o comportamento. |
| `engine.py` | Três wrappers de construção de árvore | Corrigido | Uma implementação pública com aliases compatíveis. |
| `engine.py` | Distribuições repetidas em `_repair_mean`/`_repair_dist_str` | Corrigido | Formatação reaproveita `Distribution.__str__`; a média mantém fórmulas próprias. |
| `engine.py` | Branches de `_init_prior_from_mle` semelhantes aos do update | Descartado | Inicialização e atualização têm parâmetros e algoritmos diferentes; um dispatcher comum ocultaria essas diferenças. |
| `engine.py` | Integração de `_mttf` com 10.000 pontos | Corrigido | Integração adaptativa com `quad`. |
| `engine.py` | Suposto shadowing de `all_r` | Descartado | `all_r` é a lista de blocos reparáveis; não há redefinição por compreensão na região indicada. |
| `engine.py` | Tipos ausentes em funções de confiabilidade | Corrigido | `Callable[[float], float]` em `_mttf`, `_bx_life` e `_hazard`. |
| `engine_sim.py` | Imports repetidos em `_run_chunk` | Corrigido | Removidos os imports locais redundantes; os símbolos já estavam no módulo. |
| `engine_sim.py` | Construção de `_BlockSpec` para NR/R | Descartado | As entradas e o ajuste de reparo dos dois tipos são distintos; unificar o construtor criaria condicionais adicionais. |
| `engine_sim.py` | `sorted` sobre set | Descartado | `sorted({expr for ...})` já remove duplicatas e ordena; `sorted(set(...))` é equivalente. |
| `engine_sim.py` | Retorno de `_build_block_specs` sem tipo | Descartado | A assinatura já declara `list[_BlockSpec]`. |
| `db.py` | Inferência repetida do modelo de bloco | Corrigido | Helper `_infer_block_fields`; em `load_graph`, o tipo é calculado uma vez por bloco. |
| `db.py` | Funções aninhadas em `load_graph` | Corrigido | Helpers de carregamento e expansão extraídos para o módulo. |
| `db.py` | Duas consultas Cypher para raiz e filhos | Descartado | A consulta separada valida a cardinalidade da raiz antes da expansão; uma consulta combinada mais complexa não tem ganho comprovado. |
| `db.py` | `create_block` com 15 parâmetros | Descartado | A troca por `BlockCreate` alteraria a API interna usada por chamadas posicionais; não é falha funcional ou de tipagem. |
| `db_tsdb.py` | Pool começa com uma conexão | Descartado | `minconn=1` define conexões iniciais; `maxconn=5` permite crescimento sob carga. |
| `db_tsdb.py` | `save_snapshots` sem explicação de `False` | Descartado | A docstring já descreve que `False` significa TimescaleDB indisponível. |
| `auth.py` | Serialização JWT supostamente duplicada | Descartado | Header e payload são serializados uma vez cada; o token final reutiliza `signing_input`. |
| `auth.py` | Linha longa em `hash_password` | Corrigido | Codificação de salt e digest dividida em linhas legíveis. |
| `db_auth.py` | Corrida durante criação do esquema | Corrigido | Inicialização atômica do pool, lock local e advisory lock transacional no PostgreSQL; rollback em falha. |
| `db_auth.py` | Limpeza de tokens em cada `ensure_schema` | Corrigido | Limpeza retirada do DDL e executada oportunisticamente, no máximo uma vez por hora por processo, além de função pública para agendamento. |
| `cli.py` | Renovação de token duplicada em `_request`/`_get` | Corrigido | `_get` usa `_request`. |
| `cli.py` | Validação de aliases duplicada | Corrigido | Helper `_exclusive_aliases`. |
| `cli.py` | `render_gate` aninhada | Descartado | A função depende da topologia e do estado de visita da chamada; movê-la para o módulo não reduz a recursão. |
| `diagram.py` | Duas árvores construídas em `collect_diagram_metrics` | Descartado | A árvore do motor ajusta distribuições; a de layout calcula importância estrutural e desenho. Uma travessia única exigiria acoplar representações distintas. |
| `diagram.py`/`report.py` | Faixas de cor duplicadas | Corrigido | Paleta compartilhada em `reliability_palette.py`. |
| `report.py` | Configuração Matplotlib repetida | Corrigido | Helper `_setup_matplotlib`. |
| `report.py` | Finalização de gráficos repetida | Corrigido | Helper `_finish_chart` centraliza layout, imagem e fechamento. |
| `get_ttf.py` | Branches por distribuição em duas funções | Descartado | Geração aleatória e métricas teóricas usam operações diferentes; um dicionário não eliminaria a lógica específica. |
| `get_ttf.py` | Referências locais no loop de parsers | Descartado | As cinco variáveis são definidas antes do loop no mesmo escopo. |
| `test_engine.py` | Distribuição exponencial para R conhecido | Corrigido | Teste usa `_override_r` diretamente. |
| `test_engine.py` | Enumeração de 2^n estados | Corrigido | Comentário limita a técnica ao caso pequeno do teste (`n <= 10`). |

**Validação:** `AUTH_REQUIRED=false CORS_ORIGINS=http://localhost:5173,http://localhost:5174 uv run pytest -q` → 151 testes passaram. As variáveis isolam os testes da configuração local de `.env`. A mudança de DDL do PostgreSQL foi verificada por sintaxe e pela suíte, mas não houve servidor PostgreSQL disponível para teste concorrente integrado.
