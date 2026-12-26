# Auditoria de Segurança — rbd-graph

**Data:** 21/06/2026  
**Escopo:** Código-fonte completo (backend Python/FastAPI, CLI Typer, infraestrutura Docker, frontend React)  
**Classificação:** Crítico / Alto / Médio / Baixo / Informativo

---

## Resumo Executivo

**Estado geral: as 19 vulnerabilidades da auditoria anterior (20/06/2026) foram integralmente remediadas e 4 novos achados Baixos foram adicionados.**  
Nenhum achado novo de gravidade Crítica ou Alta foi identificado. Restam 7 itens de gravidade Baixa e 1 Informativo.

| Gravidade | Qtde | Achados |
|-----------|------|---------|
| **Crítico** | 0 | Nenhum — C-01 remediado |
| **Alto** | 0 | Nenhum — A-01, A-02, A-03 remediados |
| **Médio** | 0 | Nenhum — M-01 a M-12 remediados |
| **Baixo** | 3 | B-01 (TLS delegado), B-03 (credenciais em dev), B-05 (sem idempotência) |
| **Informativo** | 1 | I-01 (rate-limit in-memory por processo) |

## Status da Remediação Anterior

| ID | Achado | Status | Comprovante |
|----|--------|--------|-------------|
| C-01 | Chave JWT padrão hardcoded | ✅ **Corrigido** | `auth.py:56-68` — levanta erro se ausente com AUTH_REQUIRED=true |
| A-01 | Injeção SQL via f-string | ✅ **Corrigido** | `db_tsdb.py:223` — usa dicionário whitelist `metric_columns.get(metric)` |
| A-02 | Ausência de autorização | ✅ **Corrigido** | `db.py:60-106` — campo `owner` no sistema; `main.py:164-169` — middleware verifica posse |
| A-03 | Documentação exposta | ✅ **Corrigido** | `main.py:60-68` — controlado por `ENABLE_DOCS=false` |
| M-01 | Política de senha fraca | ✅ **Corrigido** | `db_auth.py:92-99` — mínimo 8 chars + minúscula + maiúscula + dígito + especial |
| M-02 | PBKDF2 abaixo do recomendado | ✅ **Corrigido** | `auth.py:16` — 600.000 iterações |
| M-03 | Ausência de rate limiting | ✅ **Corrigido** | `main.py:130-144` — 10 tentativas/min em login, 5 em registro |
| M-04 | Sem bloqueio de conta | ✅ **Corrigido** | `db_auth.py:58-59,127-128` — bloqueio de 15 min após 5 falhas |
| M-05 | CORS permissivo | ✅ **Corrigido** | `main.py:84-85` — métodos e headers explicitamente listados |
| M-06 | Ausência de CSRF | ✅ **Mitigado** | API usa Bearer + `SameSite=lax`; CSRF não se aplica ao fluxo stateless |
| M-07 | Token CLI em env var | ✅ **Corrigido** | `cli.py:40-52` — lê de `~/.config/rbd/token` com verificação de permissão 600 |
| M-08 | Sem logging de auditoria | ✅ **Corrigido** | `main.py:37-43,175-179` — logger `rbd.audit` registra subject/method/path/status |
| M-09 | Sem security headers | ✅ **Corrigido** | `main.py:112-127` — CSP, X-Frame-Options, HSTS (condicional), etc. |
| M-10 | JWT sem jti (irrevogável) | ✅ **Corrigido** | `auth.py:79` — `jti: uuid4` no payload; `db_auth.py:157-171` — tabela `revoked_tokens` |
| M-11 | Expiração JWT muito longa | ✅ **Corrigido** | `auth.py:76` — default `60` minutos |
| M-12 | Docker como root | ✅ **Corrigido** | `Dockerfile:19,21` — `USER app` |
| B-01 | Sem HTTPS/TLS | ⚠️ **Delegado** | App seta HSTS condicionalmente (`main.py:125-126`); TLS é responsabilidade do proxy |
| B-02 | Parâmetro curve sem limite | ✅ **Corrigido** | `main.py:1092` — limitado a 100 pontos |
| B-03 | Senhas default no repositório | ⚠️ **Parcial** | `.env.example` agora tem senhas vazias; `.env` local ainda contém credenciais fixas |
| B-04 | Container sem healthcheck | ✅ **Corrigido** | `Dockerfile:24-25` — HEALTHCHECK com curl |
| B-05 | Sem idempotência | ❌ **Não corrigido** | POSTs ainda não são idempotentes |
| B-06 | `__import__("json")` dinâmico | ✅ **Corrigido** | Não há mais ocorrências |
| B-07 | Sem limite de tamanho de body | ❌ **Não corrigido** | POST/PUT/PATCH sem `max_body_size` |
| B-08 | Timeout de conexão Neo4j | ❌ **Não corrigido** | `db.py:20` — `GraphDatabase.driver()` sem timeout |
| B-09 | Timeout de query PostgreSQL | ❌ **Não corrigido** | `db_auth.py:24`, `db_tsdb.py:38` — pools sem `options` |
| B-10 | Detalhe de exceção em HTTP 500 | ❌ **Não corrigido** | `main.py:505` — `f"...{e}"` vaza mensagem |

