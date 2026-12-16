from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.deps import get_usuario_atual
from app.models import Evento, Ingresso, Pedido, TipoIngresso, Usuario
from app.schemas import PedidoCriar, PedidoResposta
from app.utils import com_fuso

router = APIRouter(prefix="/pedidos", tags=["Pedidos"])

MAX_POR_TIPO = 10

# Carrega o pedido já com ingressos, tipos e eventos (evita consultas extras na resposta)
_CARREGAR_TUDO = (
    selectinload(Pedido.ingressos)
    .selectinload(Ingresso.tipo_ingresso)
    .selectinload(TipoIngresso.evento)
)


def _carregar_pedido(db: Session, pedido_id: int) -> Pedido:
    return db.scalars(
        select(Pedido)
        .options(_CARREGAR_TUDO)
        .where(Pedido.id == pedido_id)
        .execution_options(populate_existing=True)
    ).one()


@router.post(
    "",
    response_model=PedidoResposta,
    status_code=201,
    summary="Comprar ingressos",
    responses={
        401: {"description": "Token inválido ou expirado"},
        404: {"description": "Tipo de ingresso não encontrado"},
        409: {"description": "Evento fora de venda, já realizado ou ingressos esgotados"},
        422: {"description": "Dados inválidos ou mais de 10 ingressos por tipo"},
    },
)
def criar_pedido(
    dados: PedidoCriar,
    usuario: Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """Compra de ingressos.

    Tudo acontece numa única transação: ou o pedido inteiro é gravado, ou nada é.
    O SELECT ... FOR UPDATE trava as linhas dos lotes, então duas pessoas nunca
    conseguem comprar o mesmo último ingresso ao mesmo tempo.

    O pagamento é SIMULADO: o pedido já nasce como 'pago'.
    """
    # Junta itens repetidos do mesmo tipo
    quantidades: dict[int, int] = defaultdict(int)
    for item in dados.itens:
        quantidades[item.tipo_ingresso_id] += item.quantidade
    if any(qtd > MAX_POR_TIPO for qtd in quantidades.values()):
        raise HTTPException(422, f"Máximo de {MAX_POR_TIPO} ingressos por tipo")

    ids = sorted(quantidades)  # sempre na mesma ordem, para evitar travamento (deadlock)

    try:
        tipos = db.scalars(
            select(TipoIngresso)
            .where(TipoIngresso.id.in_(ids))
            .order_by(TipoIngresso.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()

        if len(tipos) != len(ids):
            raise HTTPException(404, "Tipo de ingresso não encontrado")

        eventos = {
            e.id: e
            for e in db.scalars(
                select(Evento).where(Evento.id.in_({t.evento_id for t in tipos}))
            )
        }

        agora = datetime.now(timezone.utc)
        total = Decimal("0.00")
        for tipo in tipos:
            evento = eventos[tipo.evento_id]
            if evento.status != "publicado":
                raise HTTPException(409, f"O evento '{evento.titulo}' não está à venda")
            if com_fuso(evento.data_hora) <= agora:
                raise HTTPException(409, f"O evento '{evento.titulo}' já aconteceu")

            qtd = quantidades[tipo.id]
            if tipo.disponiveis < qtd:
                if tipo.disponiveis == 0:
                    raise HTTPException(409, f"'{tipo.nome}' está esgotado")
                raise HTTPException(
                    409,
                    f"Restam apenas {tipo.disponiveis} ingressos de '{tipo.nome}'",
                )
            total += tipo.preco * qtd

        pedido = Pedido(usuario_id=usuario.id, valor_total=total, status="pago")
        db.add(pedido)
        for tipo in tipos:
            qtd = quantidades[tipo.id]
            tipo.quantidade_vendida += qtd
            for _ in range(qtd):
                pedido.ingressos.append(Ingresso(tipo_ingresso_id=tipo.id, preco_pago=tipo.preco))

        db.commit()
    except Exception:
        db.rollback()  # desfaz tudo e libera o travamento
        raise

    return _carregar_pedido(db, pedido.id)


@router.get(
    "/meus",
    response_model=list[PedidoResposta],
    summary="Listar meus pedidos",
    description="Pedidos do usuário logado, do mais recente ao mais antigo, com os ingressos.",
)
def listar_meus_pedidos(
    usuario: Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(Pedido)
        .options(_CARREGAR_TUDO)
        .where(Pedido.usuario_id == usuario.id)
        .order_by(Pedido.id.desc())
    ).all()