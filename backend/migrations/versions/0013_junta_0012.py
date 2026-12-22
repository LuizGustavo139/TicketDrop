"""Junta as duas migrações 0012, criadas ao mesmo tempo em branches diferentes.

Não muda nada no banco: só faz o histórico voltar a ter uma ponta única. O Alembic
aplica antes a 0012 que estiver faltando em cada banco.

Revisão: 0013_junta_0012
Anteriores: 0012_foto_perfil e 0012_organizador_sem_aprovacao
"""
revision = "0013_junta_0012"
down_revision = ("0012_foto_perfil", "0012_organizador_sem_aprovacao")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
