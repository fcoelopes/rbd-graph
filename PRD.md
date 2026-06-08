# PRD — Revisão do Modelo RAM/RBD

## Objetivo

Revisar a arquitetura do projeto para separar com clareza:

- cálculo RBD analítico;
- simulação RAM;
- semântica de modelagem dos blocos;
- relatórios e CLI coerentes com essa separação.

O objetivo principal é permitir que a simulação RAM represente sistemas reais heterogêneos, com blocos reparáveis, substituíveis, não reparáveis e blocos com modos de falha, sem comprometer a simplicidade e a correção do cálculo analítico clássico.

## Problema

Hoje o projeto funciona bem para três casos principais:

- bloco não reparável como caixa preta;
- bloco não reparável com modos de falha competitivos;
- bloco reparável via Crow-AMSAA.

O problema é que a semântica do bloco ainda é inferida por flags e estrutura de dados, principalmente `repairable: bool`, `ttf`, `repair_times` e `failure_modes`.

Isso cria ambiguidades:

- um bloco não reparável pode ter `repair_times` para RAM, mas continuar não reparável no analítico;
- a simulação RAM deveria aceitar misturas, mas ainda depende de partes do builder analítico;
- o analítico exige homogeneidade, o que é correto para certas métricas, mas restritivo para RAM;
- reparável com modos de falha ainda não existe;
- relatórios podem misturar conceitos de confiabilidade e disponibilidade se a semântica do bloco não estiver explícita.

## Princípios

- O cálculo analítico deve continuar conservador e matematicamente limpo.
- A simulação RAM deve aceitar sistemas heterogêneos.
- A CLI deve pedir intenção de engenharia, não apenas flags soltas.
- O modelo interno deve separar processo de falha e processo de reparo.
- A compatibilidade com os comandos atuais deve ser preservada durante a transição.
- Mudanças devem ser incrementais, testáveis e reversíveis.

## Governança de Dados

Estudos RAM/RBD são artefatos técnicos auditáveis. Portanto, a CLI não deve oferecer exclusão física permanente de sistemas que possam conter estudos, snapshots, modos de falha ou resultados históricos.

Regra de produto:

- `rbd system delete` deve arquivar o sistema por soft delete;
- sistemas arquivados ficam fora dos fluxos normais da CLI e liberam o nome original para novos estudos;
- dados históricos devem ser preservados com metadados de arquivamento;
- hard delete é operação administrativa de manutenção, executada fora da CLI de usuário;
- cenários de teste podem ser removidos permanentemente por query Cypher controlada ou script administrativo interno.

Essa decisão evita que o usuário apague evidência técnica por acidente, mas ainda permite limpeza operacional do banco em ambientes de desenvolvimento e validação.

## Modelos de Bloco Desejados

### `non_repairable`

Bloco caixa preta com distribuição de vida ajustada por TTFs independentes.

Uso analítico:

- R(t), F(t), MTTF, Bx, hazard, importância.

Uso RAM:

- falha sorteada por distribuição de vida;
- sem reparo se não houver política RAM;
- pode ser tratado como indisponível definitivo no horizonte.

### `replaceable`

Item substituível. Analiticamente pode ser tratado como não reparável, mas na RAM retorna à operação após substituição/reparo.

Uso RAM:

- sorteia TTF;
- falha;
- sorteia TTR ou usa MTTR;
- renova o item e sorteia novo TTF.

### `failure_modes`

Bloco não reparável com modos de falha competitivos.

Uso analítico:

- cada modo ajusta sua distribuição;
- modos irmãos entram como censura competitiva;
- R_bloco = produto das sobrevivências dos modos.

Uso RAM:

- sorteia próximo evento por modo competitivo;
- registra modo causador;
- aplica política de reparo/substituição do bloco ou do modo.

### `repairable_crow`

Bloco reparável com TBFs sequenciais e TTRs, modelado por Crow-AMSAA/NHPP.

Uso analítico:

- disponibilidade;
- intensidade atual;
- beta;
- tendência;
- MTTR.

Uso RAM:

- sorteia eventos NHPP;
- após reparo, continua com tempo operacional acumulado.

### `repairable_failure_modes` futuro

