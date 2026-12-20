"""Categoria dos eventos (show, teatro, curso...), para filtrar na página inicial.

Eventos que já existiam ficam sem categoria (nulo) e continuam aparecendo
quando nenhum filtro de categoria é usado.

Revisão: 0007_categoria_evento
Anterior: 0006_capa_evento
"""
from alembic import op

revision = "0007_categoria_evento"
down_revision = "0006_capa_evento"
branch_labels = None
depends_on = None

# A mesma lista de app/categorias.py (fica copiada aqui de propósito: uma migração
# não pode mudar se o código mudar depois)
CATEGORIAS = ("show", "festa", "teatro", "comedia", "esporte", "curso", "infantil", "outro")


def upgrade() -> None:
    lista = ", ".join(f"'{c}'" for c in CATEGORIAS)
    op.execute(
        "ALTER TABLE eventos ADD COLUMN categoria VARCHAR(20) "
        f"CONSTRAINT eventos_categoria_check CHECK (categoria IN ({lista}))"
    )
    op.execute("CREATE INDEX idx_eventos_categoria ON eventos (categoria)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_eventos_categoria")
    op.execute("ALTER TABLE eventos DROP COLUMN IF EXISTS categoria")
