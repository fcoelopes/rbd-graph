# Disponibilidade transiente e continuidade da missão

Use **Mais análises → Simular RAM**. A opção **Calcular** continua oferecendo a referência analítica sem restauração e a aproximação por intensidade atual. Os resultados RAM usam simulação por eventos discretos. Todos os ativos começam operantes. As vidas e os reparos dos blocos são independentes, sem fila de manutenção. Um ativo operacional continua exposto durante uma parada de outro ativo.

## Relógio de operação

Para Crow-AMSAA, a exposição inicial v é a soma dos tempos entre falhas registrados, sem uma exposição adicional desde a última falha. Se M(v) = λ v^β, o próximo intervalo operacional X satisfaz M(v+X) − M(v) = E, com E exponencial de média 1. O período de reparo não aumenta a idade operacional.

- Reparo mínimo conserva v+X e corresponde ao NHPP em tempo operacional.
- Reparo perfeito reinicia a idade em zero. Após o primeiro reparo o modelo é de renovação.
- Kijima I e II usam, respectivamente, v+qX e q(v+X). São extensões de idade virtual.
- Ativos sem retorno permanecem indisponíveis após a primeira falha.

## Saída de GET /systems/{system}/simulate

A_mean_curve estima a fração de trajetórias operantes em cada instante. availability_final é seu último ponto. blocks[].availability_curve apresenta a curva do bloco. A_mean integra os intervalos operantes completos de cada trajetória e divide pelo horizonte antes de tirar a média. A_p_lo e A_p_hi são percentis de trajetórias, não limites de confiança da média.

R_mean mede a fração de trajetórias que nunca perderam a função até cada instante. mission_success é o último ponto e uninterrupted_runs a contagem de sucessos. Toda transição sistêmica de operante para inoperante conta em ENF_system e é atribuída ao componente que provocou a parada em blocks[].system_stops. enf_individual soma as falhas dos ativos. A contagem de paradas independe da resolução da curva.

Os intervalos das duas curvas são pontuais de Wilson para o erro amostral da simulação. Não incluem incerteza dos ajustes ou da arquitetura.

## SYS_NHPP

A regressão usa a mesma reconstrução sintética da votação 2 de 3 descrita em sys-nhpp.md. Para a simulação, a e b recebem reparo mínimo e tempos de reparo exponenciais com as médias da fixture. O item c segue a Weibull da captura e não retorna.

Com 240 h, 50.000 trajetórias, 24 pontos, 2 workers, confiança de 95% e semente 42, A final foi 79,844%, A média 89,8534% e 1.636 missões terminaram sem interrupção (3,272%). Para reproduzir a sequência pseudoaleatória, mantenha o número de workers.

Uma verificação independente gerou os intervalos de indisponibilidade por inversão dos tempos acumulados de ocorrência em cada processo, adicionando as durações de reparo ao calendário. A primeira sobreposição entre dois intervalos de indisponibilidade interrompe a missão. Em 150.000 trajetórias com semente 734, A final foi 79,7733% e a probabilidade de missão sem parada foi 3,1367%.

Execute `PYTHONPATH=src python -m pytest tests/test_sys_nhpp.py`. A suíte também compara β=1 com o modelo exato de dois estados e reproduz uma interrupção entre pontos da curva.
