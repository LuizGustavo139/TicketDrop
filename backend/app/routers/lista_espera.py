"""Lista de espera: avisa por e-mail quando abre vaga num evento esgotado."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.deps import get_usuario_atual
from app.models import Evento, ListaEspera, Usuario
from app.schemas import SituacaoListaEspera
from app.utils import com_fuso
from app.vendas import tem_ingresso_a_venda

router = APIRouter(prefix="/eventos/{evento_id}/lista-espera", tags=["Lista de espera"])


def _evento(db: Session, evento_id: int) -> Evento:
    evento = db.scalar(select(Evento).options(selectinload(Evento.tipos_ingresso)).where(Evento.id == evento_id))
    if evento is None or evento.status == "rascunho":
        raise HTTPException(404, "Evento não encontrado")
    return evento


@router.get("", response_model=SituacaoListaEspera, summary="Estou na lista de espera?")
def ver_situacao(evento_id: int, usuario: Usuario = Depends(get_usuario_atual), db: Session = Depends(get_db)):
    _evento(db, evento_id)
    item = db.scalar(select(ListaEspera).where(ListaEspera.evento_id == evento_id, ListaEspera.usuario_id == usuario.id))
    # Depois do aviso, a pessoa sai da espera: se a vaga acabar de novo, ela entra outra vez
    return SituacaoListaEspera(na_lista=item is not None and item.avisado_em is None)


@router.post(
    "",
    response_model=SituacaoListaEspera,
    status_code=201,
    summary="Entrar na lista de espera",
    description="Só para eventos publicados que ainda não aconteceram e sem nenhum ingresso à venda agora.",
    responses={404: {"description": "Evento não encontrado"}, 409: {"description": "Evento fora de venda ou ainda com ingressos"}},
)
def entrar(evento_id: int, usuario: Usuario = Depends(get_usuario_atual), db: Session = Depends(get_db)):
    evento = _evento(db, evento_id)
    if evento.status != "publicado" or com_fuso(evento.data_hora) <= datetime.now(timezone.utc):
        raise HTTPException(409, "Este evento não está mais à venda")
    if tem_ingresso_a_venda(evento):
        raise HTTPException(409, "Ainda há ingressos à venda: é só comprar")
    item = db.scalar(select(ListaEspera).where(ListaEspera.evento_id == evento_id, ListaEspera.usuario_id == usuario.id))
    if item is None:
        db.add(ListaEspera(evento_id=evento_id, usuario_id=usuario.id, criado_em=datetime.now(timezone.utc)))
    else:
        item.avisado_em = None  # já tinha sido avisado: volta a esperar
    db.commit()
    return SituacaoListaEspera(na_lista=True)


@router.delete("", status_code=204, summary="Sair da lista de espera")
def sair(evento_id: int, usuario: Usuario = Depends(get_usuario_atual), db: Session = Depends(get_db)):
    db.execute(delete(ListaEspera).where(ListaEspera.evento_id == evento_id, ListaEspera.usuario_id == usuario.id))
    db.commit()
