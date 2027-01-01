# Substituição preventiva por idade

Em Mais análises → Custo ótimo, selecione o bloco com Cp e Cf configurados. A missão do RBD não restringe o cálculo. O modelo assume ciclos independentes, substituição por item novo após falha ou ao atingir T, e custos por hora de operação. Exige 0 < Cp < Cf e vida média positiva finita. Não otimiza reparos imperfeitos ou disponibilidade.

O custo preventivo médio por hora é [Cp R(T) + Cf (1 − R(T))] / ∫₀ᵀ R(t) dt. Operar até a falha custa Cf / MTTF. A integração por trechos parte da mediana e subdivide por quantis. A busca expande a cauda até que a sobrevivência e a contribuição incremental se tornem desprezíveis. Abaixo de Cp / (Cf / MTTF), nem o limite inferior Cp / T compensa. Os mínimos locais detectados na malha logarítmica são refinados e comparados com a política corretiva. Ganhos relativos até 10⁻⁹ são tratados como empate a favor de operar até a falha. A busca é numérica e não certifica ótimo global para curvas arbitrárias. Falha de convergência da integração gera erro.

GET /systems/{system}/maintenance-cost?block=Filtro retorna policy, optimal_interval (horas ou null para run_to_failure), minimum_cost_rate, run_to_failure_rate, mttf e savings_percent. O parâmetro antigo max_interval é aceito se positivo e finito e ignorado no cálculo. Na resposta, max_interval indica o extremo do gráfico, e at_horizon_limit permanece falso. Atualize consumidores que presumiam uma idade sempre numérica.

A regressão do filtro de ar do Weibull++ usa a Normal já ajustada com média 4357,849993 h, desvio padrão 196,276345 h, Cp 1 e Cf 5. A troca em 3843,852 h custa 0,00026476627 por hora. Para reproduzir o valor, confira também a distribuição e os parâmetros selecionados pelo ajuste dos TTFs do bloco.

Para reparos imperfeitos Weibull/Kijima II, consulte [WARA∞](wara-maintenance-cost.md).
