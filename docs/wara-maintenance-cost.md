# Custo ótimo com reparo imperfeito (WARA∞ / Kijima II)

Integração incremental de Nguyen, Dijoux e Fouladirad (2016), *Analytical properties of an imperfect repair model and application in preventive maintenance scheduling*, DOI 10.1016/j.ejor.2016.06.026, seções 2–3 e tabelas 1–3.

## Uso no Studio

Em **Mais análises → Custo ótimo**, selecione o bloco. Nenhum novo campo ou migração: o cálculo usa `repair_policy`, `repair_effectiveness_q`, `ttf`, `custo_pmm` (Cp) e `corrective_cost` (Cf) já cadastrados. Exige 0 < Cp < Cf. Preserve a ordem dos TBF de um ativo reparável; não ordene nem misture populações de ativos.

- Reparo perfeito (q=0): método de renovação já existente.
- Kijima II (0<q<1): política estática (intervalo **desde a última intervenção**, PM ou CM), política de limite de falha (limiar de **idade virtual**, não cronológica) e operar até a falha. Usa o mesmo q para PM e CM, como no artigo, com q = 1 − rho.
- Bloco reparável com TBF: ajuste Weibull intrínseco por MLE condicional a q fixo, idade inicial zero, considerando os TBF cronológicos como falhas corretivas sucessivas. Não reutiliza o ajuste NHPP/Crow para inferir parâmetros GRP. Sem eventos preventivos identificados, essa é uma hipótese; não use históricos misturados. Não altera o ajuste ou as métricas RGA/RAM existentes. Para q=0, o ajuste equivale a Weibull de renovação.
- Bloco substituível com TTF: usa o ajuste de vida intrínseca já disponível (Weibull ou exponencial), interpretando TTF como vidas independentes de itens novos.
- Reparo mínimo, Kijima I e modelos reparáveis com modos competitivos não são cobertos por esta extensão. Não se usa silenciosamente a fórmula de renovação para esses casos. No PDF automático, blocos com custos e não calculáveis recebem uma nota de exclusão. Na análise individual, o backend retorna erro explicativo.

## Algoritmo

Em unidades normalizadas pela escala Weibull eta, com forma beta, escreva W=(A/eta)^beta e r=q^beta. O incremento de risco até a falha é E~Exp(1). Nos instantes das intervenções, W_next=r min(W+E, cap), onde cap=(W^(1/beta)+delta)^beta para a política estática e cap=s^beta para o limite. Sem PM, cap=∞; a distribuição estacionária é a série de exponenciais independentes ponderadas por r^k.

O núcleo em `src/rbd/wara_cost.py` aproxima a cadeia estacionária nos instantes de intervenção por uma malha em W, com projeção linear de massa da transição exponencial truncada (integrais analíticas). Calcula probabilidade condicional de CM e duração esperada via integração de sobrevivência. O custo médio de longo prazo é

    (Cp + (Cf-Cp)*P(CM)) / E[duração da intervenção à próxima intervenção em horas]

As esperanças usam a distribuição estacionária **de cada política**, e não apenas a distribuição sem PM. Com somente CM, o custo é Cf/E[X∞]. O tempo de manutenção é desconsiderado no denominador, conforme o artigo; não é custo por hora de calendário nem otimização de disponibilidade.

A busca logarítmica com refinamento dos mínimos locais usa uma cauda numérica derivada de W e de E, não um horizonte do usuário. Compara explicitamente com operar até a falha; para beta≤1 nenhuma PM reduz a intensidade. Repetição com malhas 128/256 exige diferenças relativas de custos ≤1%; margem de empate baseada na diferença numérica favorece a política estática mais simples. Isso não certifica um mínimo global nem constitui intervalo de confiança. Faixa numérica atual: 0,2≤beta≤100, 1e-12<q^beta<0,999; fora dela ou em caso de não convergência, a análise retorna erro. A curva mostra a política estática, mesmo quando o limiar de idade virtual é recomendado.

## Contrato e compatibilidade

GET /systems/{system}/maintenance-cost?block=Bomba (mesma rota). A resposta antiga permanece para renovação. Para WARA∞:

- `method=wara_infinity`, `recommended_strategy=static|failure_limit|run_to_failure`;
- `optimal_interval` somente para recomendação estática; `optimal_virtual_age` somente para recomendação de limite (este último **não** representa run-to-failure apesar do intervalo nulo);
- `static_interval`, `static_cost_rate`, `failure_limit_age`, `failure_limit_cost_rate`; intervalos/limiares nulos quando aquela alternativa não melhora a corretiva;
- `mttf` = E[X∞] sem PM (não vida de item novo); `weibull_beta`, `weibull_eta`, `repair_effectiveness_q`, `parameter_source`, `grid_relative_difference`;
- `minimum_cost_rate`, `run_to_failure_rate`, `savings_percent`, `curve` e `max_interval` preservam seus usos (curva/eixo referentes à política estática).

O legado `max_interval` positivo continua aceito, sem limitar a busca. O PDF indica a política correta e as alternativas, sem confundir limiar com intervalo.

## Validação e escopo

`tests/test_wara_cost.py`: 27 combinações das tabelas 1–3 (beta 1,5/3/4,5; rho 0,2/0,5/0,8; Cf/Cp 10/100/1000); tolerâncias explícitas por arredondamento e Monte Carlo da publicação. Testes de MLE com histórico sintético, caso exponencial, escala, custos salvos, integração e PDF. O cálculo clássico e a regressão Weibull++ continuam em `tests/test_maintenance_cost.py`.

Não inclui: ajuste conjunto/incerteza de q, PM histórica desconhecida, fatores distintos de PM/CM, paradas/custos produtivos, política dinâmica ou otimização global na topologia RBD. Essa última é uma etapa posterior; não some custos individuais e interprete como ótimo sistêmico.

Na reprodução das 27 configurações, os maiores desvios relativos frente aos custos publicados foram 0,436% (estática), 0,364% (limite de falha) e 0,655% (somente CM). Os valores do artigo são estimativas arredondadas, não resultados analíticos exatos.
