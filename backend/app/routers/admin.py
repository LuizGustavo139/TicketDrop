from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import exigir_admin
from app.models import Evento, Ingresso, Pedido, TipoIngresso, Usuario
from app.routers.eventos import STATUS_FINAIS, _cancelar_ingressos, avisar_cancelamento
from app.schemas import EventoAdmin, ResumoAdmin, UsuarioAdmin
from app.utils import formatar_brl, formatar_data_br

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


# ----------------------------------------------------------- visão geral
@router.get("/resumo", response_model=ResumoAdmin, summary="Números gerais do sistema")
def resumo(db: Session = Depends(get_db)):
    ativos = Usuario.excluido_em.is_(None)
    por_tipo = dict(db.execute(
        select(Usuario.tipo, func.count()).where(ativos, Usuario.ativo).group_by(Usuario.tipo)
    ).all())
    desativadas = db.scalar(select(func.count()).where(ativos, Usuario.ativo.is_(False)))
    pendentes = db.scalar(select(func.count()).where(ativos, Usuario.organizador_status == "pendente"))
    novas = db.scalar(select(func.count()).where(ativos, Usuario.criado_em > datetime.now(timezone.utc) - timedelta(days=7)))
    por_status = dict(db.execute(select(Evento.status, func.count()).group_by(Evento.status)).all())
    # Vendas por situação do evento. Evento cancelado não entra nos totais: mesmo os
    # ingressos que já tinham sido usados na entrada não são receita de quem organizou.
    vendas = {
        status: (int(qtd), Decimal(str(valor)))
        for status, qtd, valor in db.execute(
            select(Evento.status, func.count(Ingresso.id), func.coalesce(func.sum(Ingresso.preco_pago), 0))
            .select_from(Ingresso)
            .join(Pedido, Ingresso.pedido_id == Pedido.id)
            .join(TipoIngresso, Ingresso.tipo_ingresso_id == TipoIngresso.id)
            .join(Evento, TipoIngresso.evento_id == Evento.id)
            .where(Pedido.status == "pago", Ingresso.status != "cancelado")
            .group_by(Evento.status)
        ).all()
    }
    validos = [v for s, v in vendas.items() if s != "cancelado"]
    vendidos = sum(q for q, _ in validos)
    receita = sum((r for _, r in validos), Decimal("0"))
    return ResumoAdmin(
        contas_por_tipo={t: por_tipo.get(t, 0) for t in ("cliente", "organizador", "admin")},
        contas_desativadas=desativadas,
        organizadores_pendentes=pendentes,
        novas_contas_7_dias=novas,
        eventos_por_status={s: por_status.get(s, 0) for s in ("rascunho", "publicado", "encerrado", "cancelado")},
        ingressos_vendidos=vendidos,
        receita=receita,
        receita_por_situacao={s: vendas.get(s, (0, Decimal("0")))[1] for s in ("publicado", "encerrado", "rascunho")},
    )


