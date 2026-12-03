# 🎟️ Sistema de Ingressos

Sistema web para **venda e validação de ingressos de eventos**. Organizadores criam eventos e lotes de ingressos, clientes compram e recebem ingressos com QR Code único, e a entrada é validada por leitura do código (uso único).

O projeto é dividido em três partes: **banco PostgreSQL**, **API em FastAPI** e **frontend em HTML, CSS e JavaScript puro**.

| | Link |
|---|---|
| 🌐 Site | https://sistema-ingresso.onrender.com |
| 📖 Documentação da API (Swagger) | https://sistema-ingresso-api.onrender.com/docs |

> ⏳ O projeto roda no plano gratuito do Render. Se ficar parado, a primeira requisição pode levar cerca de 1 minuto para responder (o serviço está "acordando").

---

## ✨ Funcionalidades

**Cliente**
- Cadastro e login com autenticação JWT
- Busca e listagem de eventos publicados
- Compra de ingressos (até 10 por tipo)
- Tela "Meus ingressos" com o código QR de cada ingresso

**Organizador**
- Criação de eventos (nascem como `rascunho`)
- Criação e edição de tipos de ingresso (ex.: Pista, VIP), com preço e quantidade
- Publicação, cancelamento e exclusão de eventos
- Validação de ingressos na entrada
- Relatórios de vendas, receita, ocupação e entradas

**Regras de negócio**
- A compra é uma **transação única**: ou o pedido inteiro é gravado, ou nada é.
- `SELECT ... FOR UPDATE` trava os lotes, então duas pessoas **nunca compram o mesmo último ingresso** ao mesmo tempo.
- Cada ingresso tem um `codigo_qr` único (UUID) e só pode ser **usado uma vez**.
- Um evento só pode ser publicado se tiver pelo menos um tipo de ingresso.
- Eventos com ingressos vendidos não podem ser apagados, apenas cancelados.
- Rascunhos só são visíveis para o organizador dono.
- O **pagamento é simulado**: o pedido já nasce como `pago`.

---

## 🧱 Tecnologias

| Camada | Tecnologias |
|---|---|
| Backend | Python 3.13, FastAPI, SQLAlchemy 2, Pydantic v2, psycopg 3 |
| Autenticação | JWT (PyJWT) e hash de senha com bcrypt |
| Banco | PostgreSQL |
| Frontend | HTML, CSS e JavaScript (sem framework) |
| Hospedagem | Render (PostgreSQL, Web Service e Static Site) |

---

## 📁 Estrutura do projeto

```
sistema-ingresso/
├── backend/
│   ├── app/
│   │   ├── routers/
│   │   │   ├── auth.py          # cadastro, login e dados do usuário
│   │   │   ├── eventos.py       # eventos e tipos de ingresso
│   │   │   ├── pedidos.py       # compra de ingressos
│   │   │   ├── ingressos.py     # meus ingressos e validação do QR
│   │   │   └── relatorios.py    # relatórios do organizador
│   │   ├── config.py            # configurações (variáveis de ambiente)
│   │   ├── database.py          # conexão com o PostgreSQL
│   │   ├── deps.py              # usuário logado e controle de perfil
│   │   ├── main.py              # criação da API e CORS
│   │   ├── models.py            # modelos SQLAlchemy
│   │   ├── schemas.py           # entrada e saída da API (Pydantic)
│   │   ├── security.py          # hash de senha e JWT
│   │   └── utils.py             # fuso horário e formatação de datas
│   ├── .env.example
│   └── requirements.txt
├── database/
│   └── schema.sql               # criação das tabelas
└── frontend/
    ├── css/style.css
    ├── js/api.js                # comunicação com a API
    ├── index.html               # lista de eventos
    ├── login.html
    ├── meus-ingressos.html
    ├── painel.html              # painel do organizador
    └── relatorio.html
```

### Modelo de dados

`usuarios` → `eventos` → `tipos_ingresso`, e `usuarios` → `pedidos` → `ingressos` (cada ingresso aponta para um tipo de ingresso).

| Tabela | Conteúdo |
|---|---|
| `usuarios` | nome, e-mail, hash da senha, tipo (`cliente` ou `organizador`) |
| `eventos` | título, descrição, local, data, status, organizador |
| `tipos_ingresso` | nome, preço, quantidade total e vendida |
| `pedidos` | usuário, valor total, status |
| `ingressos` | pedido, tipo, `codigo_qr`, status (`valido`, `usado`, `cancelado`), `usado_em` |

---

## 🚀 Como rodar localmente

### Pré-requisitos

- Python 3.11 ou superior (testado com 3.13)
- PostgreSQL (local ou na nuvem)
- VS Code com a extensão **Live Server** (para o frontend)

### 1. Clonar o repositório

```bash
git clone https://github.com/LuizGustavo139/sistema-ingresso.git
cd sistema-ingresso
```

### 2. Criar o banco de dados

Crie um banco PostgreSQL vazio e rode o script `database/schema.sql` nele (pelo pgAdmin, usando o *Query Tool*, ou pelo `psql`):

```bash
psql -d NOME_DO_BANCO -f database/schema.sql
```

### 3. Configurar e rodar o backend

```bash
cd backend

# Ambiente virtual
python -m venv .venv
# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# Linux/macOS:
source .venv/bin/activate

# Dependências
pip install -r requirements.txt

# Variáveis de ambiente
cp .env.example .env     # no Windows: copy .env.example .env
```

Edite o `.env` com os seus dados (veja a tabela abaixo) e inicie o servidor **de dentro da pasta `backend/`**:

