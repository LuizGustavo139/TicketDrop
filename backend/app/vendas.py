"""Regras de venda usadas por mais de uma rota: cupom, desconto, vagas e lista de espera."""
import html
from collections import Counter
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app import email as correio
from app.config import settings
from app.models import Cupom, Evento, Ingresso, ListaEspera, Pedido, TipoIngresso, Usuario
from app.utils import com_fuso, formatar_data_br

CENTAVO = Decimal("0.01")


def buscar_cupom(db: Session, evento_id: int, codigo: str, usuario_id: int, travar: bool = False) -> Cupom:
    """Encontra um cupom que esta conta pode usar agora, ou explica por que não pode.

    Cada conta usa um cupom por evento. Se a compra com cupom foi toda cancelada, pode usar de novo.
    Na compra, quem chama já travou a conta: duas compras simultâneas não burlam a regra.
    """
    consulta = select(Cupom).where(Cupom.evento_id == evento_id, Cupom.codigo == codigo)
    if travar:
        # Duas compras ao mesmo tempo não passam do limite de usos
        consulta = consulta.with_for_update().execution_options(populate_existing=True)
    cupom = db.scalar(consulta)
    if cupom is None or not cupom.ativo:
        raise HTTPException(404, "Cupom inválido para este evento")
    if cupom.valido_ate and com_fuso(cupom.valido_ate) <= datetime.now(timezone.utc):
        raise HTTPException(409, "Este cupom já venceu")
    if cupom.limite_usos is not None and cupom.usos >= cupom.limite_usos:
        raise HTTPException(409, "Este cupom já atingiu o limite de usos")
    ja_usou = db.scalar(
        select(Pedido.id)
        .join(Cupom, Pedido.cupom_id == Cupom.id)
        .join(Ingresso, Ingresso.pedido_id == Pedido.id)
        .where(Pedido.usuario_id == usuario_id, Cupom.evento_id == evento_id, Ingresso.status != "cancelado")
        .limit(1)
    )
    if ja_usou:
        raise HTTPException(409, "Você já usou um cupom neste evento. É um por conta.")
    return cupom


def preco_com_cupom(preco: Decimal, cupom: Cupom | None) -> Decimal:
    """Preço de UM ingresso com o desconto (nunca fica negativo)."""
    if cupom is None:
        return preco
    if cupom.tipo == "percentual":
        return (preco * (100 - cupom.valor) / 100).quantize(CENTAVO, ROUND_HALF_UP)
    return max(preco - cupom.valor, Decimal("0.00"))


def cancelar_e_devolver_vagas(db: Session, ingressos: list[Ingresso]) -> None:
    """Cancela ingressos (já travados por quem chama) e põe as vagas de volta à venda.

    Se a compra inteira ficou cancelada, o uso do cupom também volta.
    Os travamentos seguem sempre a ordem pedidos -> tipos -> cupons.
    """
    if not ingressos:
        return
    for ingresso in ingressos:
        ingresso.status = "cancelado"
    db.flush()

    pedidos = db.scalars(
        select(Pedido)
        .where(Pedido.id.in_({i.pedido_id for i in ingressos}))
        .order_by(Pedido.id)
        .with_for_update()
    ).all()

    vagas = Counter(i.tipo_ingresso_id for i in ingressos)
    tipos = db.scalars(
        select(TipoIngresso)
        .where(TipoIngresso.id.in_(vagas))
        .order_by(TipoIngresso.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    for tipo in tipos:
        tipo.quantidade_vendida = max(0, tipo.quantidade_vendida - vagas[tipo.id])

    usos: Counter = Counter()
    for pedido in pedidos:
        if pedido.cupom_id is None:
            continue
        restam = db.scalar(
            select(func.count(Ingresso.id)).where(Ingresso.pedido_id == pedido.id, Ingresso.status != "cancelado")
        )
        if not restam:
            usos[pedido.cupom_id] += 1
    if usos:
        for cupom in db.scalars(
            select(Cupom)
            .where(Cupom.id.in_(usos))
            .order_by(Cupom.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ):
            cupom.usos = max(0, cupom.usos - usos[cupom.id])


# ------------------------------------------------------------- lista de espera
def tem_ingresso_a_venda(evento: Evento) -> bool:
    """Há algum tipo de ingresso que dá para comprar agora (com vaga e no período de venda)?"""
    return any(t.disponiveis > 0 and t.situacao_venda == "aberta" for t in evento.tipos_ingresso)


def quem_avisar_de_vaga(db: Session, evento_ids) -> list[tuple]:
    """Se abriu vaga, marca como avisado quem está na lista e devolve os dados para o e-mail.

    Chame antes do commit, na mesma transação que abriu a vaga. Todos são avisados
    juntos: quem comprar primeiro leva.
    """
    db.flush()  # grava as vagas devolvidas antes de conferir (a sessão não faz isso sozinha)
    avisos = []
    agora = datetime.now(timezone.utc)
    for evento_id in set(evento_ids):
        evento = db.scalar(
            select(Evento).options(selectinload(Evento.tipos_ingresso)).where(Evento.id == evento_id)
            .execution_options(populate_existing=True)
        )
        if (evento is None or evento.status != "publicado" or com_fuso(evento.data_hora) <= agora
                or not tem_ingresso_a_venda(evento)):
            continue
        esperando = db.execute(
            select(ListaEspera, Usuario.email, Usuario.nome)
            .join(Usuario, ListaEspera.usuario_id == Usuario.id)
            .where(ListaEspera.evento_id == evento_id, ListaEspera.avisado_em.is_(None), Usuario.ativo)
            .with_for_update(of=ListaEspera)
        ).all()
        for item, email, nome in esperando:
            item.avisado_em = agora
            avisos.append((email, nome, evento.titulo, formatar_data_br(evento.data_hora), evento.id))
    return avisos


def agendar_avisos_de_vaga(background: BackgroundTasks, avisos: list[tuple]) -> None:
    for aviso in avisos:
        background.add_task(enviar_aviso_vaga, *aviso)


def enviar_aviso_vaga(email: str, nome: str, evento: str, quando: str, evento_id: int) -> None:
    """E-mail para quem estava na lista de espera. Roda depois da resposta."""
    link = f"{settings.frontend_url.rstrip('/')}/evento.html?id={evento_id}"
    try:
        correio.enviar_email(
            para=email,
            assunto=f"Abriu vaga: {evento}",
            texto=(
                f"Olá, {nome}!\n\nAbriu vaga para \"{evento}\" ({quando}). Todos da lista de espera "
                f"foram avisados ao mesmo tempo: quem comprar primeiro leva.\n\nComprar: {link}"
            ),
            html=correio.html_simples(
                "Abriu vaga!",
                [f"Olá, {html.escape(nome)}! Abriu vaga para <b>{html.escape(evento)}</b> ({html.escape(quando)})."],
                correio.bloco_botao(html.escape(link), "Comprar agora"),
                ["Todos da lista de espera foram avisados ao mesmo tempo: quem comprar primeiro leva."],
            ),
        )
    except correio.FalhaEnvio:
        pass