Equipamento reparável com modos de falha próprios.

Esta fase exige definição adicional:

- Crow-AMSAA por modo ou processo competitivo global?
- TTR por modo ou TTR do equipamento?
- idade operacional global ou por modo?
- manutenção perfeita, mínima ou imperfeita?

## Roadmap por Esforço x Impacto

| Fase | Tema | Impacto | Esforço | Prioridade |
| --- | --- | --- | --- | --- |
| 1 | Introduzir `model_type` explícito | Alto | Baixo/Médio | Alta |
| 2 | Separar builder analítico e builder RAM | Alto | Médio | Alta |
| 3 | Formalizar `failure_process` e `repair_process` | Alto | Médio/Alto | Alta |
| 4 | Implementar políticas de reparo e idade virtual | Alto | Alto | Média/Alta |
| 5 | Adequar CLI e API aos novos modelos | Médio/Alto | Médio | Média |
| 6 | Revisar PDF/diagramas/summary por semântica | Médio | Médio | Média |
| 7 | Implementar `repairable_failure_modes` | Alto | Alto | Baixa inicialmente |

## Fase 1 — `model_type` Explícito

### Objetivo

Adicionar uma camada semântica explícita ao bloco, sem quebrar os comandos atuais.

### Proposta

Adicionar campo:

```text
model_type:
- non_repairable
- replaceable
- failure_modes
- repairable_crow
```

Durante a transição, inferir automaticamente:

```text
repairable=True                 -> repairable_crow
failure_modes não vazio         -> failure_modes
repair_times em bloco não rep.  -> replaceable
senão                           -> non_repairable
```

### Critérios de Aceite

- Blocos existentes continuam carregando.
- `rbd block add` atual continua funcionando.
- `summary`, `calc`, `simulate` e `report` mostram o `model_type`.
- Testes cobrem inferência de `model_type`.

## Fase 2 — Builder Analítico x Builder RAM

### Objetivo

Remover a dependência da simulação RAM em relação ao builder analítico homogêneo.

### Proposta

Criar:

```python
build_tree_analytic(raw)
build_tree_ram(raw)
```

O analítico mantém validações de homogeneidade.

A RAM aceita mistura de blocos, porque combina estados booleanos `up/down`.

### Critérios de Aceite

- `calc` continua rejeitando misturas inválidas para o analítico.
- `simulate` aceita sistema misto com blocos reparáveis, substituíveis e não reparáveis.
- Testes cobrem topologia mista.

### Status

Concluída na branch `review-builder-split`.

Implementado:

- `build_tree_analytic(raw)` mantém validações de homogeneidade.
- `build_tree_ram(raw)` aceita topologias heterogêneas para simulação por estados `up/down`.
- `build_tree(raw)` permanece como alias retrocompatível do builder analítico.
- Simulação RAM usa o builder RAM em validação, geração de specs e métricas finais.
- Fluxos analíticos usam explicitamente o builder analítico.
- Classificação do bloco no builder passa a respeitar `model_type` com fallback para flags legadas.

### Decisão BOCPD/RGA

- Snapshots de RGA continuam sendo a trilha histórica do modelo recalculado:
  `beta_crow`, intensidade, MTTF atual, disponibilidade e criticidade.
- BOCPD sobre métricas de snapshot (`beta_crow`, `criticality_importance`, etc.) é mantido para auditoria da evolução do modelo.
- BOCPD sobre `ttf` deve usar os TTFs persistidos no bloco, não uma lista avulsa passada na CLI.
- Para blocos `repairable_crow`, `ttf` representa TBF sequencial do ativo e é o sinal mais direto para mudança de regime de manutenção.
- Para blocos não reparáveis, BOCPD em `ttf` só deve ser interpretado como série temporal se os dados foram registrados nessa ordem operacional.

## Fase 3 — Processos de Falha e Reparo

### Objetivo

Separar o que causa falha do que restaura o bloco.

### Proposta

Representar internamente:

```text
failure_process:
- fitted_lifetime
- competing_modes
- crow_amsaa

repair_process:
- none
- replacement
- fitted_ttr
- fixed_mttr
- fallback_1h
```

### Critérios de Aceite

