---
name: rbd-react-flow
description: Crie ou adapte diagramas de blocos de confiabilidade (RBD) interativos em React Flow no padrão visual do RBD Studio. Use para replicar blocos, construir editores, representar sistemas em série, paralelo ou votação k de n e integrar propriedades de ativos. Use também quando o usuário pedir explicitamente o mesmo padrão de blocos em outro domínio.
---

# RBD React Flow

## Escolher o escopo

Preserve o projeto existente. Para reproduzir apenas o visual, extraia Unit, types, Handle e os estilos dos blocos de assets/app.jsx e assets/style.css. Restrinja o CSS ao contêiner do editor. Adapte os campos e ícones ao domínio. Não introduza Weibull ou custos em diagramas genéricos.

Para um editor completo, use assets/app.jsx, assets/style.css e assets/engine.js como código inicial. Copie assets/index.html para dist/index.html no projeto de destino. Use React e React DOM 19, @xyflow/react 12.9.3, lucide-react e esbuild. Em um projeto novo, instale as dependências e execute `npx esbuild app.jsx --bundle --minify --outfile=dist/app.js`. Sirva dist e teste o resultado. Em um aplicativo existente, reutilize o empacotador, adapte o ponto de entrada e mantenha os estilos do React Flow antes dos estilos locais.

## Montar o diagrama

1. Identifique a função requerida e os caminhos que a satisfazem. Se a capacidade ou a redundância mudar a lógica, confirme o requisito ou explicite a hipótese. Não deduza a lógica apenas da posição física.
2. Substitua o exemplo sample pela topologia solicitada. Use IDs estáveis independentes da TAG, type unit, data.kind start, part, gate ou end. Preserve s e t nos terminais do motor. Cada ligação tem id único, source e target. Represente um equipamento compartilhado uma única vez e ramifique suas conexões.
3. Encadeie série. Faça paralelo com bifurcação e convergência. Entradas comuns têm lógica OU. Use gate para exigir k entradas distintas funcionais. Para dois de três, ligue s a A, B e C, cada um ao mesmo gate com k=2, depois gate a t. Não duplique um sinal para preencher votos.
4. Posicione por níveis da esquerda para a direita, com 185–220 px entre colunas e 140–200 px entre centros de linhas. Centralize troncos entre ramais. Reserve espaço para rótulos longos. Mantenha nodeTypes estável fora do componente, ReactFlowProvider, fitView, fundo pontilhado, controles e arestas smoothstep.
5. Preserve cartões brancos de 147 px, raio de 10 px, contorno azul acinzentado, sombra discreta e portas de 11 px à esquerda e à direita. Use terminais escuros de 65 px com uma porta. Mostre ícone, TAG, percentual ou votação e ação textual. Destaque seleção em azul e intervenções em verde. Não dependa só da cor.
6. Permita arrastar, conectar, editar no inspetor, remover e salvar/reabrir JSON. Proteja terminais. Invalide o plano ao alterar a lógica, a missão ou os dados físicos. Mover blocos não deve mudar o cálculo.

## Validar

Verifique início e fim, ausência de ciclos, caminhos completos, IDs e TAGs únicos, votação válida e unidades coerentes. Teste seleção, movimento, ligação, exclusão e reabertura. Confira ausência de sobreposição e corte dos rótulos no navegador.

O motor de exemplo admite até 12 ativos e 24 nós, eventos independentes, sem reparos durante a missão. A busca discreta tem limite de trabalho. Não extrapole para standby, dependência ou carga variável. Use dados simulados identificados como tais. Se faltarem parâmetros reais, ofereça o desenho sem inventar resultados.

Compare o exemplo original com 4.000 h, meta 98%, 729 planos, 88,766% inicial e 98,030% após R$ 40.200. Para três itens independentes de R=0,9 em votação 2 de 3, espere 0,972. Informe o que foi testado e as limitações relevantes.
