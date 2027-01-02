# Etapa 6 — Regressão de sobrevivência

Em **Histórico e versões → Regressão de sobrevivência**, escolha a versão,
as covariáveis, o modelo, a missão e dois perfis observados. Clique em
**Ajustar modelo**. O estudo é temporário e não muda a distribuição do bloco,
os snapshots, os priors ou a confiabilidade calculada no diagrama.

## Dados

Nos blocos com vidas independentes, use covariáveis por observação em cada
falha (F1, F2…) e suspensão (C1, C2…). Calcule o sistema para criar a versão.
Não há imputação nem descarte silencioso das leituras ausentes. Variáveis
constantes no bloco e séries temporais sem identificação individual não entram
automaticamente. Os TBF recorrentes do Crow e as listas de modos competitivos
não representam vidas independentes identificadas. Para estudar esses blocos,
forneça uma amostra adequada separadamente ou use o exemplo fictício.

CSV simples com cabeçalho e uma linha por vida. Evento 1 significa falha
e 0 significa censura à direita. Use horas e valores observáveis antes do
desfecho. O separador pode ser ponto e vírgula, tabulação ou vírgula.
Use ponto e vírgula com decimais brasileiros.

```csv
tempo;evento;carga;marca
120;1;85;A
180;0;75;B
240;1;70;A
```

Para Cox com covariáveis dependentes do tempo, use um identificador por
unidade e intervalos (início, fim]. Um evento encerra a unidade. Intervalos
devem estar ordenados e não se sobrepor. Na lacuna, a unidade fica fora do
conjunto em risco. As duas previsões mantêm os perfis escolhidos constantes.

```csv
id;inicio;fim;evento;carga
M1;0;100;0;72
M1;100;180;1;90
M2;0;200;0;80
```

Os trechos ilustram o formato e não são amostras suficientes para inferência.
O botão **Carregar exemplo fictício** traz 20 vidas com empates e censuras.

## Ajuste e limites

- Cox PH maximiza a verossimilhança parcial com empates de Efron e estima o
  risco basal acumulado por Breslow. Sem extrapolação além do maior tempo
  observado. A previsão permanece constante entre falhas.
- Weibull PH e Weibull AFT são parametrizações da mesma distribuição com
  forma comum k. O coeficiente PH é −k vezes o coeficiente AFT.
- AFT lognormal assume resíduos normais no logaritmo do tempo e σ comum.
- HR representa a razão de riscos instantâneos. TR representa a razão de
  quantis de vida. São efeitos ajustados por unidade, ou em relação à primeira
  categoria em ordem lexicográfica. O painel mostra erros padrão e IC de Wald
  de 95% das razões usando informação observada e método delta.
- Não compare diretamente a log-verossimilhança parcial de Cox com a completa
  dos modelos paramétricos. Verifique as hipóteses de proporcionalidade,
  independência entre unidades e censura não informativa. A ferramenta não
  valida automaticamente essas hipóteses nem estabelece causalidade.
- Limite de 10.000 registros e 12 coeficientes após expansão de categorias.
  Resultados instáveis podem ser recusados por falta de convergência ou
  informação insuficiente. O número de falhas deve superar o de coeficientes.

GET `/systems/{system}/blocks/{block}/versions/{version}/survival` obtém os
dados elegíveis. POST `/systems/analysis/survival` recebe `model`, `features`,
`rows`, `mission` e `profiles` (dois índices a partir de zero). Cada linha
usa `stop`, `event` e `values` em texto, com `subject` e `start` para intervalos.
O nome de apresentação `label` não integra o POST.

Os testes em `tests/test_survival.py` comparam os ajustes com CoxPHFitter,
CoxTimeVaryingFitter, WeibullAFTFitter e LogNormalAFTFitter do lifelines 0.30.3,
utilizado apenas para gerar as referências. O motor usa NumPy e SciPy.