```bash
uvicorn app.main:app --reload
```

A API fica em `http://127.0.0.1:8000` e a documentação em `http://127.0.0.1:8000/docs`.

### 4. Rodar o frontend

Abra a pasta `frontend/` no VS Code e clique em **Go Live** (Live Server) no `index.html`. Ele abre em `http://127.0.0.1:5500`. Em ambiente local, o `js/api.js` usa automaticamente a API em `http://127.0.0.1:8000`.

---

## 🔐 Variáveis de ambiente

| Variável | Descrição | Exemplo |
|---|---|---|
| `DATABASE_URL` | Conexão com o PostgreSQL | `postgresql+psycopg://usuario:senha@host/banco` |
| `SECRET_KEY` | Chave secreta do JWT | gere com o comando abaixo |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Validade do token, em minutos | `60` |
| `CORS_ORIGINS` | Origens do frontend liberadas, separadas por vírgula | `http://127.0.0.1:5500,http://localhost:5500` |

Para gerar uma `SECRET_KEY`:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

> ⚠️ O arquivo `.env` **nunca** deve ir para o GitHub. Ele já está no `.gitignore`. Se uma senha ou chave for exposta, troque-a imediatamente.

Se a senha do banco tiver caracteres especiais (`@`, `:`, `/`, `#`, `%`), codifique-os na URL (ex.: `@` vira `%40`). Prefixos `postgres://` e `postgresql://` são convertidos automaticamente para `postgresql+psycopg://`.

---

## 📡 Endpoints principais

A lista completa, com exemplos e respostas de erro, está no [Swagger](https://sistema-ingresso-api.onrender.com/docs).

| Método | Rota | Quem acessa | Descrição |
|---|---|---|---|
| POST | `/auth/cadastro` | público | Cria uma conta |
| POST | `/auth/login` | público | Devolve o token JWT |
| GET | `/auth/eu` | logado | Dados do usuário |
| GET | `/eventos` | público | Lista eventos publicados (com busca e paginação) |
| GET | `/eventos/{id}` | público | Detalhes do evento |
| GET | `/eventos/meus` | organizador | Eventos do organizador, inclusive rascunhos |
| POST | `/eventos` | organizador | Cria evento (rascunho) |
| PATCH | `/eventos/{id}` | organizador | Edita ou publica (`{"status": "publicado"}`) |
| DELETE | `/eventos/{id}` | organizador | Apaga evento sem vendas |
| POST | `/eventos/{id}/tipos-ingresso` | organizador | Cria tipo de ingresso |
| PATCH / DELETE | `/eventos/{id}/tipos-ingresso/{tipo_id}` | organizador | Edita ou apaga tipo de ingresso |
| POST | `/pedidos` | logado | Compra ingressos |
| GET | `/pedidos/meus` | logado | Pedidos do usuário |
| GET | `/ingressos/meus` | logado | Ingressos do usuário |
| POST | `/ingressos/validar` | organizador | Valida o QR na entrada |
| GET | `/relatorios/eventos` | organizador | Resumo geral |
| GET | `/relatorios/eventos/{id}` | organizador | Relatório de um evento |
| GET | `/saude` | público | Verifica se a API está no ar |

### Fluxo de uso

1. O organizador se cadastra com `"tipo": "organizador"` e faz login.
2. Cria um evento, cria os tipos de ingresso e publica com `PATCH /eventos/{id}`.
3. O cliente se cadastra, faz login e compra em `POST /pedidos`:

```json
{
  "itens": [
    { "tipo_ingresso_id": 1, "quantidade": 2 }
  ]
}
```

4. Na entrada, o organizador envia o código do QR para `POST /ingressos/validar`:

```json
{ "codigo_qr": "cc86d473-37d5-4ca0-a2b0-33ebf6679272" }
```

A primeira leitura libera a entrada. Leituras seguintes do mesmo código retornam erro `409` (ingresso já utilizado).

---

## ☁️ Deploy no Render

O projeto usa três serviços na mesma região (Oregon), o que permite usar a URL **interna** do banco.

1. **PostgreSQL:** crie o banco e rode o `database/schema.sql` nele.
2. **Web Service (backend):**
   - Root Directory: `backend`
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - Variáveis: `DATABASE_URL` (Internal Database URL), `SECRET_KEY`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `CORS_ORIGINS` (incluindo a URL do frontend) e `PYTHON_VERSION`
3. **Static Site (frontend):**
   - Root Directory: `frontend`
   - Build Command: vazio
   - Publish Directory: `.`
   - Antes do deploy, ajuste `API_PRODUCAO` em `frontend/js/api.js` para a URL da API.

---

## ⚠️ Limitações conhecidas

- O pagamento é **simulado**; não há integração com gateway de pagamento.
- O relatório calcula a receita com o **preço atual** de cada tipo de ingresso. Se o preço mudar depois das vendas, o valor do relatório muda junto.
- No plano gratuito do Render, o backend "dorme" após inatividade e o banco PostgreSQL expira após cerca de 30 dias. Faça backup se os dados forem importantes.

---

## 🗺️ Ideias para o futuro

- Integração com gateway de pagamento real
- Leitura de QR Code pela câmera na tela de validação
- Envio do ingresso por e-mail
- Testes automatizados
- Migrações de banco com Alembic

---

## 👥 Autores

- **Luiz Gustavo**: [@LuizGustavo139](https://github.com/LuizGustavo139)
- **Mariana Abrantes**: [@marianaabb](https://github.com/marianaabb)