"""Página pública de cada organizador."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models import Avaliacao, Evento, Usuario
from app.routers.avaliacoes import media_e_total
from app.schemas import OrganizadorPublico

router = APIRouter(prefix="/organizadores", tags=["Organizadores"])


@router.get(
    "/{organizador_id}",
    response_model=OrganizadorPublico,
    summary="Página pública do organizador",
    description="Nome, desde quando organiza, os próximos eventos publicados e quantos já aconteceram. Não mostra o e-mail.",
    responses={404: {"description": "Organizador não encontrado"}},
)
def ver_organizador(organizador_id: int, db: Session = Depends(get_db)):
    org = db.get(Usuario, organizador_id)
    if org is None or org.tipo != "organizador" or not org.ativo or org.excluido_em:
        raise HTTPException(404, "Organizador não encontrado")
    agora = datetime.now(timezone.utc)
    proximos = db.scalars(
        select(Evento)
        .options(selectinload(Evento.tipos_ingresso), selectinload(Evento.organizador))
        .where(Evento.organizador_id == org.id, Evento.status == "publicado", Evento.data_hora >= agora)
        .order_by(Evento.data_hora)
    ).all()
    realizados = db.scalar(
        select(func.count(Evento.id)).where(
            Evento.organizador_id == org.id,
            (Evento.status == "encerrado") | ((Evento.status == "publicado") & (Evento.data_hora < agora)),
        )
    )
    media, total = media_e_total(db, Avaliacao.evento_id.in_(select(Evento.id).where(Evento.organizador_id == org.id)))
    return OrganizadorPublico(
        id=org.id,
        nome=org.nome,
        foto_url=org.foto_url,
        organizador_desde=org.criado_em,
        eventos=proximos,
        eventos_realizados=realizados,
        nota_media=media,
        total_avaliacoes=total,
    )
