from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import exigir_admin
from app.models import Usuario
from app.schemas import UsuarioAdmin

router = APIRouter(
    prefix="/admin",
    tags=["Administração"],
    dependencies=[Depends(exigir_admin)],
    responses={403: {"description": "Apenas administradores"}},
)


def _carregar_pedido(db: Session, usuario_id: int) -> Usuario:
    usuario = db.get(Usuario, usuario_id)
    if usuario is None or usuario.organizador_status is None:
        raise HTTPException(404, "Pedido de organizador não encontrado")
    return usuario


@router.get(
    "/organizadores",
    response_model=list[UsuarioAdmin],
    summary="Listar pedidos de organizador",
)
def listar_organizadores(
    status: Literal["pendente", "aprovado", "recusado"] = Query("pendente"),
    db: Session = Depends(get_db),
):
    """Contas que pediram para ser organizador, filtradas pela situação (mais antigas primeiro)."""
    return db.scalars(
        select(Usuario)
        .where(Usuario.organizador_status == status)
        .order_by(Usuario.criado_em, Usuario.id)
    ).all()


@router.post(
    "/organizadores/{usuario_id}/aprovar",
    response_model=UsuarioAdmin,
    summary="Aprovar organizador",
    responses={404: {"description": "Pedido não encontrado"}, 409: {"description": "Já aprovado"}},
)
def aprovar_organizador(usuario_id: int, db: Session = Depends(get_db)):
    usuario = _carregar_pedido(db, usuario_id)
    if usuario.organizador_status == "aprovado":
        raise HTTPException(409, "Esse organizador já foi aprovado")
    usuario.organizador_status = "aprovado"
    usuario.tipo = "organizador"
    db.commit()
    db.refresh(usuario)
    return usuario


@router.post(
    "/organizadores/{usuario_id}/recusar",
    response_model=UsuarioAdmin,
    summary="Recusar pedido de organizador",
    description="A conta continua existindo como cliente. Só é possível recusar pedidos pendentes.",
    responses={404: {"description": "Pedido não encontrado"}, 409: {"description": "Pedido não está pendente"}},
)
def recusar_organizador(usuario_id: int, db: Session = Depends(get_db)):
    usuario = _carregar_pedido(db, usuario_id)
    if usuario.organizador_status != "pendente":
        raise HTTPException(409, "Só é possível recusar pedidos pendentes")
    usuario.organizador_status = "recusado"
    db.commit()
    db.refresh(usuario)
    return usuario
