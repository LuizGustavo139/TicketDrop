from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers import admin, auth, avaliacoes, cupons, eventos, lista_espera, organizadores, ingressos, pedidos, relatorios

DESCRICAO = """
API para venda e validação de ingressos de eventos.

**Perfis**
* `cliente`: compra ingressos e consulta os seus pedidos e ingressos.
* `organizador`: cria eventos, define tipos de ingresso, publica, valida a entrada e vê relatórios.
  Quem se cadastra como organizador já pode criar eventos.
* `admin`: modera o sistema (desativa contas e cancela eventos problemáticos). O primeiro é criado com `python -m app.cli criar-admin`.

**Como autenticar**
1. Cadastre-se em `POST /auth/cadastro`.
2. Faça login em `POST /auth/login` e copie o `access_token`.
3. Clique em **Authorize** (cadeado) e cole o token.

**Fluxo do organizador:** criar evento (nasce como `rascunho`) → criar tipos de ingresso → publicar com `PATCH /eventos/{id}` enviando `{"status": "publicado"}`.

**Pagamento:** simulado. O pedido já nasce como `pago`.

**Segurança:** o login bloqueia temporariamente depois de várias senhas erradas (resposta `429`),
e trocar a senha invalida os tokens emitidos antes.
"""

TAGS = [
    {"name": "Autenticação", "description": "Cadastro, login e dados do usuário logado."},
    {"name": "Eventos", "description": "Consulta pública de eventos. Criação, edição, publicação e tipos de ingresso (organizador)."},
    {"name": "Cupons", "description": "Códigos de desconto de cada evento."},
    {"name": "Lista de espera", "description": "Aviso por e-mail quando abre vaga num evento esgotado."},
    {"name": "Organizadores", "description": "Página pública de cada organizador."},
    {"name": "Avaliações", "description": "Nota e comentário de quem entrou no evento."},
    {"name": "Pedidos", "description": "Compra de ingressos, em transação única e sem venda acima do estoque."},
    {"name": "Ingressos", "description": "Ingressos do usuário e validação do QR Code na entrada."},
    {"name": "Relatórios", "description": "Vendas, receita e entradas dos eventos do organizador."},
    {"name": "Administração", "description": "Aprovação de organizadores (apenas admin)."},
    {"name": "Geral", "description": "Verificação de saúde da API."},
]

app = FastAPI(
    title="TicketDrop",
    version="0.6.0",
    description=DESCRICAO,
    openapi_tags=TAGS,
)

# Sem isso o navegador bloqueia as chamadas vindas do front
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.lista_cors,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    # Deixa o front ler quanto tempo esperar quando a API responde 429
    expose_headers=["Retry-After"],
)

app.include_router(auth.router)
app.include_router(eventos.router)
app.include_router(cupons.router)
app.include_router(lista_espera.router)
app.include_router(organizadores.router)
app.include_router(avaliacoes.router)
app.include_router(pedidos.router)
app.include_router(ingressos.router)
app.include_router(relatorios.router)
app.include_router(admin.router)


@app.get("/saude", tags=["Geral"], summary="Verificar se a API está no ar")
def saude():
    return {"status": "ok"}