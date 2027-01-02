# Cenários operacionais por bloco

No editor, abra **Histórico e versões** no bloco, selecione a versão e ajuste um modelo em Eventos recorrentes ou na análise de sobrevivência. Selecione um perfil de partida, edite os valores e informe a duração da missão em horas. Clique em **Aplicar perfil e calcular RBD**. Para uma demonstração com dados sintéticos, use o exemplo de 10 motores em Eventos recorrentes. Confira se os dados de treinamento representam o ativo antes de interpretar qualquer projeção.

O painel compara o cadastro atual e o cenário na mesma topologia e duração. A referência usa a exposição cadastrada. O cenário usa a idade escolhida, portanto a diferença pode incluir mudanças de idade e de modelo. Para isolar o efeito da carga, mantenha o ajuste, a idade, a ordem e a missão iguais entre as execuções. O perfil é constante durante a missão.

É possível aplicar um perfil por bloco e combinar vários blocos. **Calcular cenário** refaz a análise. **Voltar ao cálculo original** remove os perfis e executa o cálculo usual. Os perfis são temporários, restritos ao editor atual. O diagrama é salvo antes do cálculo. O cenário não grava snapshot, não altera os tempos nem afeta RAM, custos ou outras análises.

## Interpretação

- Cox PH, Weibull PH, Weibull AFT e lognormal AFT estimam a sobrevivência até a missão para blocos não reparáveis simples. Cox fica limitado ao acompanhamento observado.
- NHPP estima as falhas esperadas pelo incremento da função média entre a idade inicial e o fim da missão. A probabilidade de zero falhas é a exponencial do negativo desse incremento. Em RGA congelado, a intensidade inicial permanece fixa. A disponibilidade aproximada usa 1/(1 + intensidade inicial × MTTR). Sem dados de reparo ou com intensidade indefinida, a disponibilidade fica indisponível.
- Andersen–Gill e PWP estimam a probabilidade de atravessar a missão sem a próxima falha pela base de Breslow. PWP exige a ordem da próxima falha. Use idade total no PWP total e tempo desde a última falha no PWP gap. A missão precisa estar coberta pelo acompanhamento do estrato. Esses ajustes não geram disponibilidade.
- O RBD pressupõe independência dos blocos. Para cada base disponível, Birnbaum mede a diferença entre forçar o bloco a funcionar e forçá-lo a falhar. A criticidade pondera essa diferença pela razão entre as probabilidades de falha do bloco e do sistema. As estimativas são pontuais.

## API

`POST /systems/{system}/conditional-rbd` recebe `mission` positiva e `profiles` com 1 a 50 blocos distintos. Cada item contém `block`, `study` (entrada completa do ajuste de sobrevivência ou recorrência), `values` (strings na ordem das covariáveis), `age` (padrão 0) e `order` (padrão 1). O servidor reestima os modelos com os dados fornecidos. A resposta contém `R`, `availability`, `components`, a referência `original` e diagnósticos por bloco em `profiles`.
