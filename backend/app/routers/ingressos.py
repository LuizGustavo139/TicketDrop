from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.deps import exigir_organizador, get_usuario_atual
from app.models import Ingresso, Pedido, TipoIngresso, Usuario
from app.schemas import IngressoDetalhe, ValidacaoResposta, ValidarIngresso
from app.utils import formatar_data_br

router = APIRouter(prefix="/ingressos", tags=["Ingressos"])

_CARREGAR_TUDO = selectinload(Ingresso.tipo_ingresso).selectinload(TipoIngresso.evento)


@router.get("/meus", response_model=list[IngressoDetalhe], summary="Listar meus ingressos")
def listar_meus_ingressos(
    usuario: Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """Ingressos comprados pelo usuário logado (para a tela 'Meus ingressos')."""
    return db.scalars(
        select(Ingresso)
        .join(Pedido, Ingresso.pedido_id == Pedido.id)
        .where(Pedido.usuario_id == usuario.id, Pedido.status == "pago")
        .options(_CARREGAR_TUDO)
        .order_by(Ingresso.id.desc())
    ).all()


@router.post(
    "/validar",
    response_model=ValidacaoResposta,
    summary="Validar ingresso na entrada",
    responses={
        403: {"description": "Não é organizador, ou o evento é de outro organizador"},
        404: {"description": "QR Code inválido"},
        409: {"description": "Ingresso já usado ou cancelado, ou evento cancelado"},
    },
)
def validar_ingresso(
    dados: ValidarIngresso,
    organizador: Usuario = Depends(exigir_organizador),
    db: Session = Depends(get_db),
):
    """Leitura do QR Code na entrada. Marca o ingresso como usado (uma única vez)."""
    try:
        # FOR UPDATE: se o mesmo QR for lido duas vezes ao mesmo tempo, só a primeira passa
        ingresso = db.scalar(
            select(Ingresso)
            .where(Ingresso.codigo_qr == dados.codigo_qr)
            .options(_CARREGAR_TUDO)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if ingresso is None:
            raise HTTPException(404, "Ingresso não encontrado (QR Code inválido)")

        evento = ingresso.tipo_ingresso.evento
        if evento.organizador_id != organizador.id:
            raise HTTPException(403, "Esse ingresso é de um evento de outro organizador")
        if evento.status == "cancelado":
            raise HTTPException(409, "O evento foi cancelado")
        if ingresso.status == "cancelado":
            raise HTTPException(409, "Ingresso cancelado")
        if ingresso.status == "usado":
            quando = formatar_data_br(ingresso.usado_em) if ingresso.usado_em else ""
            raise HTTPException(409, f"Ingresso já utilizado em {quando}".strip())

        ingresso.status = "usado"
        ingresso.usado_em = datetime.now(timezone.utc)
        db.commit()
    except Exception:
        db.rollback()
        raise

    ingresso = db.scalar(
        select(Ingresso)
        .where(Ingresso.id == ingresso.id)
        .options(_CARREGAR_TUDO)
        .execution_options(populate_existing=True)
    )
    return ValidacaoResposta(mensagem="Entrada liberada", ingresso=ingresso)