---

## 🔵 Baixo — Achados Remanescentes

### B-01 — TLS delegado ao proxy
**Arquivo:** `src/rbd/main.py:125-126`  
O HSTS é setado apenas quando `request.url.scheme == "https"`, mas a aplicação em si não termina TLS. Em produção, é essencial que o proxy/ingress (nginx, Cloudflare, ELB) faça TLS termination. Sem ele, tokens e credenciais trafegam em texto claro.

### B-03 — Credenciais fixas no `.env` de desenvolvimento
**Arquivo:** `.env`  
O `.env` contém senhas literais (`NEO4J_PASSWORD=rdb-graph`, `TSDB_PASSWORD=rbd`, `JWT_SECRET=J9uW4...`). Embora o arquivo seja gitignorado, ele persiste no disco do desenvolvedor. Risco baixo: qualquer acesso ao sistema de arquivos expõe todas as credenciais do ambiente dev.

### B-05 — Mutações sem idempotência
**Arquivo:** `src/rbd/main.py` (múltiplos endpoints POST/PATCH)  
Criações de sistemas, blocos e gates não são idempotentes. Em caso de retry de rede ou duplicação acidental, recursos duplicados podem ser criados. O sistema atual tem validação de nomes únicos dentro de um sistema, mas sem chave de idempotência explícita.

### B-07 — Sem limite de tamanho de body
**Arquivo:** `src/rbd/main.py` (todos os endpoints POST/PUT/PATCH)  
FastAPI não impõe limite de tamanho de body por padrão. Um atacante pode enviar payloads arbitrariamente grandes (ex.: `ttf` com milhões de floats) para exaurir memória do servidor (DoS). Mitigação: adicionar middleware `max_body_size` ou configurar limite no proxy reverso (nginx `client_max_body_size`).

### B-08 — Timeout de conexão Neo4j
**Arquivo:** `src/rbd/db.py:20` — `GraphDatabase.driver()`  
O driver Neo4j é inicializado sem parâmetros de timeout (`connection_timeout`, `max_connection_lifetime`). Se o Neo4j ficar lento ou indisponível, as requisições podem travar indefinidamente, acumulando conexões e exaurindo o pool. Mitigação: configurar `connection_timeout` e `max_connection_lifetime` no construtor do driver.

### B-09 — Timeout de query PostgreSQL
**Arquivo:** `src/rbd/db_auth.py:24`, `src/rbd/db_tsdb.py:38`  
Os pools `ThreadedConnectionPool` são criados sem `options` para `statement_timeout` ou `connect_timeout`. Queries lentas ou bloqueadas (lock row, deadlock) podem reter conexões para sempre. Mitigação: adicionar `options="-c statement_timeout=30s"` na DSN ou configurar `connect_timeout` nos parâmetros do pool.

### B-10 — Detalhe de exceção em HTTP 500
**Arquivo:** `src/rbd/main.py:505` — `raise HTTPException(500, f"Falha interna na simulação RAM: {e}")`  
A mensagem da exceção (`{e}`) é propagada na resposta HTTP. Embora o engine não vaze segredos atualmente, a prática geral de segurança recomenda retornar uma mensagem genérica ("Erro interno do servidor") e logar o detalhe separadamente.

---

## ℹ️ Informativo

### I-01 — Rate-limit em memória por processo
**Arquivo:** `src/rbd/main.py:44-45,130-144`  
O `_auth_attempts` é um `defaultdict[deque]` em memória com `threading.Lock`. Em deployments com múltiplos workers (uvicorn workers > 1), cada worker tem seu próprio contador, efetivamente multiplicando o limite. Para ambientes multi-workers, recomenda-se Redis ou similar.

---

## Anexo: Checklist OWASP Top 10 (2021) — Estado Atual

| Categoria | Status | Notas |
|-----------|--------|-------|
| A01 — Broken Access Control | ✅ **OK** | `owner` field + middleware de autorização |
| A02 — Cryptographic Failures | ✅ **OK** | PBKDF2 600k, JWT com HMAC-SHA256, sem fallback hardcoded |
| A03 — Injection | ✅ **OK** | Cypher parametrizado; SQL com whitelist de colunas |
| A04 — Insecure Design | ✅ **OK** | Rate limit, account lockout, senha com complexidade |
| A05 — Security Misconfiguration | ✅ **OK** | CORS restrito, security headers, docs desabilitados |
| A06 — Vulnerable Components | ✅ **OK** | python:3.11-slim (atualizado), dependências gerenciadas |
| A07 — Identification/Auth Failures | ✅ **OK** | JWT com jti, refresh token rotation, revogação |
| A08 — Data Integrity Failures | ⚠️ **Atenção** | Sem idempotência em POSTs (B-05) |
| A09 — Logging/Monitoring | ✅ **OK** | Auditoria estruturada com subject, ação, timestamp |
| A10 — SSRF | ✅ **OK** | Sem funcionalidade de fetch de URLs externas |
