# Metas do BCO

Em Mais análises → Otimizar BCO, escolha Manutenção ou Alternativas de melhoria, o indicador, a duração e a meta em %. Em POST /systems/{system}/bco o campo target continua sendo uma fração. O campo objective é opcional.

| objective | Interpretação |
|---|---|
| reliability (padrão) | Probabilidade de sucesso do RBD sem restauração. Cada ativo que falha fica fora até o fim. |
| availability | Probabilidade de operar no instante final, inclusive após recuperação. |
| availability_mean | Esperança da fração da missão em operação. |
| continuity | Probabilidade de nunca perder a função do sistema. Reparos podem terminar enquanto a redundância sustenta a operação. |

Em continuidade, as colunas por ativo medem ausência de falhas individuais. A continuidade sistêmica é obtida pelo histórico conjunto de eventos. Uma parada seguida de recuperação elimina o sucesso nessa trajetória.

Na manutenção, o usuário define a idade e a preventiva conserva a fração q por Cp. No catálogo, manter um Crow-AMSAA usa a exposição acumulada dos TBFs. A proposta por Ci começa na idade zero com nova distribuição de vida e conserva a política e os tempos de reparo cadastrados. Os modos manual e contínuo ficam restritos à confiabilidade por não especificarem a dinâmica completa após a intervenção.

## Decisão sob simulação

Para os três indicadores com reparos, a triagem usa 800 trajetórias por plano e até 48 planos. Acima desse espaço usa busca por colônia de abelhas. A referência e até cinco finalistas são reavaliados com 8.000 trajetórias por plano e semente incrementada em um. Se a referência atender, o custo é zero. A decisão usa o menor custo entre planos reavaliados com limite inferior do intervalo de 95% igual ou superior à meta. Os intervalos são individuais, de Wilson para proporções e aproximação normal para tempo médio relativo. Não abrangem incerteza dos ajustes de vida nem corrigem comparações múltiplas. Não há garantia de ótimo global. O retorno unconfirmed não prova inviabilidade.

## Regressão SYS_NHPP

Teste reconstruído com históricos sintéticos, votação 2 de 3, 240 h e meta de 90%. A e B têm reparo mínimo. C é Weibull não reparável. Cada proposta experimental usa distribuição exponencial com taxa de 0,0002/h. Os Ci ilustrativos são R$ 2.000, R$ 1.000 e R$ 3.500 respectivamente. O teste de API em tests/test_sys_nhpp.py reduz as amostras para acelerar a regressão.
