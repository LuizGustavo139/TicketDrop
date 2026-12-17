from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.deps import get_usuario_atual
from app.models import Evento, Ingresso, Pedido, TipoIngresso, Usuario
from app.schemas import PedidoCriar, PedidoResposta
from app.utils import com_fuso

router = APIRouter(prefix="/pedidos", tags=["Pedidos"])

MAX_POR_TIPO = 10    # por compra, em cada tipo de ingresso
MAX_POR_PESSOA = 10  # por evento, somando todas as compras da pessoa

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
        409: {"description": "Evento fora de venda, já realizado, ingressos esgotados ou limite por pessoa atingido"},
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

    Cada pessoa pode ter no máximo MAX_POR_PESSOA ingressos por evento, somando
    todas as suas compras (ingressos cancelados não contam).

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
        # Trava a linha do comprador: duas compras da MESMA pessoa ao mesmo tempo
        # passam uma de cada vez, e o limite por pessoa não pode ser driblado.
        db.execute(select(Usuario.id).where(Usuario.id == usuario.id).with_for_update())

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

        _conferir_limite_por_pessoa(db, usuario, tipos, quantidades, eventos)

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


def _conferir_limite_por_pessoa(db: Session, usuario: Usuario, tipos, quantidades, eventos) -> None:
    pedindo: dict[int, int] = defaultdict(int)
    for tipo in tipos:
        pedindo[tipo.evento_id] += quantidades[tipo.id]

    ja_tem = dict(
        db.execute(
            select(TipoIngresso.evento_id, func.count(Ingresso.id))
            .select_from(Ingresso)
            .join(Pedido, Ingresso.pedido_id == Pedido.id)
            .join(TipoIngresso, Ingresso.tipo_ingresso_id == TipoIngresso.id)
            .where(
                Pedido.usuario_id == usuario.id,
                Pedido.status == "pago",
                Ingresso.status != "cancelado",
                TipoIngresso.evento_id.in_(pedindo),
            )
            .group_by(TipoIngresso.evento_id)
        ).all()
    )
    for evento_id, qtd in pedindo.items():
        tem = ja_tem.get(evento_id, 0)
        if tem + qtd > MAX_POR_PESSOA:
            restam = MAX_POR_PESSOA - tem
            detalhe = f"Você já tem {tem}; ainda pode comprar {restam}." if restam > 0 else f"Você já tem {tem}."
            raise HTTPException(
                409,
                f"Limite de {MAX_POR_PESSOA} ingressos por pessoa em '{eventos[evento_id].titulo}'. {detalhe}",
            )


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