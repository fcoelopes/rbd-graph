# Diagnóstico de ajuste

Selecione o bloco no editor e clique em **Diagnóstico de ajuste** no painel de
propriedades. Para blocos com riscos competitivos, abra o diagnóstico de cada
modo. O diagnóstico usa os dados já salvos e não depende do horizonte da missão
nem das conexões do diagrama.

- Weibull 2P, exponencial 1P, normal e lognormal são comparadas pelo AICc.
  O ΔAICc é calculado em relação ao menor AICc, independentemente da escolha.
- AD* e o p-valor de bootstrap paramétrico (1.000 replicações, 5%) avaliam cada
  família individualmente. Uma não rejeição não comprova o modelo, e o p-valor
  não inclui ajuste pela seleção entre famílias. Sem mecanismo conhecido de
  censura, dados insuficientes ou sem MLE, o resultado é inconclusivo.
- A curva empírica usa 1 − Kaplan–Meier; falhas empatadas são contadas antes
  das suspensões. Os TTFs dos modos concorrentes são tratados como suspensões
  automáticas, exatamente como no motor. As curvas se limitam à observação.
- A opção automática é o comportamento anterior (AICc ou prior Bayesiano
  existente para um modo). A escolha manual fixa a família e reajusta os
  parâmetros com os dados vigentes, desativando o uso/atualização do prior
  enquanto estiver ativa. O prior anterior não é apagado. Diagnósticos são
  MLE, não avaliação do posterior; o fallback do fitter é identificado.
- A exponencial 1P usa a solução analítica MLE: taxa = número de falhas /
  soma de todos os tempos observados (incluindo suspensões). AICc e AD*
  são calculados nos parâmetros efetivamente utilizados.
- A seleção manual é salva na propriedade Neo4j `selected_distribution`
  do bloco ou do modo. Ausência da propriedade significa automático. A
  topologia, canvas e observações não são alterados; se a família deixar
  de estar disponível, o cálculo não muda silenciosamente de modelo.
- Crow-AMSAA, distribuição dos reparos e teste com censura de mecanismo
  conhecido não fazem parte desta revisão.

API: `GET /systems/{system}/blocks/{block}/fit-diagnostics` (opcional
`?mode=...`); `PUT` no mesmo endereço com `{"distribution":"weibull"}`
ou `{"distribution":null}` para restaurar a seleção automática. A escolha
é revalidada pelo servidor antes de persistir e invalida o resultado da
missão na interface.
