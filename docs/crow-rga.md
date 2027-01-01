# Crow-AMSAA no RBD Studio

## Conferência com a ReliaSoft

Use o exemplo [Development Test Data](https://help.reliasoft.com/reference/reliability_growth_and_repairable_system_analysis/rg_rsa/crow-amsaa_nhpp.html) com 22 eventos. Os valores de referência estão em `tests/test_reliasoft_growth.py`.

1. Em um bloco reparável Crow-AMSAA, escolha **TTE** antes de colar a coluna de horas acumuladas. Confira 22 eventos e 620 h. No formato TBF, informe intervalos positivos na ordem cronológica. A troca de formato converte a tabela existente.
2. Deixe os TTRs vazios. Salve o bloco, calcule uma missão de 24 h e abra **Life Data**.
3. Abra **Limites de confiança**, use 0,90 bilateral e deixe a exposição vazia para encerramento na falha. Para encerramento por tempo, informe a exposição total de operação, incluindo a observação sem falha no fim. Essa alteração vale para a análise atual.
4. Confira β = 0,6142104, λ = 0,4239422, intensidade acumulada 22/620, intensidade instantânea 0,02179456/h, MTBF acumulado 28,18 h e inverso da intensidade 45,88 h.

Os dados salvos continuam em TBF. A API de criação e edição aceita `time_format: "tte"` com os tempos no campo `ttf`. Reabrir o bloco mostra intervalos. Históricos antigos acumulados por engano devem ser reinseridos a partir da fonte.

## Interpretação

O motor usa Λ(t) = λt^β e R(Δ | T) = exp[Λ(T) − Λ(T + Δ)]. O tempo de exposição é operacional. A aproximação de disponibilidade usa a intensidade no fim da observação. Sem duração de reparo, o sistema conserva R e as importâncias por confiabilidade. Simulação RAM requer um valor fixo ou uma série de reparos. Um valor representa MTTR fixo e dois ou mais permitem ajustar uma distribuição.

O ajuste do bloco usa máxima verossimilhança. A estimativa corrigida de β é (m − 1)β/n, com m = n para tempo fixo e m = n − 1 para falha terminal. O λ exibido ao lado é recalculado para esse β. O teste bilateral de tendência usa o pivô qui-quadrado sob β = 1. O teste de Cramér–von Mises é condicional, com 999 réplicas e reestimação, para 3 a 2.000 eventos interiores. A falha terminal determinística é excluída desses testes.

Os gráficos históricos usam bandas pontuais de Fisher em escala log. Os limites Crow no fim da observação usam qui-quadrado, com Bonferroni para a intensidade instantânea. O gráfico de previsão mostra falhas adicionais até metade da exposição observada, mantendo a mesma lei de potência. O painel R(t) mostra a missão desde a idade atual.

## Grupos e frotas

Em **Life Data**, abra **Ajuste independente**. O endpoint `POST /systems/analysis/crow` aceita `mode` e `rows`. As duas modalidades assumem encerramento por tempo e estimam parâmetros comuns sem criar eventos artificiais nem substituir o bloco.

- `grouped` recebe, por linha, fim do intervalo e contagem do intervalo desde o limite anterior. Comece em zero e inclua intervalos sem eventos. Exemplo `[[10,2],[20,6]]`.
- `multiple` recebe exposição de cada sistema seguida dos TTEs a partir da idade zero. Uma linha só com exposição representa zero falhas. Exemplo `[[100,14,42],[120,18,88],[95]]`.

A estimação maximiza a verossimilhança perfilada em 0,00001 < β < 100. Resultados na fronteira são recusados.
