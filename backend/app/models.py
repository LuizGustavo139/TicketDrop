"""Modelos que espelham as tabelas do banco.

As tabelas são criadas pelas migrações do Alembic (pasta migrations/), então
NÃO usamos Base.metadata.create_all() aqui.
"""
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import CHAR, Boolean, SmallInteger, DateTime, ForeignKey, LargeBinary, Numeric, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils import PRAZO_CANCELAMENTO, com_fuso


def endereco_foto(chave: uuid.UUID | None) -> str | None:
    """Endereço da foto de perfil na API."""
    return f"/auth/fotos/{chave}" if chave else None


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(150), unique=True)
    senha_hash: Mapped[str] = mapped_column(String(255))
    tipo: Mapped[str] = mapped_column(String(20), server_default="cliente")  # cliente, organizador ou admin
    # Quem pede para ser organizador fica 'pendente' (e usa como cliente) até um admin aprovar
    organizador_status: Mapped[str | None] = mapped_column(String(20))
    # Tokens de login emitidos antes desta data deixam de valer (ex.: depois de trocar a senha)
    senha_alterada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Falso = desativada pelo administrador: não entra e os logins abertos param de valer
    ativo: Mapped[bool] = mapped_column(Boolean, server_default="true", default=True)
    # Quando aceitou os termos de uso e a política de privacidade (no cadastro)
    termos_aceitos_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Quando a pessoa excluiu a conta (os dados pessoais foram apagados)
    excluido_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # Parte aleatória do endereço da foto de perfil; muda a cada troca (nulo = sem foto)
    foto_chave: Mapped[uuid.UUID | None] = mapped_column(Uuid, unique=True)

    @property
    def foto_url(self) -> str | None:
        return endereco_foto(self.foto_chave)


class Evento(Base):
    __tablename__ = "eventos"

    id: Mapped[int] = mapped_column(primary_key=True)
    organizador_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    titulo: Mapped[str] = mapped_column(String(150))
    descricao: Mapped[str | None] = mapped_column(Text)
    local: Mapped[str] = mapped_column(String(200))
    data_hora: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), server_default="rascunho")
    categoria: Mapped[str | None] = mapped_column(String(20))  # veja app/categorias.py
    # Quando os seguidores do organizador foram avisados da publicação (nulo = ainda não)
    seguidores_avisados_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Quantos ingressos cada conta pode ter neste evento, somando todas as compras (1 a 10)
    limite_por_pessoa: Mapped[int] = mapped_column(server_default="10", default=10)
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # Quando a capa foi enviada/trocada pela última vez (nulo = sem capa)
    capa_atualizada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def capa_url(self) -> str | None:
        """Endereço da capa na API. O ?v= muda a cada troca, para o navegador não usar a antiga."""
        if self.capa_atualizada_em is None:
            return None
        return f"/eventos/{self.id}/capa?v={int(self.capa_atualizada_em.timestamp() * 1000)}"

    organizador: Mapped["Usuario"] = relationship()

    @property
    def organizador_nome(self) -> str:
        return self.organizador.nome

    tipos_ingresso: Mapped[list["TipoIngresso"]] = relationship(
        back_populates="evento",
        cascade="all, delete-orphan",
        order_by="TipoIngresso.id",
    )


class TipoIngresso(Base):
    __tablename__ = "tipos_ingresso"

    id: Mapped[int] = mapped_column(primary_key=True)
    evento_id: Mapped[int] = mapped_column(ForeignKey("eventos.id"))
    nome: Mapped[str] = mapped_column(String(80))
    preco: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    quantidade_total: Mapped[int]
    quantidade_vendida: Mapped[int] = mapped_column(server_default="0")
    # Período de venda deste lote (nulo = sem limite daquele lado)
    vendas_inicio: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    vendas_fim: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    evento: Mapped["Evento"] = relationship(back_populates="tipos_ingresso")

    @property
    def disponiveis(self) -> int:
        return self.quantidade_total - self.quantidade_vendida

    @property
    def situacao_venda(self) -> str:
        """em_breve, aberta ou encerrada, conforme o período de venda."""
        agora = datetime.now(timezone.utc)
        if self.vendas_inicio and agora < com_fuso(self.vendas_inicio):
            return "em_breve"
        if self.vendas_fim and agora >= com_fuso(self.vendas_fim):
            return "encerrada"
        return "aberta"


class Cupom(Base):
    """Código de desconto de um evento."""
    __tablename__ = "cupons"

    id: Mapped[int] = mapped_column(primary_key=True)
    evento_id: Mapped[int] = mapped_column(ForeignKey("eventos.id", ondelete="CASCADE"))
    codigo: Mapped[str] = mapped_column(String(30))  # sempre em maiúsculas
    tipo: Mapped[str] = mapped_column(String(20))  # percentual, ou valor (em R$)
    valor: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    limite_usos: Mapped[int | None]  # nulo = sem limite. Um uso = uma conta, em um ingresso
    usos: Mapped[int] = mapped_column(server_default="0")
    valido_ate: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ativo: Mapped[bool] = mapped_column(Boolean, server_default="true")
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Pedido(Base):
    __tablename__ = "pedidos"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    valor_total: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    status: Mapped[str] = mapped_column(String(20), server_default="pendente")
    cupom_id: Mapped[int | None] = mapped_column(ForeignKey("cupons.id"))
    # Quanto o cupom descontou. O valor_total já vem com o desconto
    desconto: Mapped[Decimal] = mapped_column(Numeric(10, 2), server_default="0")
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    ingressos: Mapped[list["Ingresso"]] = relationship(
        back_populates="pedido", order_by="Ingresso.id"
    )
    cupom: Mapped["Cupom | None"] = relationship()

    @property
    def cupom_codigo(self) -> str | None:
        return self.cupom.codigo if self.cupom else None