- Simulação RAM não depende mais de `repairable: bool` como decisão principal.
- Fallback de MTTR é explícito em resposta e relatório.
- TTR por bloco é usado corretamente em itens substituíveis.

### Status

Concluída na branch `review-failure-repair-process`.

Implementado:

- `failure_process` e `repair_process` derivados para blocos.
- Respostas de bloco expõem `failure_process` e `repair_process`.
- Resultados de `calc`/RGA expõem os processos de falha e reparo.
- Simulação RAM passa a decidir por `failure_process` e `repair_process`, não por `repairable` como regra principal.
- Bloco `non_repairable` puro usa `repair_process=none` e não recebe reparo silencioso.
- Item `replaceable` sem TTR explícito usa `repair_process=fallback_1h`.
- Item com um único TTR usa `repair_process=fixed_mttr` com tempo determinístico.
- Resposta de simulação, CLI e PDF mostram o processo/fonte de reparo por bloco.
- CLI `calc` e `summary` mostram processos de falha e reparo.

Decisão:

- Nesta fase, `failure_process` e `repair_process` são derivados e expostos, não persistidos como campos editáveis.
- Persistência declarativa fica para Fase 4/5, junto com política de reparo e idade virtual.
- Motivo: persistir agora aumentaria o risco de migração/semântica errada antes de fechar reparo perfeito, mínimo e imperfeito.

## Fase 4 — Políticas de Reparo e Idade Virtual

### Objetivo

Representar reparos perfeitos, mínimos e imperfeitos na simulação RAM.

Hoje a simulação se aproxima de uma renovação perfeita para itens substituíveis/reparados. Em cenários reais, isso pode superestimar disponibilidade e confiabilidade operacional quando o reparo não restaura o item ao estado de novo.

### Proposta

Adicionar uma política explícita de reparo:

```text
repair_policy:
- perfect_repair
- minimal_repair
- imperfect_kijima_i
- imperfect_kijima_ii
```

Adicionar parâmetro de efetividade:

```text
repair_effectiveness_q:
- q = 0      -> reparo perfeito
- q = 1      -> reparo mínimo
- 0 < q < 1  -> reparo imperfeito
```

### Kijima I

Modelo de idade virtual em que o reparo reduz parcialmente o dano associado ao intervalo/falha atual.

Uso esperado:

- equipamento sofre degradação acumulada;
- reparo reduz parte do dano recente;
- item não volta completamente a novo.

### Kijima II

Modelo de idade virtual em que o reparo atua sobre a idade virtual total acumulada.

Uso esperado:

- reparos afetam o histórico total de degradação;
- adequado para políticas em que cada intervenção rejuvenesce parcialmente o equipamento como um todo.

### Critérios de Aceite

- Simulação RAM mantém idade virtual por bloco quando a política exigir.
- `perfect_repair` reproduz o comportamento atual de renovação.
- `minimal_repair` preserva a tendência de envelhecimento operacional.
- Kijima I e II têm testes determinísticos com seeds fixas.
- Relatório e `method_note` mostram a política de reparo usada.
- CLI/API rejeitam `repair_effectiveness_q` fora de `[0, 1]`.

### Riscos

- Implementar Kijima sem fechar a interpretação dos dados pode gerar resultados enganosos.
- A política de reparo deve ser declarada pelo modelador; não deve ser inferida silenciosamente.
- Para blocos com modos de falha, será necessário decidir se a idade virtual é global ou por modo.

### Status

Concluída na branch `review-repair-policy-virtual-age`.

Implementado:

- Campos `repair_policy` e `repair_effectiveness_q` no contrato de bloco.
- Persistência em `Block` no Neo4j com fallback retrocompatível para blocos antigos.
- CLI aceita `--repair-policy` e `--repair-effectiveness-q`.
- API rejeita `repair_effectiveness_q` fora de `[0, 1]`.
- `perfect_repair` usa `q=0` e preserva a semântica de renovação.
- `minimal_repair` usa `q=1` e mantém a idade virtual acumulada.
- `imperfect_kijima_i` usa `V_n = V_{n-1} + q X_n`.
- `imperfect_kijima_ii` usa `V_n = q(V_{n-1} + X_n)`.
- Simulação RAM mantém idade virtual por bloco para processos `fitted_lifetime` e `competing_modes`.
- Resultado de simulação, CLI, PDF e `method_note` mostram política de reparo e `q`.
- Testes determinísticos cobrem as fórmulas de idade virtual e passagem de Kijima pela simulação.

