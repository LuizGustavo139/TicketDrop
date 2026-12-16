"""Segurança: perfil admin, aprovação de organizador, limite de login e redefinição de senha.

- usuarios.tipo passa a aceitar 'admin'
- usuarios.organizador_status: pendente / aprovado / recusado
  (organizadores que já existiam ficam como 'aprovado')
- usuarios.senha_alterada_em: tokens emitidos antes disso deixam de valer
- tabela falhas_login: tentativas de login erradas (para bloquear ataques de força bruta)
- tabela redefinicoes_senha: links de "esqueci minha senha" (guarda só o hash do token)

Revisão: 0002_seguranca
Anterior: 0001_inicial
"""
from alembic import op

revision = "0002_seguranca"
down_revision = "0001_inicial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE usuarios DROP CONSTRAINT IF EXISTS usuarios_tipo_check")
    op.execute(
        "ALTER TABLE usuarios ADD CONSTRAINT usuarios_tipo_check "
        "CHECK (tipo IN ('cliente', 'organizador', 'admin'))"
    )
    op.execute(
        "ALTER TABLE usuarios ADD COLUMN organizador_status VARCHAR(20) "
        "CONSTRAINT usuarios_organizador_status_check "
        "CHECK (organizador_status IN ('pendente', 'aprovado', 'recusado'))"
    )
    op.execute("ALTER TABLE usuarios ADD COLUMN senha_alterada_em TIMESTAMPTZ")
    op.execute("UPDATE usuarios SET organizador_status = 'aprovado' WHERE tipo = 'organizador'")
    op.execute(
        "CREATE INDEX idx_usuarios_organizador_status ON usuarios (organizador_status) "
        "WHERE organizador_status IS NOT NULL"
    )

    op.execute(
        """
        CREATE TABLE falhas_login (
          id         INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          email      VARCHAR(150) NOT NULL,
          ip         VARCHAR(45),
          criado_em  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    op.execute("CREATE INDEX idx_falhas_login_email ON falhas_login (email, criado_em)")
    op.execute("CREATE INDEX idx_falhas_login_ip ON falhas_login (ip, criado_em)")

    op.execute(
        """
        CREATE TABLE redefinicoes_senha (
          id          INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          usuario_id  INT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
          token_hash  CHAR(64) NOT NULL UNIQUE,
          expira_em   TIMESTAMPTZ NOT NULL,
          usado_em    TIMESTAMPTZ,
          criado_em   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    op.execute("CREATE INDEX idx_redefinicoes_usuario ON redefinicoes_senha (usuario_id, criado_em)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS redefinicoes_senha")
    op.execute("DROP TABLE IF EXISTS falhas_login")
    op.execute("DROP INDEX IF EXISTS idx_usuarios_organizador_status")
    op.execute("ALTER TABLE usuarios DROP COLUMN IF EXISTS senha_alterada_em")
    op.execute("ALTER TABLE usuarios DROP COLUMN IF EXISTS organizador_status")
    # Admins voltam a ser clientes para o CHECK antigo aceitar
    op.execute("UPDATE usuarios SET tipo = 'cliente' WHERE tipo = 'admin'")
    op.execute("ALTER TABLE usuarios DROP CONSTRAINT IF EXISTS usuarios_tipo_check")
    op.execute(
        "ALTER TABLE usuarios ADD CONSTRAINT usuarios_tipo_check "
        "CHECK (tipo IN ('cliente', 'organizador'))"
    )
