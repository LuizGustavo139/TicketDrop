"""Junta as duas migrações 0013, criadas ao mesmo tempo em branches diferentes.

Não muda nada no banco: só faz o histórico voltar a ter uma ponta única. O Alembic
aplica antes o que estiver faltando em cada banco (foto de perfil ou avaliações).

Revisão: 0014_junta_0013
Anteriores: 0013_avaliacoes e 0013_junta_0012
"""
revision = "0014_junta_0013"
down_revision = ("0013_avaliacoes", "0013_junta_0012")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
