"""Modelos que espelham as tabelas já criadas pelo database/schema.sql.

As tabelas são criadas pelo script SQL (e não pelo SQLAlchemy), então
NÃO usamos Base.metadata.create_all() aqui.
"""
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Numeric, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(150), unique=True)
    senha_hash: Mapped[str] = mapped_column(String(255))
    tipo: Mapped[str] = mapped_column(String(20), server_default="cliente")
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Evento(Base):
    __tablename__ = "eventos"

    id: Mapped[int] = mapped_column(primary_key=True)
    organizador_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    titulo: Mapped[str] = mapped_column(String(150))
    descricao: Mapped[str | None] = mapped_column(Text)
    local: Mapped[str] = mapped_column(String(200))
    data_hora: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), server_default="rascunho")
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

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

    evento: Mapped["Evento"] = relationship(back_populates="tipos_ingresso")

    @property
    def disponiveis(self) -> int:
        return self.quantidade_total - self.quantidade_vendida


class Pedido(Base):
    __tablename__ = "pedidos"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    valor_total: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    status: Mapped[str] = mapped_column(String(20), server_default="pendente")
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    ingressos: Mapped[list["Ingresso"]] = relationship(
        back_populates="pedido", order_by="Ingresso.id"
    )


class Ingresso(Base):
    __tablename__ = "ingressos"

    id: Mapped[int] = mapped_column(primary_key=True)
    pedido_id: Mapped[int] = mapped_column(ForeignKey("pedidos.id"))
    tipo_ingresso_id: Mapped[int] = mapped_column(ForeignKey("tipos_ingresso.id"))
    # O código do QR Code. É gerado aqui no Python (uuid4); o banco também aceita UUID.
    codigo_qr: Mapped[uuid.UUID] = mapped_column(
        Uuid, default=uuid.uuid4, unique=True
    )
    status: Mapped[str] = mapped_column(String(20), server_default="valido")
    usado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    pedido: Mapped["Pedido"] = relationship(back_populates="ingressos")
    tipo_ingresso: Mapped["TipoIngresso"] = relationship()