# ---------------------------------------------------------------- contas
@router.get("/usuarios", response_model=list[UsuarioAdmin], summary="Listar contas")
def listar_usuarios(
    busca: str | None = Query(None, max_length=100, description="Nome ou e-mail"),
    tipo: Literal["cliente", "organizador", "admin"] | None = None,
    limite: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """Contas não excluídas, das mais novas para as mais antigas."""
    consulta = select(Usuario).where(Usuario.excluido_em.is_(None))
    if busca:
        termo = f"%{busca}%"
        consulta = consulta.where(or_(Usuario.nome.ilike(termo), Usuario.email.ilike(termo)))
    if tipo:
        consulta = consulta.where(Usuario.tipo == tipo)
    return db.scalars(consulta.order_by(Usuario.criado_em.desc(), Usuario.id.desc()).limit(limite).offset(offset)).all()


def _conta_alteravel(db: Session, usuario_id: int, admin: Usuario) -> Usuario:
    usuario = db.get(Usuario, usuario_id)
    if usuario is None or usuario.excluido_em is not None:
        raise HTTPException(404, "Conta não encontrada")
    if usuario.id == admin.id:
        raise HTTPException(409, "Você não pode desativar a sua própria conta")
    if usuario.tipo == "admin":
        raise HTTPException(409, "Contas de administrador não podem ser desativadas por aqui")
    return usuario


@router.post(
    "/usuarios/{usuario_id}/desativar",
    response_model=UsuarioAdmin,
    summary="Desativar conta",
    description="A conta não entra mais e os logins abertos param de valer. Os ingressos continuam valendo.",
    responses={404: {"description": "Conta não encontrada"}, 409: {"description": "Própria conta ou administrador"}},
)
def desativar_usuario(usuario_id: int, admin: Usuario = Depends(exigir_admin), db: Session = Depends(get_db)):
    usuario = _conta_alteravel(db, usuario_id, admin)
    usuario.ativo = False
    db.commit()
    db.refresh(usuario)
    return usuario


@router.post(
    "/usuarios/{usuario_id}/reativar",
    response_model=UsuarioAdmin,
    summary="Reativar conta",
    responses={404: {"description": "Conta não encontrada"}, 409: {"description": "Própria conta ou administrador"}},
)
def reativar_usuario(usuario_id: int, admin: Usuario = Depends(exigir_admin), db: Session = Depends(get_db)):
    usuario = _conta_alteravel(db, usuario_id, admin)
    usuario.ativo = True
    db.commit()
    db.refresh(usuario)
    return usuario


# --------------------------------------------------------------- eventos
@router.get("/eventos", response_model=list[EventoAdmin], summary="Listar todos os eventos")
def listar_eventos(
    busca: str | None = Query(None, max_length=100, description="Nome do evento, local ou organizador"),
    status: Literal["rascunho", "publicado", "encerrado", "cancelado"] | None = None,
    limite: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    vendidos = (
        select(func.count(Ingresso.id))
        .join(Pedido, Ingresso.pedido_id == Pedido.id)
        .join(TipoIngresso, Ingresso.tipo_ingresso_id == TipoIngresso.id)
        .where(TipoIngresso.evento_id == Evento.id, Pedido.status == "pago", Ingresso.status != "cancelado")
        .scalar_subquery()
    )
    consulta = select(Evento, Usuario.nome, Usuario.email, vendidos).join(Usuario, Evento.organizador_id == Usuario.id)
    if busca:
        termo = f"%{busca}%"
        consulta = consulta.where(or_(Evento.titulo.ilike(termo), Evento.local.ilike(termo), Usuario.nome.ilike(termo)))
    if status:
        consulta = consulta.where(Evento.status == status)
    # Publicados primeiro, depois rascunhos e por último os encerrados/cancelados; dentro de cada grupo, os mais recentes
    ordem_status = case((Evento.status == "publicado", 0), (Evento.status == "rascunho", 1), else_=2)
    linhas = db.execute(consulta.order_by(ordem_status, Evento.data_hora.desc()).limit(limite).offset(offset)).all()
    return [
        EventoAdmin(
            id=e.id, titulo=e.titulo, status=e.status, data_hora=e.data_hora, local=e.local,
            organizador=nome, organizador_email=email, ingressos_vendidos=int(qtd or 0),
        )
        for e, nome, email, qtd in linhas
    ]


@router.post(
    "/eventos/{evento_id}/cancelar",
    response_model=EventoAdmin,
    summary="Cancelar evento (moderação)",
    description=(
        "Para eventos problemáticos. Funciona como o cancelamento feito pelo organizador: "
        "os ingressos válidos são cancelados e cada comprador recebe um e-mail."
    ),
    responses={404: {"description": "Evento não encontrado"}, 409: {"description": "Evento já cancelado ou encerrado"}},
)
def cancelar_evento(evento_id: int, background: BackgroundTasks, db: Session = Depends(get_db)):
    evento = db.get(Evento, evento_id)
    if evento is None:
        raise HTTPException(404, "Evento não encontrado")
    if evento.status in STATUS_FINAIS:
        raise HTTPException(409, f"Este evento já está {evento.status}")
    compradores = _cancelar_ingressos(db, evento)
    evento.status = "cancelado"
    db.commit()
    quando = formatar_data_br(evento.data_hora)
    for email, nome, quantidade, total in compradores:
        background.add_task(avisar_cancelamento, email, nome, evento.titulo, quando, quantidade, formatar_brl(total))
    organizador = db.get(Usuario, evento.organizador_id)
    return EventoAdmin(
        id=evento.id, titulo=evento.titulo, status=evento.status, data_hora=evento.data_hora, local=evento.local,
        organizador=organizador.nome, organizador_email=organizador.email, ingressos_vendidos=0,
    )