Decisões:

- Para compatibilidade, blocos sem política persistida são tratados como `perfect_repair` com `q=0`.
- Em modelos Crow-AMSAA, a tendência NHPP continua sendo conduzida pelo tempo operacional acumulado do processo Crow; a idade virtual desta fase atua nos modelos de vida ajustada.
- Blocos com modos de falha ainda usam idade virtual global do bloco; idade virtual por modo fica para `repairable_failure_modes`.

## Fase 5 — CLI/API

### Objetivo

Dar ao usuário uma forma clara de declarar a intenção de modelagem.

### Proposta

Manter compatibilidade:

```bash
rbd block add Motor --repairable --ttf ... --repair-times ...
```

Adicionar forma explícita:

```bash
rbd block add Motor -s SYS --model repairable-crow --tbf ... --ttr ...
rbd block add Fonte -s SYS --model replaceable --ttf ... --ttr ...
rbd block add Selo -s SYS --model failure-modes
```

### Critérios de Aceite

- CLI atual segue válida.
- Novos comandos documentam a semântica.
- CLI alerta quando combinações ambíguas forem usadas.

### Status

Concluída na branch `review-cli-api-model-contract`.

Implementado:

- `failure_process` e `repair_process` agora fazem parte do contrato de criação de bloco.
- `failure_process` e `repair_process` são persistidos em `Block` no Neo4j.
- Leitura de blocos antigos mantém fallback retrocompatível por inferência.
- `list_blocks`, `append_block_ttf` e `load_graph` retornam os processos persistidos.
- Engine, summary, calc e simulação RAM respeitam processos persistidos no grafo.
- CLI aceita `--failure-process` e `--repair-process`.
- CLI aceita aliases semânticos `--tbf` e `--ttr`.
- CLI rejeita duplicidade `--ttf` + `--tbf` e `--repair-times` + `--ttr`.
- CLI alerta quando `--repair-times` sem `--model` for interpretado como `replaceable`.
- CLI rejeita combinações contraditórias, como `--model non_repairable` com TTR.
- API valida combinações de `model_type`, `failure_process`, `repair_process`, `repair_policy` e `repair_effectiveness_q`.
- Cenário 12 passou a usar o contrato explícito da Fase 5.

Decisões:

- Processos ausentes em dados legados continuam sendo inferidos para preservar compatibilidade.
- A declaração explícita prevalece quando persistida, desde que passe pela validação semântica.
- `failure_modes` ainda exige `repair_process=none`; reparável com modos de falha permanece para Fase 7.
- Kijima/minimal repair só é aceito quando existe processo de reparo real.

## Fase 6 — Relatórios

### Objetivo

Fazer PDF, summary e diagramas refletirem claramente se a análise é confiabilidade, disponibilidade ou RAM.

### Critérios de Aceite

- PDF não colore bloco RAM por R(t) quando a métrica central é A(t).
- PDF mostra curvas R(t) do sistema e dos componentes críticos para análises de confiabilidade.
- RAM mostra gráficos/tabelas de A(t), ENF e downtime quando houver simulação.
- Relatório mostra `model_type`, processo de falha e processo de reparo.
- Sistemas simulados sem TTR explícito destacam o fallback.

### Status

Concluída na branch `review-report-semantic-output`.

Implementado:

- PDF passa a definir contexto semântico do relatório: confiabilidade, disponibilidade ou RAM.
- Colorização RAM/disponibilidade usa escala própria de disponibilidade, não escala genérica de R(t).
- Capa recebeu resumo executivo com contexto, horizonte, métrica do sistema, componente mais crítico e resumo RAM.
- Métricas analíticas incluem quadro de componentes críticos por CI.
- Curvas R(t) analíticas selecionam componentes por criticidade, com fallback por pior R(t).
- Seção RAM inclui gráfico A(t)/R(t), tabela de curvas, M(t), ENF, downtime e política de reparo.
- Tabela analítica mostra `model_type`, `failure_process` e `repair_process`.
- Métricas coletadas para diagrama/relatório carregam processos persistidos.

