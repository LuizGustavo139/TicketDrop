from collections import defaultdict
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import case, func, select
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

# Tudo é contado a partir dos ingressos de pedidos pagos:
# - vendidos: ingressos que NÃO foram cancelados (válidos ou já usados)
# - cancelados: ingressos cancelados (ex.: o evento foi cancelado)
# - receita: soma do preço PAGO nos ingressos não cancelados. Não muda se o
#   organizador alterar o preço depois, e não inclui o que foi cancelado.

_CANCELADO = Ingresso.status == "cancelado"
_VENDIDOS = func.count(case((~_CANCELADO, Ingresso.id)))
_CANCELADOS = func.count(case((_CANCELADO, Ingresso.id)))
_USADOS = func.count(case((Ingresso.status == "usado", Ingresso.id)))
_RECEITA = func.coalesce(func.sum(case((~_CANCELADO, Ingresso.preco_pago))), 0)


def _dec(valor) -> Decimal:
    return Decimal(str(valor or 0))


def _ocupacao(vendidos: int, capacidade: int) -> float:
    return round(vendidos * 100 / capacidade, 1) if capacidade else 0.0


def _numeros_por(coluna, *filtros, db: Session) -> dict:
    """{valor da coluna: (vendidos, cancelados, usados, receita)} para os ingressos pagos."""
    linhas = db.execute(
        select(coluna, _VENDIDOS, _CANCELADOS, _USADOS, _RECEITA)
        .select_from(Ingresso)
        .join(Pedido, Ingresso.pedido_id == Pedido.id)
        .join(TipoIngresso, Ingresso.tipo_ingresso_id == TipoIngresso.id)
        .where(Pedido.status == "pago", *filtros)
        .group_by(coluna)
    ).all()
    return {chave: (int(v), int(c), int(u), _dec(r)) for chave, v, c, u, r in linhas}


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
    capacidade = func.coalesce(func.sum(TipoIngresso.quantidade_total), 0)
    linhas = db.execute(
        select(Evento.id, Evento.titulo, Evento.data_hora, Evento.status, capacidade)
        .outerjoin(TipoIngresso, TipoIngresso.evento_id == Evento.id)
        .where(Evento.organizador_id == usuario.id)
        .group_by(Evento.id, Evento.titulo, Evento.data_hora, Evento.status)
        .order_by(Evento.data_hora.desc())
    ).all()

    numeros = _numeros_por(
        TipoIngresso.evento_id,
        TipoIngresso.evento_id.in_(select(Evento.id).where(Evento.organizador_id == usuario.id)),
        db=db,
    )

    eventos = []
    for eid, titulo, data_hora, status, cap in linhas:
        vendidos, cancelados, usados, receita = numeros.get(eid, (0, 0, 0, Decimal("0")))
        eventos.append(
            ResumoEvento(
                evento_id=eid,
                titulo=titulo,
                data_hora=data_hora,
                status=status,
                ingressos_vendidos=vendidos,
                ingressos_cancelados=cancelados,
                capacidade=int(cap),
                ingressos_usados=usados,
                receita=receita,
                ocupacao=_ocupacao(vendidos, int(cap)),
            )
        )
    return RelatorioGeral(
        ingressos_vendidos=sum(e.ingressos_vendidos for e in eventos),
        ingressos_cancelados=sum(e.ingressos_cancelados for e in eventos),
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

    numeros = _numeros_por(Ingresso.tipo_ingresso_id, TipoIngresso.evento_id == evento.id, db=db)

    tipos = []
    for t in evento.tipos_ingresso:
        vendidos, cancelados, usados, receita = numeros.get(t.id, (0, 0, 0, Decimal("0")))
        tipos.append(
            RelatorioTipo(
                tipo_ingresso_id=t.id,
                nome=t.nome,
                preco=t.preco,
                quantidade_total=t.quantidade_total,
                quantidade_vendida=vendidos,
                ingressos_cancelados=cancelados,
                ingressos_usados=usados,
                receita=receita,
            )
        )

    # Vendas por dia (no horário de Brasília), sem os ingressos cancelados
    vendas = db.execute(
        select(Pedido.criado_em, Ingresso.preco_pago)
        .select_from(Ingresso)
        .join(Pedido, Ingresso.pedido_id == Pedido.id)
        .join(TipoIngresso, Ingresso.tipo_ingresso_id == TipoIngresso.id)
        .where(TipoIngresso.evento_id == evento.id, Pedido.status == "pago", ~_CANCELADO)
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
        ingressos_cancelados=sum(t.ingressos_cancelados for t in tipos),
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
