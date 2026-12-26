# RBD Graph Terminal

Frontend estático mínimo para operar a API por comandos HTTP.

## Uso local

```bash
cd frontend
python3 -m http.server 5174
```

Acesse:

```text
http://localhost:5174
```

## Sintaxe

```text
GET /systems
POST /systems {"name":"S1"}
DELETE /systems/S1
GET /systems/S1/diagram?t=1000
GET /systems/S1/calc?t=1000&bx=10
GET /systems/S1/report?t=1000
```

O campo `API URL` aponta por padrão para `http://localhost:8000`.
