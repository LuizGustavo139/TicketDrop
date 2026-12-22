# 🎟️ TicketDrop

[![Testes](https://github.com/LuizGustavo139/TicketDrop/actions/workflows/testes.yml/badge.svg?branch=main)](https://github.com/LuizGustavo139/TicketDrop/actions/workflows/testes.yml)

Sistema web para **venda e validação de ingressos de eventos**. Organizadores criam eventos e lotes de ingressos, clientes compram e recebem ingressos com QR Code único, e a entrada é validada por leitura do código (uso único).

O projeto é dividido em três partes: **banco PostgreSQL**, **API em FastAPI** e **frontend em HTML, CSS e JavaScript puro**.

| | Link |
|---|---|
| 🌐 Site | https://ticketdrop-app.onrender.com |
| 📖 Documentação da API (Swagger) | https://ticketdrop-api.onrender.com/docs |

> ⏳ O projeto roda no plano gratuito do Render. Se ficar parado, a primeira requisição pode levar cerca de 1 minuto para responder (o serviço está "acordando").

---

## ✨ Funcionalidades

**Cliente**
- Cadastro com **confirmação de e-mail**: a conta só é criada depois de digitar o código de 6 dígitos enviado para o e-mail
- Login com autenticação JWT
- "Esqueci minha senha" com link de uso único, enviado por e-mail
- Busca por nome ou cidade, filtros por **categoria** (shows, teatro, cursos...) e **período** (hoje, fim de semana, próximos 7 dias, este mês) e botão "Carregar mais" (20 por vez). Os filtros ficam no endereço da página, então dá para compartilhar uma busca
- **Instalar como aplicativo** no celular ou computador (Chrome, Edge e Android mostram um convite; no iPhone, pelo menu Compartilhar → Adicionar à Tela de Início)
- Compra de ingressos, respeitando o limite por pessoa do evento. A partir do 2º ingresso da compra, informa-se o **nome de cada convidado**, que aparece no ingresso
- **Cupom de desconto** na compra, com o total atualizado antes de confirmar
- **Cancelar um ingresso** que comprou, até 24 horas antes do evento (a vaga volta para a venda)
- Aviso por e-mail se o evento for cancelado
- Página própria de cada evento (`evento.html?id=...`), com botões para compartilhar, enviar pelo WhatsApp, **adicionar à agenda** (arquivo `.ics` ou Google Agenda) e o local com link para o **Google Maps**
- **Avaliação do evento** por quem entrou (ingresso validado): nota de 1 a 5 e comentário opcional, com botão em "Meus ingressos". A média aparece na página do evento, na página do organizador e no relatório
- **Lista de espera** em eventos esgotados: quando abre vaga (cancelamento, mais ingressos ou um tipo novo), todos da lista recebem um e-mail, e quem comprar primeiro leva
- E-mail com os ingressos (resumo e códigos) logo depois da compra
- Tela "Meus ingressos" com o código QR de cada ingresso, agrupados por evento e separados em "Próximos" e "Passados, cancelados e transferidos" (os transferidos mostram para quem foram e quando)
- "Meus ingressos" funciona **sem internet** depois de aberto uma vez (os ingressos ficam guardados no aparelho e são apagados ao sair da conta)
- **Ingresso em PDF**: botão em cada ingresso e "Baixar todos em PDF" por evento, com QR Code, evento, data, local, tipo e nome do convidado. O PDF é gerado no próprio navegador (jsPDF, carregado só quando pedido e conferido por SRI)
- **Seguir organizadores**: na página pública, e receber um e-mail quando eles publicarem um evento novo
- **Transferir ingresso** para outra conta pelo e-mail: o QR Code antigo deixa de valer, quem recebe ganha um novo e é avisado por e-mail
- Página **"Minha conta"**: trocar o nome e a senha (com aviso por e-mail quando a senha muda)

**Organizador**
- Cadastro direto, **sem aprovação**: a conta de organizador já cria eventos. Quem se cadastrou como cliente pode virar organizador em "Minha conta"
- **Página pública** (`organizador.html?id=...`) com o nome, desde quando organiza, os próximos eventos e quantos já realizou. A página de cada evento mostra "Organizado por", com link para ela. Mostra quantos seguidores ele tem, e os seguidores recebem um e-mail na primeira publicação de cada evento
- Criação de eventos (nascem como `rascunho`), escolhendo **quantos ingressos cada pessoa pode ter** (de 1 a 10)
- Criação e edição de tipos de ingresso (ex.: Pista, VIP), com preço e quantidade, direto no painel (a quantidade não pode ficar abaixo do já vendido)
- **Período de venda** por ingresso (opcional): o lote abre e fecha sozinho nas datas marcadas, então dá para programar 1º e 2º lote
- **Cupons de desconto** por evento, em porcentagem ou em reais, com limite de usos e validade opcionais; dá para desativar e reativar
- Edição do evento (nome, descrição, local e data) numa janela no painel
- **Imagem de capa** do evento: escolhida ao criar ou na edição (também em eventos já publicados), reduzida no navegador antes do envio e exibida na lista e na página do evento
- Publicação, cancelamento e exclusão de eventos
- Eventos encerrados e cancelados ficam num bloco separado no painel
- Validação de ingressos na entrada, escolhendo o evento: placar ao vivo ("142 de 300 entraram"), últimas entradas e recusa de ingressos de outro evento
- Lista de compradores no relatório (nome, e-mail, tipo, valor, situação), com busca, filtro e CSV
- Relatórios de vendas, receita, ocupação e entradas (a receita usa o preço pago em cada venda e não inclui ingressos cancelados, que aparecem separados). Nos totais gerais, eventos cancelados não entram, mesmo que algum ingresso já tivesse sido usado na entrada

**Administrador** (aba "Administração")
- Visão geral: contas por perfil, eventos por situação, ingressos vendidos e receita total
- Contas: buscar, **desativar** (a pessoa não entra mais, os logins abertos caem e ela não recebe aviso de evento cancelado) e reativar
- Avaliações: **remover** um comentário ofensivo, direto na página do evento
- Eventos: ver todos e **cancelar um evento problemático** (os compradores são avisados por e-mail)

**Privacidade (LGPD)**
- Página "Privacidade e termos de uso", com link no rodapé de todas as páginas
- O cadastro exige aceitar os termos, e a data do aceite fica registrada
- **Foto de perfil** em "Minha conta": recortada e reduzida no navegador, com prévia para confirmar antes do envio. Aparece junto do nome da pessoa: na página do evento e na página pública (organizador), na lista de compradores, na validação da entrada e na administração. Ingresso de convidado não mostra a foto de quem comprou
- **Excluir minha conta** em "Minha conta": nome, e-mail e foto são apagados, ingressos de eventos futuros são cancelados e os registros de venda continuam, sem os dados pessoais
- O contato para assuntos de privacidade fica na constante `CONTATO` no fim de `frontend/privacidade.html`

**Segurança**
- Login bloqueado por 15 minutos depois de 5 senhas erradas no mesmo e-mail (ou 20 vindas do mesmo IP)
- Mesma resposta e mesmo tempo de resposta para "e-mail não existe" e "senha errada", para não revelar quem tem conta
- Link de redefinição de senha vale 30 minutos e uma única vez; no banco fica só o hash dele
- Trocar a senha encerra todos os logins abertos com a senha antiga
- Código de verificação do e-mail: vale 10 minutos, aceita 5 tentativas, pode ser reenviado a cada 60 segundos (até 5 por hora) e fica guardado só como hash (HMAC)

**Regras de negócio**
- A compra é uma **transação única**: ou o pedido inteiro é gravado, ou nada é.
- `SELECT ... FOR UPDATE` trava os lotes, então duas pessoas **nunca compram o mesmo último ingresso** ao mesmo tempo.
- Cada ingresso tem um `codigo_qr` único (UUID) e só pode ser **usado uma vez**.
- Um evento só pode ser publicado se tiver pelo menos um tipo de ingresso.
- Eventos com ingressos vendidos (mesmo que cancelados depois) não podem ser apagados, apenas cancelados.
- **Cancelar é definitivo**: os ingressos ainda não usados são cancelados e cada comprador recebe um e-mail. O evento não pode voltar a ser publicado.
- Um evento publicado vira **encerrado** automaticamente 12 horas depois do horário de início (e também não muda mais de situação).
- Cada pessoa pode ter no máximo o **limite por pessoa do evento** (de 1 a 10, escolhido pelo organizador; o padrão é 10), somando todas as compras (cancelados não contam). Vale também para quem recebe uma transferência.
- **Convidados:** em cada compra, só um ingresso pode ficar sem nome, o de quem compra. Os outros levam o nome do convidado, mostrado no ingresso, na lista de compradores e na validação da entrada. Ao transferir, o nome é apagado, porque o ingresso passa a ser de quem recebeu. Compras simultâneas da mesma pessoa são processadas uma de cada vez para o limite não ser driblado.
- **Cupom:** cada conta usa **um cupom por evento**, e o desconto vale em **um ingresso** (o mais caro da compra). Ele entra no preço desse ingresso, então a receita do relatório já considera o que foi pago. Compras simultâneas não passam do limite de usos.
- **Cancelamento pelo cliente:** só quem comprou pode cancelar (quem recebeu por transferência, não). Se todos os ingressos da compra forem cancelados, o uso do cupom também volta e a conta pode usar um cupom de novo.
- Rascunhos só são visíveis para o organizador dono.
- O **pagamento é simulado**: o pedido já nasce como `pago`.

---

## 🧱 Tecnologias

| Camada | Tecnologias |
|---|---|
| Backend | Python 3.13, FastAPI, SQLAlchemy 2, Pydantic v2, psycopg 3 |
| Migrações | Alembic |
| Testes | pytest (com PostgreSQL de verdade) |
| Autenticação | JWT (PyJWT) e hash de senha com bcrypt |
| Banco | PostgreSQL |
| Frontend | HTML, CSS e JavaScript (sem framework) |
| Hospedagem | Render (PostgreSQL, Web Service e Static Site) |

---

## 📁 Estrutura do projeto

```
TicketDrop/
├── .github/workflows/
│   └── testes.yml               # testes automáticos no GitHub
├── backend/
│   ├── app/
│   │   ├── routers/
│   │   │   ├── admin.py         # administração: resumo, contas e moderação de eventos
│   │   │   ├── auth.py          # cadastro, login, limite de tentativas e redefinição de senha
│   │   │   ├── eventos.py       # eventos e tipos de ingresso
│   │   │   ├── avaliacoes.py    # avaliação dos eventos
│   │   │   ├── cupons.py        # cupons de desconto
│   │   │   ├── lista_espera.py  # lista de espera de eventos esgotados
│   │   │   ├── organizadores.py # página pública do organizador
│   │   │   ├── pedidos.py       # compra de ingressos
│   │   │   ├── ingressos.py     # meus ingressos e validação do QR
│   │   │   └── relatorios.py    # relatórios do organizador
│   │   ├── cli.py               # comando para criar o primeiro admin
│   │   ├── config.py            # configurações (variáveis de ambiente)
│   │   ├── database.py          # conexão com o PostgreSQL
│   │   ├── deps.py              # usuário logado e controle de perfil
│   │   ├── main.py              # criação da API e CORS
│   │   ├── models.py            # modelos SQLAlchemy
│   │   ├── schemas.py           # entrada e saída da API (Pydantic)
│   │   ├── email.py             # envio de e-mail (Brevo, SMTP ou terminal)
│   │   ├── security.py          # hash de senha, JWT e códigos
│   │   ├── vendas.py            # regras de cupom e devolução de vagas
│   │   └── utils.py             # fuso horário e formatação de datas
│   ├── migrations/              # migrações do banco (Alembic)
│   ├── tests/                   # testes automatizados (pytest)
│   ├── alembic.ini
│   ├── .env.example
│   ├── .env.test.example        # banco local para os testes
│   ├── requirements.txt
│   └── requirements-dev.txt     # + pytest e httpx2
├── database/
│   └── schema.sql               # visão do banco completo (referência)
└── frontend/
    ├── css/style.css
    ├── js/api.js                # comunicação com a API
    ├── index.html               # lista de eventos
    ├── evento.html              # página de um evento (compra e compartilhamento)
    ├── conta.html               # minha conta (nome e senha)
    ├── sw.js                    # service worker: páginas disponíveis sem internet
    ├── img/                     # ícones do site e do aplicativo
    ├── manifest.webmanifest     # dados para instalar como aplicativo
    ├── login.html
    ├── redefinir-senha.html     # esqueci minha senha / nova senha
    ├── meus-ingressos.html
    ├── painel.html              # painel do organizador
    ├── relatorio.html
    ├── validar.html             # leitura do QR na entrada
    ├── privacidade.html         # política de privacidade e termos de uso
    ├── organizador.html         # página pública de um organizador
    └── admin.html               # administração: visão geral, contas e eventos
```

### Modelo de dados

`usuarios` → `eventos` → `tipos_ingresso`, e `usuarios` → `pedidos` → `ingressos` (cada ingresso aponta para um tipo de ingresso).

| Tabela | Conteúdo |
|---|---|
| `usuarios` | nome, e-mail, hash da senha, tipo (`cliente`, `organizador` ou `admin`), `organizador_status`, `senha_alterada_em`, `ativo`, `termos_aceitos_em`, `excluido_em` |
| `eventos` | título, descrição, local, data, status, organizador, categoria, `limite_por_pessoa` |
| `tipos_ingresso` | nome, preço, quantidade total e vendida, período de venda (`vendas_inicio`, `vendas_fim`) |
| `cupons` | evento, código, tipo (`percentual` ou `valor`), valor, limite e quantidade de usos, validade, ativo |
| `pedidos` | usuário, valor total (já com desconto), desconto, cupom usado, status |
| `ingressos` | pedido, tipo, `codigo_qr`, status (`valido`, `usado`, `cancelado`), `usado_em`, `preco_pago` (preço no momento da compra), `dono_id` (quem tem o ingresso agora), `nome_convidado` |
| `transferencias` | histórico de transferências de ingresso (de quem, para quem, quando) |
| `fotos_usuario` | foto de perfil de cada conta (formato e conteúdo) |
| `capas_evento` | imagem de capa de cada evento (formato e conteúdo) |
| `lista_espera` | quem espera vaga em cada evento esgotado e quando foi avisado |
| `avaliacoes` | nota (1 a 5) e comentário de cada conta em cada evento |
| `seguidores` | quem segue cada organizador |
| `falhas_login` | tentativas de login erradas (e-mail, IP, horário) |
| `redefinicoes_senha` | links de "esqueci minha senha" (hash do token, validade, uso) |
| `verificacoes_email` | códigos de confirmação do e-mail no cadastro (hash, tentativas, validade, uso) |

---

## 🚀 Como rodar localmente

### Pré-requisitos

- Python 3.11 ou superior (testado com 3.13)
- PostgreSQL (local ou na nuvem)
- VS Code com a extensão **Live Server** (para o frontend)

### 1. Clonar o repositório

```bash
git clone https://github.com/LuizGustavo139/TicketDrop.git
cd TicketDrop
```

### 2. Configurar o backend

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

Edite o `.env` com os seus dados (veja a tabela abaixo).

### 3. Criar as tabelas (Alembic)

Crie um banco PostgreSQL **vazio** (no pgAdmin: *Databases > Create > Database*) e, de dentro da pasta `backend/`, aplique as migrações:

```bash
alembic upgrade head
```

O comando mostra em qual banco vai agir (`Banco de destino: ...`). Sempre que alguém criar uma migração nova, rode `alembic upgrade head` de novo.

> **Banco criado antes do Alembic** (pelo `schema.sql` antigo, como o do Render): ele já tem as tabelas da primeira versão. Marque isso **uma única vez** e depois aplique o resto:
>
> ```bash
> alembic stamp 0001_inicial
> alembic upgrade head
> ```

### 4. Rodar o backend

De dentro da pasta `backend/`:

```bash
uvicorn app.main:app --reload
```

A API fica em `http://127.0.0.1:8000` e a documentação em `http://127.0.0.1:8000/docs`.

### 5. Rodar o frontend

Abra a pasta `frontend/` no VS Code e clique em **Go Live** (Live Server) no `index.html`. Ele abre em `http://127.0.0.1:5500`. Em ambiente local, o `js/api.js` usa automaticamente a API em `http://127.0.0.1:8000`.

### 6. Criar o primeiro administrador

O administrador modera o sistema: desativa contas e cancela eventos problemáticos. Para criar o primeiro (ou transformar uma conta existente em admin), de dentro de `backend/`:

```bash
python -m app.cli criar-admin
```

Ele pergunta e-mail, nome e senha. Depois, entre no site com essa conta e use a aba **Administração**.

### E-mails (código de cadastro e "esqueci minha senha")

**Sem SMTP configurado** (`SMTP_HOST` vazio), os e-mails aparecem **no terminal do backend**, bom para testar localmente:

```
[e-mail para ana@email.com] Seu código de verificação: 042137
...
```

O sistema usa a primeira opção configurada: **Brevo** (`BREVO_API_KEY`) → **SMTP** (`SMTP_HOST`) → **terminal**. No site publicado o envio é feito pelo Brevo; no computador local, pelo SMTP do Gmail.

**Para enviar de verdade no computador local**, preencha as variáveis `SMTP_*` no `.env`. Exemplo com Gmail:

1. Ative a verificação em duas etapas na conta Google.
2. Crie uma **senha de app** em https://myaccount.google.com/apppasswords (é uma senha de 16 letras só para o sistema; **não use a senha normal**).
3. No `.env`:

```
SMTP_HOST=smtp.gmail.com
SMTP_PORTA=587
SMTP_USUARIO=seu.email@gmail.com
SMTP_SENHA=a-senha-de-app-de-16-letras
SMTP_REMETENTE=TicketDrop <seu.email@gmail.com>
```

Outros provedores SMTP (Outlook, Mailtrap etc.) funcionam igual: troque host, porta (587 com STARTTLS ou 465 com SSL), usuário e senha. O link de "esqueci minha senha" começa pelo `FRONTEND_URL`.

**No Render (produção) o envio é pela API do Brevo**, porque o plano gratuito do Render bloqueia as portas de SMTP (o log mostraria `[Errno 101] Network is unreachable`). O Brevo envia por HTTPS. Para configurar:

1. Crie uma conta gratuita em https://www.brevo.com (300 e-mails por dia) e verifique o telefone.
2. Em **Configurações → Remetentes, domínios e IPs dedicados → Remetentes**, cadastre o e-mail do `SMTP_REMETENTE` e confirme pelo link que chega nele.
3. Em **Configurações → SMTP e API → Chaves de API**, gere uma chave com acesso **Restrito** e permissão **E-mails transacionais: Todos** (o resto em *Nenhum*).
4. No Render, em **ticketdrop-api → Environment**, cadastre `BREVO_API_KEY` com a chave e `SMTP_REMETENTE` com o remetente confirmado.

A chave do Brevo expira na data escolhida ou **após 90 dias sem uso**. Se o cadastro passar a falhar com erro `401` nos logs, gere uma chave nova e troque a `BREVO_API_KEY` no Render.

---

## 🧪 Testes automatizados

São 238 testes (pytest) cobrindo cadastro com código de verificação, envio de e-mail (SMTP e Brevo simulados), login, limite de tentativas, redefinição de senha, cadastro de organizadores e página pública, eventos, compra (incluindo **12 compras simultâneas disputando 5 ingressos**), validação do QR, cancelamento e encerramento de eventos, limite por pessoa, período de venda, cupons, cancelamento pelo cliente e relatórios (receita pelo preço pago). Eles rodam num PostgreSQL de verdade, porque a proteção contra venda duplicada depende do `FOR UPDATE` do banco.

> ⚠️ Os testes **apagam e recriam todas as tabelas** do banco de teste. Por isso usam um banco separado, configurado em `backend/.env.test`, e só rodam se ele for **local** e tiver `test` no nome.

1. No pgAdmin, crie um banco vazio chamado `sistema_ingresso_teste`.
2. Em `backend/`, copie `.env.test.example` para `.env.test` e coloque a senha do seu PostgreSQL local.
3. Instale as dependências de desenvolvimento e rode:

```bash
pip install -r requirements-dev.txt
pytest
```

Os testes também aplicam as migrações do Alembic do zero, então servem para conferir que elas funcionam.

**No GitHub, eles rodam sozinhos** a cada push na `main` e em cada pull request (`.github/workflows/testes.yml`), com um PostgreSQL temporário. O resultado aparece na aba **Actions** e no selo no topo desta página. Lá o banco é passado pela variável `TEST_DATABASE_URL`, em vez do arquivo `.env.test`.

---

## 🔐 Variáveis de ambiente

| Variável | Descrição | Exemplo |
|---|---|---|
| `DATABASE_URL` | Conexão com o PostgreSQL | `postgresql+psycopg://usuario:senha@host/banco` |
| `SECRET_KEY` | Chave secreta do JWT | gere com o comando abaixo |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Validade do token, em minutos | `60` |
| `CORS_ORIGINS` | Origens do frontend liberadas, separadas por vírgula | `http://127.0.0.1:5500,http://localhost:5500` |
| `FRONTEND_URL` | Endereço do frontend, usado no link de "esqueci minha senha" | `http://127.0.0.1:5500` |
| `SMTP_HOST` | Servidor de e-mail. Vazio = e-mails no terminal | `smtp.gmail.com` |
| `SMTP_PORTA` | 587 (STARTTLS) ou 465 (SSL) | `587` |
| `SMTP_USUARIO` / `SMTP_SENHA` | Login no servidor de e-mail (no Gmail, use uma senha de app) | |
| `SMTP_REMETENTE` | Quem aparece como remetente (também usado pelo Brevo) | `TicketDrop <seu.email@gmail.com>` |
| `BREVO_API_KEY` | Chave da API do Brevo; tem prioridade sobre o SMTP (necessária no Render gratuito) | |
| `EMAIL_RESPOSTAS` | E-mail de contato: o "Responder" dos e-mails do sistema vai para ele, e não para a conta que envia | `contato.ingressosapp@gmail.com` |

Para gerar uma `SECRET_KEY`:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

> ⚠️ O arquivo `.env` **nunca** deve ir para o GitHub. Ele já está no `.gitignore`. Se uma senha ou chave for exposta, troque-a imediatamente.

Se a senha do banco tiver caracteres especiais (`@`, `:`, `/`, `#`, `%`), codifique-os na URL (ex.: `@` vira `%40`). Prefixos `postgres://` e `postgresql://` são convertidos automaticamente para `postgresql+psycopg://`.

---

## 📡 Endpoints principais

A lista completa, com exemplos e respostas de erro, está no [Swagger](https://ticketdrop-api.onrender.com/docs).

| Método | Rota | Quem acessa | Descrição |
|---|---|---|---|
| POST | `/auth/cadastro/codigo` | público | Envia o código de 6 dígitos para o e-mail (1º passo do cadastro) |
| POST | `/auth/cadastro` | público | Cria a conta com o código recebido (organizador já pode criar eventos) |
| POST | `/auth/login` | público | Devolve o token JWT (bloqueia após várias senhas erradas) |
| GET | `/auth/eu` | logado | Dados do usuário |
| PUT / DELETE | `/auth/eu/foto` | logado | Envia/troca ou remove a foto de perfil (JPEG, PNG ou WebP, até 1 MB) |
| GET | `/auth/fotos/{chave}` | público (chave aleatória) | Imagem da foto de perfil |
| POST | `/auth/esqueci-senha` | público | Gera o link de redefinição de senha |
| POST | `/auth/redefinir-senha` | público | Troca a senha usando o token do link |
| GET | `/eventos` | público | Lista eventos publicados (`busca` no nome ou local, `categoria`, período `de`/`ate` e paginação) |
| GET | `/eventos/categorias` | público | Lista as categorias de evento |
| GET | `/eventos/{id}` | público | Detalhes do evento |
| GET | `/eventos/meus` | organizador | Eventos do organizador, inclusive rascunhos |
| POST | `/eventos` | organizador | Cria evento (rascunho) |
| PATCH | `/eventos/{id}` | organizador | Edita ou publica (`{"status": "publicado"}`) |
| DELETE | `/eventos/{id}` | organizador | Apaga evento sem vendas |
| POST | `/eventos/{id}/tipos-ingresso` | organizador | Cria tipo de ingresso |
| PUT / DELETE | `/eventos/{id}/capa` | organizador | Envia/troca ou remove a capa (JPEG, PNG ou WebP, até 2 MB) |
| GET | `/eventos/{id}/capa` | público | Imagem de capa do evento |
| PATCH / DELETE | `/eventos/{id}/tipos-ingresso/{tipo_id}` | organizador | Edita ou apaga tipo de ingresso |
| GET / POST | `/eventos/{id}/cupons` | organizador | Lista ou cria cupons |
| PATCH / DELETE | `/eventos/{id}/cupons/{cupom_id}` | organizador | Edita, desativa ou apaga um cupom |
| POST | `/eventos/{id}/cupons/conferir` | logado | Confere um cupom antes da compra |
| GET | `/eventos/{id}/avaliacoes` | público | Média, comentários e, logado, se você pode avaliar |
| PUT / DELETE | `/eventos/{id}/avaliacoes/minha` | logado | Avalia (ou muda) ou apaga a sua avaliação |
| DELETE | `/admin/avaliacoes/{id}` | admin | Remove uma avaliação |
| GET / POST / DELETE | `/eventos/{id}/lista-espera` | logado | Ver, entrar ou sair da lista de espera |
| POST | `/pedidos` | logado | Compra ingressos (aceita `cupom`) |
| GET | `/pedidos/meus` | logado | Pedidos do usuário |
| GET | `/ingressos/meus` | logado | Ingressos do usuário (comprados ou recebidos) |
| GET | `/ingressos/transferidos` | logado | Ingressos que o usuário transferiu, para quem e quando |
| POST | `/ingressos/{id}/cancelar` | logado | Cancela um ingresso comprado (até 24 horas antes) |
| POST | `/ingressos/{id}/transferir` | logado | Transfere um ingresso para outra conta pelo e-mail |
| PATCH | `/auth/eu` | logado | Altera o nome |
| DELETE | `/auth/eu` | logado | Exclui a conta (exige a senha) |
| POST | `/auth/trocar-senha` | logado | Troca a senha (exige a atual) |
| POST | `/ingressos/validar` | organizador | Valida o QR na entrada |
| GET | `/relatorios/eventos` | organizador | Resumo geral |
| GET | `/relatorios/eventos/{id}` | organizador | Relatório de um evento |
| GET | `/relatorios/eventos/{id}/placar` | organizador | Quantos entraram, de quantos vendidos, e as últimas entradas |
| GET | `/relatorios/eventos/{id}/compradores` | organizador | Lista de quem tem ingresso do evento |
| POST | `/auth/eu/organizador` | logado | Transforma a conta de cliente em organizador |
| GET | `/organizadores/{id}` | público | Página pública do organizador |
| POST / DELETE | `/organizadores/{id}/seguir` | logado | Segue ou deixa de seguir o organizador |
| GET | `/admin/organizadores` | admin | Pedidos antigos de organizador, de antes do cadastro direto (`?status=pendente`, `aprovado` ou `recusado`) |
| POST | `/admin/organizadores/{id}/aprovar` | admin | Aprova o organizador |
| POST | `/admin/organizadores/{id}/recusar` | admin | Recusa o pedido (a conta continua como cliente) |
| GET | `/admin/resumo` | admin | Números gerais do sistema |
| GET | `/admin/usuarios` | admin | Lista e busca contas |
| POST | `/admin/usuarios/{id}/desativar` e `/reativar` | admin | Desativa ou reativa uma conta |
| GET | `/admin/eventos` | admin | Lista todos os eventos |
| POST | `/admin/eventos/{id}/cancelar` | admin | Cancela um evento problemático (avisa os compradores) |
| GET | `/saude` | público | Verifica se a API está no ar |

### Fluxo de uso

1. O organizador pede o código em `POST /auth/cadastro/codigo`, se cadastra com ele e `"tipo": "organizador"` e faz login.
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

O site e a API ficam no **Render**, e o banco PostgreSQL fica no **[Neon](https://neon.com)**. Os três estão na mesma região (Oregon, `us-west-2`), para a API falar rápido com o banco.

1. **PostgreSQL (Neon):** crie um projeto com Postgres 18 na região AWS US West 2 (Oregon). Use a connection string **sem** connection pooling (o endereço não pode ter `-pooler`). As tabelas são criadas pelo Alembic no deploy do backend (veja o Start Command).
2. **Web Service (backend):**
   - Root Directory: `backend`
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips='*'`
     (o `alembic upgrade head` aplica migrações novas a cada deploy; o `--proxy-headers` faz o limite de login enxergar o IP real do visitante, e não o do proxy do Render)
   - Variáveis: `DATABASE_URL` (connection string do Neon), `SECRET_KEY`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `CORS_ORIGINS` (incluindo a URL do frontend), `FRONTEND_URL`, `PYTHON_VERSION`, `BREVO_API_KEY` e `SMTP_REMETENTE` (envio de e-mail; veja a seção **E-mails**)
   - Banco que já existia antes do Alembic: rode `alembic stamp 0001_inicial` uma vez apontando para ele **antes** do primeiro deploy com o Start Command novo.
3. **Static Site (frontend):**
   - Root Directory: `frontend`
   - Build Command: vazio
   - Publish Directory: `.`
   - Antes do deploy, ajuste `API_PRODUCAO` em `frontend/js/api.js` para a URL da API.

---

## ⚠️ Limitações conhecidas

- O pagamento é **simulado**; não há integração com gateway de pagamento.
- Os e-mails saem de um endereço `@gmail.com` (sem domínio próprio), então podem cair na pasta de **spam**. Com um domínio próprio autenticado no Brevo, a entrega melhora bastante.
- Se nenhum envio estiver configurado (`BREVO_API_KEY` e `SMTP_HOST` vazios), os códigos e links aparecem no terminal ou nos logs do Render, e ninguém consegue concluir o cadastro. Em produção o Brevo precisa estar sempre configurado.
- No plano gratuito do Render, a API "dorme" após inatividade e a primeira requisição leva cerca de 1 minuto. No plano gratuito do Neon, o banco também dorme após 5 minutos sem uso, e projetos parados por 90 dias podem ser apagados. Faça backup se os dados forem importantes.

---

## 🗺️ Ideia para o futuro

- Integração com gateway de pagamento real

---

## 👥 Autores

- **Luiz Gustavo**: [@LuizGustavo139](https://github.com/LuizGustavo139)
- **Mariana Abrantes**: [@marianaabb](https://github.com/marianaabb)
