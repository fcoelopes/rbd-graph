# BCO no editor do RBD Graph

O objetivo é minimizar o custo incremental de uma única parada, sujeito a uma meta de confiabilidade para a missão. Os componentes são binários e independentes. Não há reparo durante a missão, efeito de carga, custos compartilhados nem limites de equipe. Para ativos reparáveis, o cenário representa a sobrevivência até a primeira falha após a parada. Essa métrica não mede disponibilidade.

## Executar pelo editor

1. Abra um RBD conectado, informe a missão em horas e escolha **Mais análises → Otimizar BCO**.
2. Informe a meta em percentual. Para cada TAG, preencha idade virtual em horas, forma β e escala η em horas. Estime ou valide esses parâmetros fora desta análise. Não há ajuste automático aos TTF.
3. Manter custa zero. Informe o custo da revisão e a fração q de idade que permanece após a revisão. Exemplo: q = 0,45 deixa 45% da idade anterior. Trocar zera a idade e mantém β e η. Custo vazio exclui uma ação, zero indica ação gratuita. CP e CF não são copiados automaticamente.
4. **Salvar RBD e otimizar** salva o canvas antes de analisar. A simulação não cria ordens nem altera os parâmetros reais dos ativos.
5. Exporte o JSON antes de fechar. A importação exige as mesmas TAGs, reaproveita as premissas e recalcula com a missão e a topologia do editor. O JSON não contém as conexões do RBD.

## Exemplo de bombeamento

Use 4.000 h e as TAGs abaixo. Construa as duas rotas compartilhando o mesmo quadro e a mesma válvula.

- Início → QGBT-01 → M-101A → B-101A → V-01 → Fim
- Início → QGBT-01 → M-101B → B-101B → V-01 → Fim

Importe [bco-pumping.json](examples/bco-pumping.json). Os dados são simulados. Para meta de 98%, o custo mínimo é R$ 40.200 e a confiabilidade é 98,02986%. Revise o quadro, o motor A e as duas bombas. Troque a válvula e mantenha o motor B.

## API e validação

POST /systems/{system}/bco recebe o formato do [exemplo](examples/bco-pumping.json), com meta entre 0 e 1 e seed opcional (42). Use a autenticação e o cabeçalho Idempotency-Key já adotados pela API. Para chamadas diretas com JSON exportado pela tela, envie apenas hours, target, components e opcionalmente seed. Os custos são comparados em centavos.

O motor calcula R(H|v) = exp((v/η)^β − ((v+H)/η)^β). Avalia série, paralelo e votação k de n com probabilidades distintas. Aceita até 100 componentes e 256 gates numa árvore sem repetições. A tela usa os ativos do diagrama atual. Para subsistemas externos expandidos com nomes qualificados, use a API com as TAGs expandidas. Redes não redutíveis a árvore exigem outro modelo.

A variante discreta BCO usa 48 abelhas e 120 ciclos. Cada abelha tenta alterar a ação de um componente. Ordenação por déficit de meta, custo e confiabilidade, seguida de retenção da elite, recrutamento e exploração. O plano de máxima confiabilidade inicializa a busca e permite detectar metas inviáveis.

| method | Interpretação |
|---|---|
| baseline | A configuração atual atende com custo zero |
| infeasible | A melhor combinação técnica não alcança a meta |
| exact | Até 100.000 combinações, busca exata após o BCO. A tela mostra ambos os resultados |
| bco | Apenas a solução heurística, sem garantia de mínimo global |

Testes: execute `PYTHONPATH=src python -m pytest tests/test_bco.py` e, em frontend, `npm test` e `npm run build`.
