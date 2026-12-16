"""Estrutura inicial: a mesma do database/schema.sql original.

Banco que JÁ foi criado pelo schema.sql (ex.: o do Render): não rode esta
migração. Marque o banco como estando nela com:
    alembic stamp 0001_inicial
e depois aplique as próximas com:
    alembic upgrade head

Revisão: 0001_inicial
"""
from alembic import op

revision = "0001_inicial"
down_revision = None
branch_labels = None
depends_on = None

COMANDOS = [
    """
    CREATE TABLE usuarios (
      id          INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      nome        VARCHAR(100) NOT NULL,
      email       VARCHAR(150) NOT NULL UNIQUE,
      senha_hash  VARCHAR(255) NOT NULL,
      tipo        VARCHAR(20)  NOT NULL DEFAULT 'cliente'
                  CHECK (tipo IN ('cliente', 'organizador')),
      criado_em   TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE eventos (
      id              INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      organizador_id  INT NOT NULL REFERENCES usuarios(id),
      titulo          VARCHAR(150) NOT NULL,
      descricao       TEXT,
      local           VARCHAR(200) NOT NULL,
      data_hora       TIMESTAMPTZ  NOT NULL,
      status          VARCHAR(20)  NOT NULL DEFAULT 'rascunho'
                      CHECK (status IN ('rascunho', 'publicado', 'cancelado', 'encerrado')),
      criado_em       TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    "CREATE INDEX idx_eventos_data ON eventos (data_hora)",
    "CREATE INDEX idx_eventos_status ON eventos (status)",
    """
    CREATE TABLE tipos_ingresso (
      id                  INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      evento_id           INT NOT NULL REFERENCES eventos(id) ON DELETE CASCADE,
      nome                VARCHAR(80)   NOT NULL,
      preco               NUMERIC(10,2) NOT NULL CHECK (preco >= 0),
      quantidade_total    INT NOT NULL CHECK (quantidade_total > 0),
      quantidade_vendida  INT NOT NULL DEFAULT 0 CHECK (quantidade_vendida >= 0),
      CONSTRAINT ck_nao_vender_alem_do_estoque
        CHECK (quantidade_vendida <= quantidade_total)
    )
    """,
    "CREATE INDEX idx_tipos_evento ON tipos_ingresso (evento_id)",
    """
    CREATE TABLE pedidos (
      id           INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      usuario_id   INT NOT NULL REFERENCES usuarios(id),
      valor_total  NUMERIC(10,2) NOT NULL,
      status       VARCHAR(20) NOT NULL DEFAULT 'pendente'
                   CHECK (status IN ('pendente', 'pago', 'cancelado')),
      criado_em    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    "CREATE INDEX idx_pedidos_usuario ON pedidos (usuario_id)",
    """
    CREATE TABLE ingressos (
      id                INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      pedido_id         INT NOT NULL REFERENCES pedidos(id),
      tipo_ingresso_id  INT NOT NULL REFERENCES tipos_ingresso(id),
      codigo_qr         UUID NOT NULL UNIQUE DEFAULT gen_random_uuid(),
      status            VARCHAR(20) NOT NULL DEFAULT 'valido'
                        CHECK (status IN ('valido', 'usado', 'cancelado')),
      usado_em          TIMESTAMPTZ
    )
    """,
    "CREATE INDEX idx_ingressos_pedido ON ingressos (pedido_id)",
]


def upgrade() -> None:
    for comando in COMANDOS:
        op.execute(comando)


def downgrade() -> None:
    for tabela in ("ingressos", "pedidos", "tipos_ingresso", "eventos", "usuarios"):
        op.execute(f"DROP TABLE IF EXISTS {tabela}")
