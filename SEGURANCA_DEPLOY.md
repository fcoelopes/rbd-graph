# Operação segura

## Ambiente local

O `docker-compose.yml` publica frontend, API e bancos somente em `127.0.0.1`. O HTTP local é para desenvolvimento. Mantenha `AUTH_REQUIRED=true` e use `.env` com permissão `600`; ele é ignorado pelo Git. `.env.example` contém apenas campos vazios para segredos. Para instalações novas, gere senhas e `JWT_SECRET` aleatórios antes de iniciar a stack.

Em 27/12/2026, as senhas dos bancos e o `JWT_SECRET` do ambiente local foram rotacionados, mantendo os volumes e os dados. Alterar apenas o `.env` de uma instalação com volumes existentes **não** altera senhas dentro do Neo4j ou PostgreSQL; faça a rotação nos bancos antes de mudar o arquivo.

## HTTPS em produção

Ainda não há domínio nem implantação de produção. Quando houver, configure o DNS do domínio e libere as portas 80 e 443 para o host. Defina `SITE_DOMAIN` para esse domínio e inicie com:

```sh
SITE_DOMAIN=seu-dominio.example docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

O Caddy termina TLS, redireciona HTTP para HTTPS e adiciona HSTS. O override ativa cookies `Secure` e limita CORS à origem HTTPS. As portas da API, frontend e bancos permanecem acessíveis somente pelo loopback no host. Verifique o certificado e as respostas HTTPS antes de disponibilizar a aplicação. Use um gerenciador de segredos no ambiente de produção e não distribua o `.env` local.

## Idempotência e tentativas de autenticação

Com `AUTH_REQUIRED=true`, toda mutação em `/systems` exige `Idempotency-Key` de 1 a 128 caracteres ASCII (`A-Z`, `a-z`, `0-9`, `.`, `_`, `:`, `-`). O frontend e o CLI geram uma chave nova por operação e reutilizam a mesma chave em repetição automática. Para repetir manualmente um comando CLI após timeout, use o mesmo `RBD_IDEMPOTENCY_KEY` nas duas execuções. A resposta concluída é preservada por 24 horas no PostgreSQL. Uma chave com conteúdo diferente recebe `409`; uma chave ainda pendente também recebe `409` e não executa a mutação novamente. Se uma operação falhar após alterar dados, investigue o resultado antes de remover manualmente a reserva pendente. As reservas pendentes não expiram automaticamente para evitar execução duplicada após falha do processo.

Login e registro usam o mesmo PostgreSQL para contar tentativas em uma janela de 60 segundos entre todos os workers. No Docker Compose, `TRUST_PROXY_HEADERS=true` usa o `X-Real-IP` definido pelo proxy local; não ative essa opção se a API estiver exposta diretamente a clientes não confiáveis.
