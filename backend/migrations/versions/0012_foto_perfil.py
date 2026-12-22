"""Foto de perfil dos usuários.

A imagem fica numa tabela separada (fotos_usuario), como as capas. Em usuarios
fica só a chave aleatória que forma o endereço da foto: ela muda a cada troca e
não dá para adivinhar, então ninguém percorre as fotos pelo número da conta.

Revisão: 0012_foto_perfil
Anterior: 0011_lista_espera
"""
from alembic import op

revision = "0012_foto_perfil"
down_revision = "0011_lista_espera"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE usuarios ADD COLUMN foto_chave UUID UNIQUE")
    op.execute(
        """
        CREATE TABLE fotos_usuario (
          usuario_id  INT PRIMARY KEY REFERENCES usuarios(id) ON DELETE CASCADE,
          tipo        VARCHAR(20) NOT NULL
                      CHECK (tipo IN ('image/jpeg', 'image/png', 'image/webp')),
          conteudo    BYTEA NOT NULL
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS fotos_usuario")
    op.execute("ALTER TABLE usuarios DROP COLUMN IF EXISTS foto_chave")
