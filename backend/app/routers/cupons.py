"""Cupons de desconto de um evento."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import exigir_organizador, get_usuario_atual
from app.models import Cupom, Evento, Pedido, Usuario
from app.schemas import CupomAtualizar, CupomConferido, CupomConferir, CupomCriar, CupomResposta
from app.utils import com_fuso
from app.vendas import buscar_cupom

router = APIRouter(prefix="/eventos/{evento_id}/cupons", tags=["Cupons"])

_ERROS = {403: {"description": "Evento de outro organizador"}, 404: {"description": "Evento ou cupom não encontrado"}}


def _evento_do_dono(db: Session, evento_id: int, usuario: Usuario, editar: bool = False) -> Evento:
    evento = db.get(Evento, evento_id)
    if evento is None:
        raise HTTPException(404, "Evento não encontrado")
    if evento.organizador_id != usuario.id:
        raise HTTPException(403, "Esse evento pertence a outro organizador")
    if editar and evento.status in ("cancelado", "encerrado"):
        raise HTTPException(409, f"Evento {evento.status} não aceita mudanças nos cupons")
    return evento


def _cupom_do_evento(db: Session, evento_id: int, cupom_id: int) -> Cupom:
    # FOR UPDATE: não deixa o cupom mudar no meio de uma compra
    cupom = db.scalar(select(Cupom).where(Cupom.id == cupom_id, Cupom.evento_id == evento_id).with_for_update())
    if cupom is None:
        raise HTTPException(404, "Cupom não encontrado")
    return cupom


def _validade_futura(data: datetime | None) -> datetime | None:
    if data is None:
        return None
    data = com_fuso(data)
    if data <= datetime.now(timezone.utc):
        raise HTTPException(422, "A validade do cupom deve ser no futuro")
    return data


@router.get("", response_model=list[CupomResposta], summary="Listar cupons do evento", responses=_ERROS)
def listar_cupons(evento_id: int, usuario: Usuario = Depends(exigir_organizador), db: Session = Depends(get_db)):
    _evento_do_dono(db, evento_id, usuario)
    return db.scalars(select(Cupom).where(Cupom.evento_id == evento_id).order_by(Cupom.id)).all()


@router.post(
    "",
    response_model=CupomResposta,
    status_code=201,
    summary="Criar cupom",
    responses={**_ERROS, 409: {"description": "Código repetido, ou evento cancelado/encerrado"}},
)
def criar_cupom(
    evento_id: int,
    dados: CupomCriar,
    usuario: Usuario = Depends(exigir_organizador),
    db: Session = Depends(get_db),
):
    """`percentual`: desconto em %. `valor`: desconto em reais.

    Cada conta usa um cupom por evento, e o desconto vale em um ingresso da compra (o mais caro)."""
    _evento_do_dono(db, evento_id, usuario, editar=True)
    cupom = Cupom(
        evento_id=evento_id,
        codigo=dados.codigo,
        tipo=dados.tipo,
        valor=dados.valor,
        limite_usos=dados.limite_usos,
        valido_ate=_validade_futura(dados.valido_ate),
    )
    db.add(cupom)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, f"Já existe um cupom {dados.codigo} neste evento") from None
    db.refresh(cupom)
    return cupom


@router.patch(
    "/{cupom_id}",
    response_model=CupomResposta,
    summary="Editar, desativar ou reativar cupom",
    description="Muda o limite, a validade ou a situação. O código e o desconto não mudam: crie outro cupom.",
    responses={**_ERROS, 409: {"description": "Limite abaixo dos usos, ou evento cancelado/encerrado"}},
)
def atualizar_cupom(
    evento_id: int,
    cupom_id: int,
    dados: CupomAtualizar,
    usuario: Usuario = Depends(exigir_organizador),
    db: Session = Depends(get_db),
):
    _evento_do_dono(db, evento_id, usuario, editar=True)
    cupom = _cupom_do_evento(db, evento_id, cupom_id)
    campos = dados.model_dump(exclude_unset=True)
    if campos.get("limite_usos") is not None and campos["limite_usos"] < cupom.usos:
        raise HTTPException(409, f"O cupom já foi usado {cupom.usos} vez(es); o limite não pode ficar abaixo disso")
    if "limite_usos" in campos:
        cupom.limite_usos = campos["limite_usos"]
    if "valido_ate" in campos:
        cupom.valido_ate = _validade_futura(campos["valido_ate"])
    if campos.get("ativo") is not None:
        cupom.ativo = campos["ativo"]
    db.commit()
    db.refresh(cupom)
    return cupom


@router.delete(
    "/{cupom_id}",
    status_code=204,
    summary="Apagar cupom",
    responses={**_ERROS, 409: {"description": "Cupom já usado em alguma compra"}},
)
def apagar_cupom(
    evento_id: int,
    cupom_id: int,
    usuario: Usuario = Depends(exigir_organizador),
    db: Session = Depends(get_db),
):
    _evento_do_dono(db, evento_id, usuario)
    cupom = _cupom_do_evento(db, evento_id, cupom_id)
    if db.scalar(select(Pedido.id).where(Pedido.cupom_id == cupom.id).limit(1)):
        raise HTTPException(409, "Este cupom já foi usado em uma compra. Desative-o em vez de apagar.")
    db.delete(cupom)
    db.commit()


@router.post(
    "/conferir",
    response_model=CupomConferido,
    summary="Conferir cupom antes de comprar",
    responses={404: {"description": "Cupom inválido"}, 409: {"description": "Cupom vencido, esgotado, ou a conta já usou um cupom neste evento"}},
)
def conferir_cupom(
    evento_id: int,
    dados: CupomConferir,
    usuario: Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """Só informa o desconto. O uso é contado na compra (`POST /pedidos` com `cupom`)."""
    evento = db.get(Evento, evento_id)
    if evento is None or evento.status != "publicado":
        raise HTTPException(404, "Evento não encontrado")
    return buscar_cupom(db, evento_id, dados.codigo, usuario.id)