Decisões:

- Em RAM, disponibilidade A(t)/A_sim é a métrica principal de cor e leitura executiva.
- R(t) em RAM permanece no relatório como confiabilidade operacional acumulada, mas não domina a cor dos blocos.
- Gráfico de taxa de falha continua fora do PDF por baixa legibilidade prática.
- Curvas de componentes críticos são exibidas apenas no contexto de confiabilidade analítica.

## Fase 7 — Reparável com Modos de Falha

### Objetivo

Permitir modelar equipamento reparável com modos de falha.

### Questões em Aberto

- O processo reparável é por modo ou por equipamento?
- A idade operacional reinicia após reparo?
- O reparo é perfeito, mínimo ou imperfeito?
- TTR é por modo ou global?

### Decisão Matemática da Implementação Inicial

Para a primeira versão de `repairable_failure_modes`, o equipamento é modelado como um bloco reparável com modos de falha competitivos:

- cada modo possui sua própria distribuição de tempo até falha;
- a próxima falha do equipamento é o menor tempo sorteado entre os modos;
- o modo causador é o modo que gerou o menor tempo;
- o reparo acontece no nível do equipamento, não no nível do modo;
- TTR, `repair_process`, `repair_policy` e `repair_effectiveness_q` são globais do equipamento;
- a idade virtual é global do bloco;
- após reparo, todos os modos voltam a competir a partir da idade virtual global atualizada;
- `perfect_repair`, `minimal_repair`, Kijima I e Kijima II seguem as fórmulas da Fase 4 aplicadas ao bloco.

Interpretação:

- o modelo responde à pergunta “qual modo derruba o equipamento primeiro?”;
- ele ainda não responde “qual política de reparo específica por modo?”;
- TTR por modo e idade virtual por modo ficam como evolução futura.

### Critérios de Aceite

- Modelo matemático documentado antes da implementação.
- CLI exige declaração explícita da política de reparo.
- Testes incluem caso com pelo menos dois modos reparáveis.

### Entrega

- `repairable_failure_modes` foi incorporado ao contrato de bloco.
- A criação de modos preserva o bloco como reparável quando esse modelo já foi declarado.
- A simulação RAM usa modos competitivos para definir a próxima falha do equipamento.
- As políticas de reparo da Fase 4 continuam globais ao equipamento.
- O cenário 13 do `criar_exemplo.sh` valida um equipamento reparável com dois modos competitivos.
- Evoluções futuras: TTR por modo, idade virtual por modo e persistência do modo causador da falha em resultados históricos.

## Spike — Benchmark Open-Source

Antes de reescrever partes estruturais da RAM, avaliar ferramentas open-source que podem servir como referência, inspiração ou dependência parcial.

### Objetivo

Evitar reinventar algoritmos ou representações já resolvidas por bibliotecas maduras, mantendo o projeto focado no diferencial: uma ferramenta RAM/RBD auditável, com CLI/API, dados próprios, modos de falha, Crow-AMSAA e relatórios.

### Ferramentas a Avaliar

| Ferramenta | Possível uso | Perguntas de avaliação |
| --- | --- | --- |
| PyRBD++ | Avaliação eficiente de topologias RBD mais complexas | Suporta topologias além de série/paralelo/k-out-of-n? A API permite integração? A licença é compatível? |
| pyrbd | Renderização de diagramas RBD em LaTeX/TikZ | Pode substituir ou inspirar o gerador visual atual? Gera diagramas legíveis para relatórios técnicos? |
| fiabilipym/fiabilipy | Modelos clássicos de confiabilidade e simulação | Há funções úteis para validação cruzada dos cálculos atuais? Suporta Weibull/Monte Carlo de forma aproveitável? |
| SimPy | Simulação RAM por eventos discretos | Vale substituir o loop próprio de eventos por uma engine DES madura? O ganho compensa a dependência? |
| se-lib | Engenharia de sistemas, RBD/FTA/simulação | Há abstrações reutilizáveis para árvores, simulação ou análise sistêmica? |

