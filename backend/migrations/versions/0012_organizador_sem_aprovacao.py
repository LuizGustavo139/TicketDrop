"""Cadastro de organizador sem aprovação.

A partir daqui, quem se cadastra como organizador já pode criar eventos. Os pedidos
que estavam esperando aprovação são aprovados agora. Os recusados continuam como
clientes (podem virar organizadores pela página "Minha conta").

Só muda dados, não a estrutura. Desfazer não volta os pedidos para "pendente".

Revisão: 0012_organizador_sem_aprovacao
Anterior: 0011_lista_espera
"""
from alembic import op

revision = "0012_organizador_sem_aprovacao"
down_revision = "0011_lista_espera"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "UPDATE usuarios SET tipo = 'organizador', organizador_status = 'aprovado' "
        "WHERE tipo = 'cliente' AND organizador_status = 'pendente'"
    )


def downgrade() -> None:
    pass
