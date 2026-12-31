# Limites de confiança no motor

No Resultado, escolha Confiabilidade em sistemas mistos para ver R(t) sem restauração e a curva do sistema. Life Data mostra as faixas de R(t) e de h(t) ou ρ(T+t). O campo opcional confidence de /calc mantém as curvas originais. Os pares são limites inferior e superior. bands acompanha life_curve na mesma ordem com um par de confiabilidade e outro de taxa por ponto. A curva sistêmica em confidence.curve traz tempo, R e limites. Os intervalos são pontuais, sem cobertura simultânea da curva.

## Ajuste

IC bilateral nominal de 95% pelo método delta, na escala logit para probabilidades e log para taxas. Propagamos a inversa da informação observada do MLE com censura à direita independente, condicionada à distribuição selecionada. A escolha por AICc, erros de modelo e dependências entre ativos ficam fora. Para Crow-AMSAA, sob observação até a última falha em T, as coordenadas log Λ(T) e log β têm informação observada diagonal com n nas duas entradas. A idade observada é mantida fixa. A disponibilidade aproximada usa a intensidade atual e MTTR fixo. Não é a disponibilidade transiente.

Em cada gate, somamos variâncias dos filhos independentes ponderadas pelo quadrado da derivada parcial (diferença entre forçar sucesso e falha). É uma aproximação de primeira ordem. Valores de fronteira numérica, matrizes degeneradas, modos competitivos e ajustes sem confirmação de máxima verossimilhança podem ficar sem faixa. Se algum bloco não tiver informação utilizável, o sistema não recebe uma faixa parcial. Menos de dez falhas aciona um aviso visual, sem garantia de cobertura acima desse limiar. Com poucos eventos a aproximação pode ser fraca.

## Simulação

Em /simulate o nível é o da simulação. As faixas pontuais de disponibilidade e continuidade usam Wilson. Para a média de frações de tempo disponível independentes em [0,1], A_mean_ci usa o limite bilateral conservador de Hoeffding. A_p_lo e A_p_hi continuam sendo percentis de trajetórias. Esses IC medem somente precisão de Monte Carlo com parâmetros fixos.

A validação inclui variância exponencial analítica, votação 2 de 3, censura e um SYS_NHPP reconstruído com ajuste de vida feito sobre dados sintéticos. Não é um estudo de cobertura empírica.