### Critérios de Avaliação

- licença compatível;
- maturidade do projeto;
- facilidade de instalação;
- cobertura por testes;
- clareza da API;
- suporte a topologias reais;
- capacidade de operar sem interface gráfica;
- integração com Python moderno;
- ganho real frente ao código atual.

### Entregáveis

- Documento curto `docs/open-source-benchmark.md` com achados.
- Um exemplo mínimo rodando para cada ferramenta promissora.
- Decisão explícita: integrar, usar como inspiração ou descartar.

### Prioridade

Executar esta spike entre a Fase 1 e a Fase 2.

Motivo: `model_type` é uma decisão interna necessária de qualquer forma. A escolha de reaproveitar bibliotecas externas pode influenciar principalmente o builder RAM, o simulador e a renderização.

## Sequência Recomendada

1. Implementar `model_type` com inferência retrocompatível.
2. Executar spike de benchmark open-source.
3. Criar builder RAM separado.
4. Reescrever `_build_block_specs()` para consumir `model_type`.
5. Ajustar `simulate_ram` para aceitar mistura real.
6. Introduzir `repair_policy` e idade virtual.
7. Implementar Kijima I e II para blocos compatíveis.
8. Atualizar CLI/API com `--model`, `--repair-policy` e `--repair-effectiveness-q`.
9. Revisar PDF/summary/diagramas.
10. Só então partir para `repairable_failure_modes`.

## Riscos

- Quebrar compatibilidade com sistemas já criados no banco.
- Misturar conceitos analíticos e RAM no relatório.
- Criar CLI excessivamente complexa.
- Usar política de reparo imperfeito sem dados suficientes para justificá-la.
- Implementar reparável com modos sem fechar a semântica matemática.

## Decisão Técnica

A revisão deve começar por semântica e arquitetura, não por mais flags de CLI.

Adicionar parâmetros sem um `model_type` explícito tende a aumentar a ambiguidade. O primeiro passo deve ser tornar o comportamento do bloco declarativo e auditável.

## Frontend — Evolução Incremental

### Objetivo

Criar uma interface web operacional para reduzir a dependência exclusiva da CLI sem antecipar complexidade de editor visual.

### Fase Inicial — Terminal API

Primeira entrega do frontend:

- página estática simples;
- campo para `API URL`;
- terminal para comandos HTTP;
- presets para comandos frequentes;
- histórico de comandos;
- renderização de JSON;
- suporte a download quando a API retorna PDF.

Exemplos de comandos suportados:

- `GET /systems`
- `POST /systems {"name":"S1"}`
- `DELETE /systems/S1`
- `GET /systems/S1/calc?t=1000&bx=10`
- `GET /systems/S1/report?t=1000`

### Critérios de Aceite da Fase Inicial

- Frontend roda localmente em `http://localhost:5173`.
- API aceita origem do frontend via CORS configurável.
- Docker Compose inclui serviço `frontend`.
- Nenhuma regra de negócio nova é criada no frontend.
- Usuário consegue acionar endpoints da API e visualizar respostas.

### Próximas Evoluções

1. Catálogo de sistemas com botões para abrir, criar e arquivar.
2. Formulários guiados para blocos, gates e modos de falha.
3. Visualização RBD usando grafo.
4. Execução de cálculo, simulação e relatório por telas dedicadas.
5. Simulações longas como jobs assíncronos com progresso e cancelamento.

### Autenticação

O frontend deve suportar login simples antes de evoluir para telas operacionais completas.

Decisão inicial:

- usuários persistidos em Postgres/TimescaleDB na tabela `app_users`;
- senha armazenada com PBKDF2-SHA256 e salt por usuário;
- API emite token JWT HS256;
- frontend armazena o token em `localStorage` e envia `Authorization: Bearer`;
- CLI pode enviar token via variável `RBD_AUTH_TOKEN`;
- proteção global da API é controlada por `AUTH_REQUIRED=true`.

Por compatibilidade com os scripts existentes, `AUTH_REQUIRED` começa desligado. Em ambiente de uso real, deve ser ligado junto com `JWT_SECRET` forte.
