from collections import defaultdict
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.deps import exigir_organizador
from app.models import Evento, Ingresso, Pedido, TipoIngresso, Usuario
from app.schemas import (
    RelatorioEvento,
    RelatorioGeral,
    RelatorioTipo,
    ResumoEvento,
    VendaDia,
)
from app.utils import FUSO_BR, com_fuso

router = APIRouter(prefix="/relatorios", tags=["Relatórios"])

# A receita soma o preço PAGO em cada ingresso (gravado na compra), então não
# muda se o organizador alterar o preço do tipo de ingresso depois de vender.


def _dec(valor) -> Decimal:
    return Decimal(str(valor or 0))


def _ocupacao(vendidos: int, capacidade: int) -> float:
    return round(vendidos * 100 / capacidade, 1) if capacidade else 0.0


@router.get(
    "/eventos",
    response_model=RelatorioGeral,
    summary="Relatório geral",
    responses={403: {"description": "Apenas organizadores"}},
)
def relatorio_geral(
    usuario: Usuario = Depends(exigir_organizador),
    db: Session = Depends(get_db),
):
    """Resumo de todos os eventos do organizador logado (vendas, receita e entradas)."""
    vendidos = func.coalesce(func.sum(TipoIngresso.quantidade_vendida), 0)
    capacidade = func.coalesce(func.sum(TipoIngresso.quantidade_total), 0)

    linhas = db.execute(
        select(
            Evento.id, Evento.titulo, Evento.data_hora, Evento.status,
            vendidos, capacidade,
        )
        .outerjoin(TipoIngresso, TipoIngresso.evento_id == Evento.id)
        .where(Evento.organizador_id == usuario.id)
        .group_by(Evento.id, Evento.titulo, Evento.data_hora, Evento.status)
        .order_by(Evento.data_hora.desc())
    ).all()

    # Receita por evento: soma do preço pago nos ingressos de pedidos pagos
    receitas = dict(
        db.execute(
            select(TipoIngresso.evento_id, func.sum(Ingresso.preco_pago))
            .join(Ingresso, Ingresso.tipo_ingresso_id == TipoIngresso.id)
            .join(Pedido, Ingresso.pedido_id == Pedido.id)
            .join(Evento, Evento.id == TipoIngresso.evento_id)
            .where(Evento.organizador_id == usuario.id, Pedido.status == "pago")
            .group_by(TipoIngresso.evento_id)
        ).all()
    )

    # Ingressos já validados na entrada, por evento
    usados = dict(
        db.execute(
            select(TipoIngresso.evento_id, func.count(Ingresso.id))
            .join(Ingresso, Ingresso.tipo_ingresso_id == TipoIngresso.id)
            .join(Evento, Evento.id == TipoIngresso.evento_id)
            .where(Evento.organizador_id == usuario.id, Ingresso.status == "usado")
            .group_by(TipoIngresso.evento_id)
        ).all()
    )

    eventos = [
        ResumoEvento(
            evento_id=eid,
            titulo=titulo,
            data_hora=data_hora,
            status=status,
            ingressos_vendidos=int(v),
            capacidade=int(c),
            ingressos_usados=int(usados.get(eid, 0)),
            receita=_dec(receitas.get(eid)),
            ocupacao=_ocupacao(int(v), int(c)),
        )
        for eid, titulo, data_hora, status, v, c in linhas
    ]
    return RelatorioGeral(
        ingressos_vendidos=sum(e.ingressos_vendidos for e in eventos),
        ingressos_usados=sum(e.ingressos_usados for e in eventos),
        receita=sum((e.receita for e in eventos), Decimal("0")),
        eventos=eventos,
    )


@router.get(
    "/eventos/{evento_id}",
    response_model=RelatorioEvento,
    summary="Relatório de um evento",
    responses={
        403: {"description": "Evento de outro organizador"},
        404: {"description": "Evento não encontrado"},
    },
)
def relatorio_evento(
    evento_id: int,
    usuario: Usuario = Depends(exigir_organizador),
    db: Session = Depends(get_db),
):
    """Relatório detalhado de um evento: por tipo de ingresso e vendas por dia."""
    evento = db.scalar(
        select(Evento)
        .options(selectinload(Evento.tipos_ingresso))
        .where(Evento.id == evento_id)
    )
    if evento is None:
        raise HTTPException(404, "Evento não encontrado")
    if evento.organizador_id != usuario.id:
        raise HTTPException(403, "Esse evento pertence a outro organizador")

    ids_tipos = [t.id for t in evento.tipos_ingresso]

    usados_por_tipo = dict(
        db.execute(
            select(Ingresso.tipo_ingresso_id, func.count(Ingresso.id))
            .where(Ingresso.tipo_ingresso_id.in_(ids_tipos), Ingresso.status == "usado")
            .group_by(Ingresso.tipo_ingresso_id)
        ).all()
    )

    receita_por_tipo = dict(
        db.execute(
            select(Ingresso.tipo_ingresso_id, func.sum(Ingresso.preco_pago))
            .join(Pedido, Ingresso.pedido_id == Pedido.id)
            .where(Ingresso.tipo_ingresso_id.in_(ids_tipos), Pedido.status == "pago")
            .group_by(Ingresso.tipo_ingresso_id)
        ).all()
    )

    tipos = [
        RelatorioTipo(
            tipo_ingresso_id=t.id,
            nome=t.nome,
            preco=t.preco,
            quantidade_total=t.quantidade_total,
            quantidade_vendida=t.quantidade_vendida,
            ingressos_usados=int(usados_por_tipo.get(t.id, 0)),
            receita=_dec(receita_por_tipo.get(t.id)),
        )
        for t in evento.tipos_ingresso
    ]

    # Vendas por dia (no horário de Brasília). Um registro por ingresso vendido.
    vendas = db.execute(
        select(Pedido.criado_em, Ingresso.preco_pago)
        .select_from(Ingresso)
        .join(Pedido, Ingresso.pedido_id == Pedido.id)
        .join(TipoIngresso, Ingresso.tipo_ingresso_id == TipoIngresso.id)
        .where(TipoIngresso.evento_id == evento.id, Pedido.status == "pago")
    ).all()
    por_dia: dict = defaultdict(lambda: [0, Decimal("0")])
    for criado_em, preco in vendas:
        dia = com_fuso(criado_em).astimezone(FUSO_BR).date()
        por_dia[dia][0] += 1
        por_dia[dia][1] += _dec(preco)

    vendidos = sum(t.quantidade_vendida for t in tipos)
    capacidade = sum(t.quantidade_total for t in tipos)
    resumo = ResumoEvento(
        evento_id=evento.id,
        titulo=evento.titulo,
        data_hora=evento.data_hora,
        status=evento.status,
        ingressos_vendidos=vendidos,
        capacidade=capacidade,
        ingressos_usados=sum(t.ingressos_usados for t in tipos),
        receita=sum((t.receita for t in tipos), Decimal("0")),
        ocupacao=_ocupacao(vendidos, capacidade),
    )
    return RelatorioEvento(
        evento=resumo,
        tipos=tipos,
        vendas_por_dia=[
            VendaDia(data=dia, ingressos=q, receita=r)
            for dia, (q, r) in sorted(por_dia.items())
        ],
    )