"""Modelos que espelham as tabelas já criadas pelo database/schema.sql.

As tabelas são criadas pelo script SQL (e não pelo SQLAlchemy), então
NÃO usamos Base.metadata.create_all() aqui.
"""
from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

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

# Próximos modelos: Evento, TipoIngresso, Pedido, Ingresso