class Ingresso(Base):
    __tablename__ = "ingressos"

    id: Mapped[int] = mapped_column(primary_key=True)
    pedido_id: Mapped[int] = mapped_column(ForeignKey("pedidos.id"))
    tipo_ingresso_id: Mapped[int] = mapped_column(ForeignKey("tipos_ingresso.id"))
    # Quem tem o ingresso agora: começa como quem comprou e muda numa transferência
    dono_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    # O código do QR Code. É gerado aqui no Python (uuid4); o banco também aceita UUID.
    codigo_qr: Mapped[uuid.UUID] = mapped_column(
        Uuid, default=uuid.uuid4, unique=True
    )
    status: Mapped[str] = mapped_column(String(20), server_default="valido")
    usado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Preço no momento da compra: o relatório usa este valor, não o preço atual do tipo
    preco_pago: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    # Nome de quem vai usar o ingresso, quando não é quem comprou (nulo = o próprio dono)
    nome_convidado: Mapped[str | None] = mapped_column(String(100))

    pedido: Mapped["Pedido"] = relationship(back_populates="ingressos")
    tipo_ingresso: Mapped["TipoIngresso"] = relationship()

    @property
    def cancelavel_ate(self) -> datetime | None:
        """Até quando quem comprou pode cancelar. Nulo = este ingresso não pode ser cancelado."""
        evento = self.tipo_ingresso.evento
        if (
            self.status != "valido"
            or self.dono_id != self.pedido.usuario_id  # recebido por transferência
            or evento.status in ("cancelado", "encerrado")
        ):
            return None
        limite = com_fuso(evento.data_hora) - PRAZO_CANCELAMENTO
        return limite if datetime.now(timezone.utc) < limite else None


class FalhaLogin(Base):
    """Cada tentativa de login errada. Usada para bloquear ataques de força bruta."""
    __tablename__ = "falhas_login"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(150))
    ip: Mapped[str | None] = mapped_column(String(45))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RedefinicaoSenha(Base):
    """Link de "esqueci minha senha". Guardamos só o hash do token, nunca o token."""
    __tablename__ = "redefinicoes_senha"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(CHAR(64), unique=True)
    expira_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    usado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class VerificacaoEmail(Base):
    """Código enviado para confirmar o e-mail antes de criar a conta. Guarda só o hash."""
    __tablename__ = "verificacoes_email"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(150))
    codigo_hash: Mapped[str] = mapped_column(CHAR(64))
    tentativas: Mapped[int] = mapped_column(server_default="0")
    expira_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    usado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Transferencia(Base):
    """Histórico: quem passou cada ingresso para quem."""
    __tablename__ = "transferencias"

    id: Mapped[int] = mapped_column(primary_key=True)
    ingresso_id: Mapped[int] = mapped_column(ForeignKey("ingressos.id"))
    de_usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    para_usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ListaEspera(Base):
    """Quem quer ser avisado quando abrir vaga num evento esgotado."""
    __tablename__ = "lista_espera"

    id: Mapped[int] = mapped_column(primary_key=True)
    evento_id: Mapped[int] = mapped_column(ForeignKey("eventos.id", ondelete="CASCADE"))
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    avisado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FotoUsuario(Base):
    """Foto de perfil (os bytes ficam aqui, fora da tabela usuarios)."""
    __tablename__ = "fotos_usuario"

    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), primary_key=True)
    tipo: Mapped[str] = mapped_column(String(20))
    conteudo: Mapped[bytes] = mapped_column(LargeBinary)


class Seguidor(Base):
    """Quem segue um organizador (recebe e-mail quando ele publica um evento)."""
    __tablename__ = "seguidores"

    id: Mapped[int] = mapped_column(primary_key=True)
    organizador_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"))
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Avaliacao(Base):
    """Nota de 1 a 5 (e comentário opcional) de quem entrou no evento."""
    __tablename__ = "avaliacoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    evento_id: Mapped[int] = mapped_column(ForeignKey("eventos.id", ondelete="CASCADE"))
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"))
    nota: Mapped[int] = mapped_column(SmallInteger)
    comentario: Mapped[str | None] = mapped_column(String(500))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CapaEvento(Base):
    """Imagem de capa de um evento (os bytes ficam aqui, fora da tabela eventos)."""
    __tablename__ = "capas_evento"

    evento_id: Mapped[int] = mapped_column(ForeignKey("eventos.id", ondelete="CASCADE"), primary_key=True)
    tipo: Mapped[str] = mapped_column(String(20))
    conteudo: Mapped[bytes] = mapped_column(LargeBinary)
