# SYS_NHPP e interpretação das métricas

Na análise **Calcular**, a presença de Crow-AMSAA habilita dois indicadores. O seletor no painel de resultados muda a base dos cartões, do gráfico de blocos e do ranking. A votação não muda.

- **R sem restauração** combina as sobrevivências dos blocos. Para Crow-AMSAA com idade operacional T, a contribuição é exp(−[M(T+t) − M(T)]), com M(u) = λ u^β. O bloco que falha fica fora até o fim da missão. A redundância ainda pode sustentar o sistema.
- **Disponibilidade estimada** combina 1/(1 + ρ(T) × MTTR) nos reparáveis com R(t) nos componentes que não retornam. A intensidade de falhas permanece congelada na idade observada. É uma aproximação estrutural. Para analisar o comportamento temporal com reparos, use a simulação RAM e examine as hipóteses do modelo.

O inverso da intensidade atual não é, em geral, a esperança do tempo restante até a falha. Nenhum dos dois indicadores analíticos calcula a probabilidade de uma operação ininterrupta com reparos durante a missão.

## Contrato da API

Em calc, R e F usam a missão sem restauração. A curva é de confiabilidade. availability é separado e metrics.availability_method identifica current_intensity_proxy. Cada componente fornece R_t. Os campos reliability_importance e availability_importance em metrics de cada bloco contêm birnbaum e criticality. O segundo par só se aplica quando há reparáveis.

Em uma árvore de ativos independentes, IB é a probabilidade sistêmica com o bloco forçado operacional menos a probabilidade com ele forçado indisponível. CI = IB × (1 − P_bloco)/(1 − P_sistema). Calculamos cada par com a mesma base no numerador e denominador. Quando P_sistema = 1 a convenção é retornar CI zero.

Os campos legados de importância em calc seguem metrics.metric_type. Em criteria, importance_basis identifica explicitamente a base do ranking. Os novos snapshots de confiabilidade gravam R e importância de confiabilidade. Registros anteriores permanecem inalterados.

## Regressão

Execute `PYTHONPATH=src python -m pytest tests/test_sys_nhpp.py -q`. O cenário usa dois históricos sintéticos compatíveis com os parâmetros arredondados da captura e fixa o ajuste Weibull de c. Os históricos originais são necessários para reproduzir a R real do ativo. O teste verifica a votação 2/3 por expressão independente, as duas bases, a resposta HTTP, os snapshots e o efeito de alterar somente o tempo de reparo.
