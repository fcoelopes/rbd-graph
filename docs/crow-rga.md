# Crow-AMSAA no RBD Studio

## Conferência com a ReliaSoft

Use o exemplo [Development Test Data](https://help.reliasoft.com/reference/reliability_growth_and_repairable_system_analysis/rg_rsa/crow-amsaa_nhpp.html) com 22 eventos. Os valores de referência estão em `tests/test_reliasoft_growth.py`.

1. Em um bloco reparável Crow-AMSAA, escolha **TTE** antes de colar a coluna de horas acumuladas. Confira 22 eventos e 620 h. No formato TBF, informe intervalos positivos na ordem cronológica. A troca de formato converte a tabela existente.
2. Deixe os TTRs vazios. Em **Encerramento do ensaio**, selecione **Failure Terminated**. Salve o bloco, calcule uma missão de 24 h e abra **Life Data**.
3. Em **Limites de confiança**, use 0,90 bilateral. Selecione a curva em **Gráfico**. Os intervalos e os testes de aderência ficam em seções expansíveis.
4. Confira β = 0,6142104, λ = 0,4239422, intensidade acumulada 22/620, intensidade instantânea 0,02179456/h, MTBF acumulado 28,18 h e inverso da intensidade 45,88 h.

Para um ensaio de duração fixa, escolha **Time Terminated** e informe a exposição operacional total. Exemplo: 700 h incluem 80 h sem falhas após o último evento. A missão começa em 700 h. A exposição pode coincidir com a última falha se o fim foi definido por tempo. O desenho de observação ainda altera a inferência. O campo `observation_end` da API recebe o total em horas. O valor nulo restaura o encerramento por falha. A escolha fica salva no bloco. Os blocos antigos continuam encerrados na última falha.

Os dados salvos continuam em TBF. A API de criação e edição aceita `time_format: "tte"` com os tempos no campo `ttf`. Reabrir o bloco mostra intervalos. Históricos antigos acumulados por engano devem ser reinseridos a partir da fonte.

## Interpretação

O ajuste histórico usa Λ(t) = λt^β. O tempo de exposição é operacional. A aproximação de disponibilidade usa a intensidade no fim da observação. Sem duração de reparo, o sistema conserva R e as importâncias por confiabilidade. Simulação RAM requer um valor fixo ou uma série de reparos. Um valor representa MTTR fixo e dois ou mais permitem ajustar uma distribuição.

O ajuste do bloco usa máxima verossimilhança. A estimativa corrigida de β é (m − 1)β/n, com m = n para tempo fixo e m = n − 1 para falha terminal. O λ exibido ao lado é recalculado para esse β. O teste bilateral de tendência usa o pivô qui-quadrado sob β = 1. O teste de Cramér–von Mises tem duas versões descritas abaixo. A falha terminal determinística é excluída desses testes.

Os gráficos históricos usam bandas pontuais de Fisher em escala log. Os limites de β e Λ(T) no fim da observação usam qui-quadrado. O gráfico de previsão mostra falhas adicionais até metade da exposição observada, seguindo o cenário escolhido. O painel R(t) mostra a missão desde a idade atual.

## Grupos e frotas

Em **Life Data**, abra **Ajuste independente**. O endpoint `POST /systems/analysis/crow` aceita `mode` e `rows`. As duas modalidades assumem encerramento por tempo e estimam parâmetros comuns sem criar eventos artificiais nem substituir o bloco.

- `grouped` recebe, por linha, fim do intervalo e contagem do intervalo desde o limite anterior. Comece em zero e inclua intervalos sem eventos. Exemplo `[[10,2],[20,6]]`.
- `multiple` recebe exposição de cada sistema seguida dos TTEs a partir da idade zero. Uma linha só com exposição representa zero falhas. Exemplo `[[100,14,42],[120,18,88],[95]]`.

A estimação maximiza a verossimilhança perfilada em 0,00001 < β < 100. Resultados na fronteira são recusados.


## Cenário da missão

Em Propriedades, escolha o cenário e salve o bloco. Recalcule o diagrama. A API aceita
`crow_scenario` em blocos Crow. Clientes antigos que omitem o campo ao editar preservam a escolha.

- `operational` é o padrão dos blocos legados. Reparo mínimo e continuidade do NHPP na idade operacional T.
- `rga_continued` prolonga a fase de ensaio sob a mesma tendência. Assim como em operação, R(Δ | T) = exp[Λ(T) − Λ(T + Δ)].
- `rga_frozen` fixa a configuração demonstrada. R(Δ | T) = exp[−ρ(T)Δ]. A previsão usa ρ(T)Δ falhas esperadas e a simulação RAM usa um processo homogêneo com essa intensidade.

As curvas históricas e o ajuste permanecem iguais. Em 24 h o motor do exemplo apresenta
59,4977% com continuidade e 59,2698% com intensidade fixa. O MTBF instantâneo é 1/ρ(T).
Somente sob intensidade constante esse valor representa também o tempo médio até a próxima falha.

## Inferência para eventos individuais

Em Life Data, abra **Intervalos de confiança**. Para n = 22, T = 620 h, por falha, IC bilateral de 90%,
o MTBF instantâneo tem limites de 30,7445 a 84,7972 h e ρ(T) de 0,01179 a 0,03253/h.
O campo `confidence.crow.intensity` agora usa os inversos dos limites Crow de MTBF.
O intervalo conservador anterior passa para `intensity_bonferroni` e Fisher log para `intensity_fisher`.
Por falha, a inversão usa a distribuição do produto de duas gamas independentes de formas n−1 e n.
Por tempo, usa a distribuição condicional de Bessel. Adotamos caudas inclusivas para a contagem discreta
com k = n para o limite inferior de MTBF e k = n−1 para o superior.

Em **Tendência e aderência**, a significância é independente do nível do IC.
O sentido estimado depende de β em relação a 1. Military Handbook usa 2Σ ln(T/tᵢ)
com 2m graus de liberdade e Laplace usa Z = √(12m)(média(tᵢ)/T − 1/2), com aproximação normal.
Ambos são bilaterais e excluem o evento final apenas por encerramento por falha.
No exemplo, m = 21 e os p-valores são 0,005875 e 0,005383.

A aderência Crow usa β corrigido e C² = 0,04928067. Os valores críticos vêm da tabela da
ReliaSoft para 1%, 5%, 10%, 15% e 20%. Interpolamos linearmente entre linhas e não extrapolamos
fora de 2 a 100 eventos no teste. Para m = 21 e 5%, o crítico interpolado é 0,2171.
A alternativa Monte Carlo mantém W² = 0,06100168 e p = 0,61, com 999 réplicas e reestimação
para 3 a 2.000 eventos. Não combinar esse p-valor com a estatística corrigida.
Os testes pressupõem tempos individuais e observação sem lacunas.

Referências
- [ReliaSoft, Crow-AMSAA Confidence Bounds](https://help.reliasoft.com/reference/reliability_growth_and_repairable_system_analysis/rg_rsa/crow-amsaa_confidence_bounds.html)
- [ReliaSoft, Crow-AMSAA NHPP](https://help.reliasoft.com/reference/reliability_growth_and_repairable_system_analysis/rg_rsa/crow-amsaa_nhpp.html)
- Rausand e Høyland, System Reliability Theory, 2ª ed., seções 7.4.4 e 7.4.5.

## Estudos de crescimento no editor

Abra **Mais análises → RGA**. O módulo usa os TBF do bloco Crow selecionado
convertidos em tempos acumulados, ou uma coluna manual de TTE em ordem cronológica.
Use ponto e vírgula, espaços ou quebras de linha entre tempos. A vírgula é decimal.
O estudo é temporário e não atualiza o diagrama, a configuração de missão ou os dados
salvos. Para ensaio por tempo, inclua a exposição sem falhas após o último evento.
Cada aba é uma análise independente. Não aplique a meta Crow convencional a dados
com janelas de observação ausentes ou misturando regimes de crescimento.

### Meta de MTBF

Compare o limite inferior unilateral do MTBF instantâneo com a meta, em horas.
O encerramento altera o pivô Crow. A projeção pontual usa
T_meta = T (meta / MTBF(T))^(1/(1−β)) quando β < 1 e a tendência continua.
Se o MTBF já atingiu a meta, o tempo adicional pontual é zero, mesmo que o
limite inferior ainda seja insuficiente. Uma intensidade fixa ou crescente não
alcança uma meta superior à estimativa atual. A curva mostra no máximo 5T.
O cálculo de prazo não estima o tempo necessário para uma demonstração estatística.

### Duane

A regressão por mínimos quadrados usa ln(t/N(t)) = ln(b) + α ln(t) nos tempos
distintos de falha. Empates usam a última contagem acumulada naquele instante.
MTBF acumulado = b t^α. MTBF instantâneo = b t^α/(1−α) quando α < 1.
Os pontos acumulados são dependentes. Interprete R² como medida descritiva.
A regressão usa todos os tempos distintos e exibe até 500 pontos no gráfico.
Compare α com 1−β do ajuste Crow por máxima verossimilhança.

### Mudança de inclinação

Informe a hora c da intervenção com base no histórico de engenharia.
O primeiro segmento inclui falhas em c. O segundo mantém a idade original.
São exigidas duas falhas em cada segmento. Para n1 falhas até c e n2 após c,
β2 = n2 / [n1 ln(T/c) + Σ ln(T/ti)] com a soma apenas sobre ti > c.
λ2 = (n1+n2)/T^β2. As curvas não são forçadas a coincidir em c.
A ferramenta não procura automaticamente uma ruptura nem testa causalidade.

### Lacunas

Use uma linha por intervalo (início, fim] em horas. Intervalos adjacentes são
permitidos. Omitir um período sem monitoramento é diferente de registrar uma
janela observada sem falha. Com encerramento por falha, a falha terminal precisa
permanecer observada. Para as janelas válidas (a,b], o ajuste perfilado usa
λ = n / Σ(b^β−a^β), com n eventos mantidos e 0,00001 < β < 100.
A quantidade esperada em cada lacuna é o incremento da função média ajustada.
Nenhum evento é imputado. A curva sem exclusão serve apenas para comparação.

### API e validação

POST `/systems/analysis/rga` recebe `events` (2 a 100.000 TTE), `end` (nulo para
encerramento por falha) e `mode`. Use `goal` com `target`, `confidence` e `frozen`,
`duane`, `slope` com `change`, ou `gaps` com até 100 pares em `gaps`.

Os exemplos da [ReliaSoft](https://help.reliasoft.com/reference/reliability_growth_and_repairable_system_analysis/rg_rsa/crow-amsaa_nhpp.html)
em `tests/test_rga_study.py` verificam o limite inferior de 10,8170 h em 300 h,
a intervenção em 400 h num ensaio de 660 h e uma lacuna de 500 a 625 h em 1.000 h.
Consulte também o [modelo de Duane](https://help.reliasoft.com/reference/reliability_growth_and_repairable_system_analysis/rg_rsa/duane_model.html).

## Etapa 4 — Crow Extended

Em Mais análises → RGA → Crow Extended, use os tempos acumulados de um bloco
ou informe os eventos de uma única fase. Associe cada evento a um modo.
A classe A fica sem correção, BC indica correção durante o ensaio e BD indica
correção adiada. Informe a efetividade esperada (FEF) em percentual uma vez
por modo BD. O estudo é temporário e não altera os parâmetros do diagrama.

POST `/systems/analysis/rga/extended` recebe `events` (TTE em horas), `codes`
(um código por evento), `modes` (objetos com `code`, `kind`, `action` opcional
e `fef` entre 0 e 1 apenas para BD) e `end` (tempo final T ou nulo para
encerramento por falha).

Com BC, a intensidade demonstrada é nβ/T. O padrão `estimator="corrected"`
usa β = (n − 1)/Σ ln(T/tᵢ) para encerramento por tempo e numerador n − 2
por falha. A opção `mle` usa n. Sem BC, assume-se intensidade constante n/T.

A intensidade potencial desconta Σ Nᵢ FEFᵢ/T pelos modos BD, contando todas
as ocorrências. A projetada soma à potencial a média simples dos FEF por modo
multiplicada pela taxa de descoberta mβᴅ/T. Para βᴅ usam-se apenas as primeiras
ocorrências dos m modos BD, com correção de viés. Exigem-se dois modos BD
distintos, ou três quando uma descoberta encerra o ensaio por falha.
Sem BD, as três estimativas coincidem. Cada MTBF é o inverso da respectiva
intensidade positiva. A projeção depende das efetividades assumidas.

A regressão em `tests/test_crow_extended.py` reproduz o exemplo
[Crow Extended da ReliaSoft](https://help.reliasoft.com/reference/reliability_growth_and_repairable_system_analysis/rg_rsa/crow_extended.html)
com 56 falhas em 400 h. Com β corrigido, o MTBF demonstrado é 7,8471 h
e o projetado é 11,2942 h. O exemplo interativo do painel é fictício.
