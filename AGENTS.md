# RBD Graph — instruções para agentes

Estas regras valem para todo o repositório, tanto no VSCode/WSL quanto em sessões remotas. Antes de editar, leia também as instruções mais específicas dos diretórios envolvidos.

## 1. Identifique a base e o trabalho paralelo

- Antes de cada tarefa, identifique a branch de destino indicada pelo usuário, a branch de trabalho, o upstream e o SHA de partida. Não presuma que a main contém o editor mais recente.
- Em um clone local, execute os comandos abaixo. Se estiver usando um conector GitHub, consulte as referências, commits e arquivos equivalentes diretamente no repositório.

```bash
git status --short --branch
git branch -vv
git fetch origin --prune
git log -1 --oneline --decorate
```

- Compare HEAD com a base remota escolhida. Examine os commits exclusivos de cada lado e os arquivos alterados desde o ancestral comum. Para uma branch com upstream, use também `git log --left-right --oneline HEAD...@{upstream}`.
- Atualize uma cópia limpa e apenas atrasada com `git pull --ff-only` após confirmar o upstream. Se houver divergência, examine os dois históricos antes de integrar. Não troque de branch em uma árvore com trabalho pendente.
- O GitHub não mostra alterações não publicadas do VSCode. Se outra sessão estiver ajustando a mesma área, combine os arquivos e a base com o usuário. Peça o SHA publicado ou um patch quando necessário. Enquanto isso, avance nas partes independentes.
- Antes de editar, informe a base, o escopo e os arquivos compartilhados que pretende tocar. Ao retomar uma tarefa, confira novamente a base.

## 2. Isole cada tarefa e preserve alterações alheias

- Use uma branch por tarefa e por agente, criada do commit confirmado. No mesmo computador, prefira um worktree por sessão. Não use a mesma branch para alterações paralelas sem coordenação explícita. Não publique diretamente na main sem autorização.
- Preserve alterações locais, inclusive arquivos não rastreados e mudanças já preparadas para commit. Não use reset destrutivo, clean, stash automático, descarte de arquivos, push forçado ou reescrita de histórico compartilhado para resolver divergências.
- Edite somente os trechos necessários. Não substitua arquivos inteiros a partir de cópias antigas, artefatos gerados ou outra branch. Releia a versão de destino antes de aplicar cada alteração em arquivo compartilhado.
- Trate página inicial, navegação, Editor.tsx, canvas, serialização, compilador de topologia, votação k de n (KooN), modelos e rotas da API como áreas compartilhadas. Havendo conflito semântico, preserve as duas funcionalidades e valide o resultado. Se a intenção for ambígua, interrompa apenas a parte conflitante e explique a decisão necessária.
- Não apague volumes, recrie bancos, altere credenciais ou sobrescreva sistemas reais para testar. Use dados de teste isolados.

## 3. Preserve a arquitetura e os diagramas

- Mantenha os algoritmos de confiabilidade e otimização em módulos Python independentes da interface. Separe os painéis React do editor. Integre por contratos explícitos e pequenas alterações nos pontos de entrada.
- A topologia vem das conexões e dos gates. Coordenadas, zoom e organização visual não alteram a lógica. Não converta silenciosamente junções, paralelos ou votações entre si.
- Preserve a página inicial e o fluxo de criação, edição e reabertura existentes na base escolhida. Não remova controles ou reverta uma reformulação para encaixar outra funcionalidade.
- Mantenha compatibilidade com diagramas salvos. Se o formato mudar, forneça leitura retrocompatível ou migração testada. Nunca salve automaticamente uma leitura incompleta que descarte nós, arestas ou parâmetros desconhecidos.
- Preserve TAGs, TTFs, suspensões, modos de falha, políticas de reparo, custos, Feasibility e R Max. Diferencie valor zero de campo ausente. Mantenha distintas a referência da missão, a condição com idade e as metas de melhoria.

## 4. Valide antes de entregar

Execute os testes pertinentes ao escopo. Para alterações que atravessam backend e frontend, rode ambos a partir da raiz.

```bash
PYTHONPATH=src python -m pytest tests -q
(cd frontend && npm test && npm run build)
```

- Para mudanças em topologia ou persistência, inclua testes de série, paralelo, junção, ramos desiguais, combinações aninhadas e KooN. Confira 1 de n como paralelo, n de n como série e 2 de 3 com probabilidades distintas. Verifique também k inválido e conexões ausentes.
- Abra uma fixture de versão anterior, organize, salve uma cópia e reabra. Compare nós, conexões, k, parâmetros e confiabilidade na mesma missão. Uma imagem visualmente correta não comprova equivalência.
- Para mudanças na interface, teste no navegador a página inicial, abertura do sistema, controles afetados, edição e cálculo. Verifique sobreposições, conexões perdidas e erros no console. Confirme que o frontend e a API executados correspondem à revisão testada.
- Para alterações no motor, use casos com resultado independente conhecido. Verifique os modos de manutenção e melhoria contínua quando afetados, inclusive meta já atendida e meta inviável.
- Se encontrar uma regressão, crie um teste que a reproduza e valide a correção. Registre testes não executados e limitações reais. Não alegue validação visual com base apenas no build.

## 5. Confira novamente antes de publicar

- Atualize as referências remotas e compare os SHAs com os registrados no início. Se a base ou a branch de destino avançou, examine o novo diff, reconcilie os trechos afetados e repita os testes pertinentes. Não publique sobre uma revisão desatualizada.
- Revise `git diff --check`, o diff preparado e a lista de arquivos do commit. Inclua somente mudanças da tarefa. No conector, confira o commit pai e use atualização condicional da referência com o SHA esperado, sem force.
- Prefira commits pequenos e revisão por pull request. Não faça merge de branches em andamento sem autorização. Informe branch, SHA, arquivos alterados, resultados de testes e pendências de integração para a outra sessão.
