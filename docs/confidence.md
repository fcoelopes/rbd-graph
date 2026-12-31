# Limites de confiança no motor

No Resultado, escolha Confiabilidade em sistemas mistos para ver R(t) sem restauração e a curva do sistema. Life Data mostra as faixas de R(t) e de h(t) ou ρ(T+t). O campo opcional confidence de /calc mantém as curvas originais. Os pares são limites inferior e superior. bands acompanha life_curve na mesma ordem com um par de confiabilidade e outro de taxa por ponto. A curva sistêmica em confidence.curve traz tempo, R e limites. Os intervalos são pontuais, sem cobertura simultânea da curva.

## Ajuste

IC bilateral nominal de 95% pelo método delta, na escala logit para probabilidades e log para taxas. Propagamos a inversa da informação observada do MLE com censura à direita independente, condicionada à distribuição selecionada. A escolha por AICc, erros de modelo e dependências entre ativos ficam fora. Para Crow-AMSAA, sob observação até a última falha em T, as coordenadas log Λ(T) e log β têm informação observada diagonal com n nas duas entradas. A idade observada é mantida fixa. A disponibilidade aproximada usa a intensidade atual e MTTR fixo. Não é a disponibilidade transiente.

Em cada gate, somamos variâncias dos filhos independentes ponderadas pelo quadrado da derivada parcial (diferença entre forçar sucesso e falha). É uma aproximação de primeira ordem. Valores de fronteira numérica, matrizes degeneradas, modos competitivos e ajustes sem confirmação de máxima verossimilhança podem ficar sem faixa. Se algum bloco não tiver informação utilizável, o sistema não recebe uma faixa parcial. Menos de dez falhas aciona um aviso visual, sem garantia de cobertura acima desse limiar. Com poucos eventos a aproximação pode ser fraca.

## Simulação

Em /simulate o nível é o da simulação. As faixas pontuais de disponibilidade e continuidade usam Wilson. Para a média de frações de tempo disponível independentes em [0,1], A_mean_ci usa o limite bilateral conservador de Hoeffding. A_p_lo e A_p_hi continuam sendo percentis de trajetórias. Esses IC medem somente precisão de Monte Carlo com parâmetros fixos.

A validação inclui variância exponencial analítica, votação 2 de 3, censura e um SYS_NHPP reconstruído com ajuste de vida feito sobre dados sintéticos. Não é um estudo de cobertura empírica.

## Escolha no painel

Após Calcular, abra Limites de confiança. Escolha Fisher Matrix (padrão) ou Likelihood Ratio, 90%, 95% ou 99%, bilateral ou unilateral. Aplicar aos dados salvos relê o RBD sem gravar snapshots, atualizar priors ou mudar TBFs. O resultado fica no painel até uma nova análise. Calcular usa novamente Fisher bilateral de 95%. Os limites do RAM continuam independentes. O controle de visibilidade atua nas curvas analíticas.

POST /systems/{system}/confidence aceita, por exemplo,

```json
{"t":120,"bx":10,"method":"lr","level":0.95,"side":"both","exposures":{"a":650}}
```

A exposição deve ser maior ou igual à soma dos TBFs do bloco Crow. A omissão indica término por falha. A presença indica um horizonte fixo escolhido independentemente das falhas. O tempo é operacional acumulado, não a duração da missão. Esta opção só afeta a análise atual. Em intervalos unilaterais a API conserva dois quantis auxiliares. Usar exclusivamente o índice 0 para lower e 1 para upper. Um par calculado com corte unilateral não é um IC bilateral do mesmo nível.

## Razão de verossimilhança

Para cada métrica escalar e tempo, o motor busca seus extremos dentro da região de perda de log-verossimilhança limitada a z²/2, com z normal do nível unilateral ou bilateral escolhido. O corte é de um parâmetro de interesse. Para o sistema, soma as perdas e avalia os gates com os parâmetros candidatos. Não combina extremos marginais. As famílias são fixadas no ajuste, com suspensões à direita independentes para vidas Weibull, exponenciais, normais e lognormais. A disponibilidade mantém o MTTR fixo. Modos competitivos e estimativas sem confirmação de MLE não recebem LR.

O SLSQP é local. Dois inícios para sistemas multibloco reduzem a dependência da partida, sem garantia global. Não há substituição silenciosa por Fisher se o limite falhar. Lacunas indicam limite indisponível. Pontos com taxa indefinida em zero são omitidos. O corte assintótico pode apresentar subcobertura com poucos eventos.

## Crow-AMSAA

Para n falhas nos tempos acumulados tᵢ até T, β̂ = n / Σ log(T/tᵢ), Λ̂(T) = n. O pivô 2nβ/β̂ tem distribuição qui-quadrado com 2(n−1) graus de liberdade quando T termina na enésima falha ou 2n para tempo fixo condicionado à contagem. No primeiro caso, 2Λ(T) tem lei qui-quadrado com 2n graus. No segundo, usamos os limites de Garwood da média de Poisson. Para ρ(T) = βΛ(T)/T, combinamos os limites das duas quantidades com Bonferroni. O painel diferencia ρ(T) da intensidade futura ρ(T+t) nas curvas de Fisher ou LR. Essas fórmulas pressupõem um único processo de potência observado desde a origem.

Referências de método

- Meeker e Escobar (1998), Statistical Methods for Reliability Data, Wiley.
- Rigdon e Basu (2000), Statistical Methods for the Reliability of Repairable Systems, Wiley.
- [ReliaSoft, comparação entre Fisher e LR](https://help.reliasoft.com/articles/content/hotwire/issue106/relbasics106.htm).
- [ReliaSoft, encerramento e viés de β](https://help.reliasoft.com/articles/content/hotwire/issue141/hottopics141.htm). Os pivôs aqui usam β̂ MLE sem correção.

A regressão usa uma reconstrução sintética 2 de 3 com dois eventos por Crow e doze tempos de vida em C para comparar faixas de /confidence. Um teste separado reproduz a missão condicional exportada com cinco eventos por Crow e C aos 100 h. A exportação não fornece os tempos e suspensões de C para validar seus limites reais.
