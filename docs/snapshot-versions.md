# Versões, baselines e comparação de blocos

1. Calcule o sistema com a missão desejada. Selecione um bloco e abra **Histórico e versões**.
2. Em **Referência**, escolha a versão anterior à intervenção. Informe um nome e clique em **Fixar referência como baseline**. O nome é único por bloco, sem distinguir maiúsculas e minúsculas. Cada versão recebe no máximo um nome permanente.
3. Registre as novas ocorrências, ajuste a exposição se necessário e calcule novamente. Selecione a segunda versão em **Comparar com**.
4. Use **Reproduzir cálculo** para validar a versão de comparação. Para reproduzir a baseline, selecione-a na coluna de comparação. A ação não escreve parâmetros, priors, eventos ou novos snapshots.
5. **Exportar sistema e resultados** baixa o JSON da versão selecionada. Ele contém dados do sistema inteiro, inclusive anotações de falha e covariáveis. Trate-o como histórico operacional.

## Interpretação

A data de gravação, a exposição acumulada e a missão são grandezas distintas.
A diferença é comparação menos referência. Probabilidades usam pontos percentuais.
O traço significa que falta um valor ou que a comparação não é adequada.
O painel omite diferenças dependentes da missão quando os horizontes diferem,
da vida Bx quando os percentis diferem e de λ quando o β de Crow muda.
A intensidade Crow e seu inverso são avaliados na exposição observada.
Compare os parâmetros junto com a exposição e as mudanças de modelo.
Os contadores de classificações, ações e covariáveis descrevem o contexto salvo.
O motor atual não estima o efeito das covariáveis nem atribui causalidade às ações.

## Contrato de persistência

O cálculo normal grava uma versão compactada por sistema e execução no Neo4j.
Os snapshots dos blocos apontam para a mesma versão. O documento contém grafo
analítico efetivo, tempos, censuras, parâmetros e priors de entrada, missão, Bx,
pontos de curva, contexto FRACAS e covariáveis, identificação do motor e resultados.
A topologia é a usada na análise, sem posições, zoom ou restauração do editor.
Execuções consecutivas com documento idêntico não duplicam a série.
A série antiga continua disponível em histórico e no TimescaleDB quando habilitado.
Os snapshots anteriores à implantação não possuem entradas congeladas e não
são convertidos em versões reproduzíveis.

O SHA-256 verifica a integridade do documento original compactado após a descompressão.
O replay executa a versão instalada do motor e compara o resultado completo com
tolerância relativa de 1e-9 e absoluta de 1e-12. Uma mudança de ambiente é sinalizada
separadamente. Não há instalação automática de código ou dependências históricas.

## API

Rotas relativas a `/systems/{system}/blocks/{block}/versions`.

- GET na coleção lista resumos, do mais recente ao mais antigo.
- GET `/{id}` retorna entradas e resultados congelados, nome original e digest.
- POST `/{id}/baseline` recebe `{"name":"Antes da revisão"}`. Conflitos retornam 409.
- POST `/{id}/replay` retorna `matches`, `same_runtime` e o resultado recalculado.
