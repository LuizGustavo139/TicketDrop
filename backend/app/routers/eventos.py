from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.deps import exigir_organizador, get_usuario_opcional
from app.models import Evento, TipoIngresso, Usuario
from app.schemas import (
    EventoAtualizar,
    EventoCriar,
    EventoResposta,
    TipoIngressoAtualizar,
    TipoIngressoCriar,
    TipoIngressoResposta,
)

router = APIRouter(prefix="/eventos", tags=["Eventos"])

FUSO_BR = timezone(timedelta(hours=-3))


# ------------------------------------------------------------------ helpers
def _com_fuso(data: datetime) -> datetime:
    """Se a data veio sem fuso horário, assume o horário de Brasília."""
    return data if data.tzinfo else data.replace(tzinfo=FUSO_BR)


def _exigir_data_futura(data: datetime) -> datetime:
    data = _com_fuso(data)
    if data <= datetime.now(timezone.utc):
        raise HTTPException(422, "A data do evento deve ser no futuro")
    return data


def _carregar_evento(db: Session, evento_id: int) -> Evento:
    evento = db.scalar(
        select(Evento)
        .options(selectinload(Evento.tipos_ingresso))
        .where(Evento.id == evento_id)
        .execution_options(populate_existing=True)
    )
    if evento is None:
        raise HTTPException(404, "Evento não encontrado")
    return evento


def _exigir_dono(evento: Evento, usuario: Usuario) -> None:
    if evento.organizador_id != usuario.id:
        raise HTTPException(403, "Esse evento pertence a outro organizador")


def _carregar_tipo(db: Session, evento: Evento, tipo_id: int) -> TipoIngresso:
    tipo = db.get(TipoIngresso, tipo_id)
    if tipo is None or tipo.evento_id != evento.id:
        raise HTTPException(404, "Tipo de ingresso não encontrado")
    return tipo


def _so_campos_enviados(dados) -> dict:
    """Pega só o que o cliente mandou. Campos obrigatórios não aceitam null."""
    campos = dados.model_dump(exclude_unset=True)
    return {k: v for k, v in campos.items() if v is not None or k == "descricao"}


# ------------------------------------------------------------ rotas públicas
@router.get("", response_model=list[EventoResposta], summary="Listar eventos publicados")
def listar_eventos(
    busca: str | None = Query(None, max_length=100, description="Busca no título"),
    limite: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """Eventos publicados que ainda não aconteceram, do mais próximo ao mais distante."""
    consulta = (
        select(Evento)
        .options(selectinload(Evento.tipos_ingresso))
        .where(
            Evento.status == "publicado",
            Evento.data_hora >= datetime.now(timezone.utc),
        )
    )
    if busca:
        consulta = consulta.where(Evento.titulo.ilike(f"%{busca}%"))
    consulta = consulta.order_by(Evento.data_hora).limit(limite).offset(offset)
    return db.scalars(consulta).all()


# "/meus" precisa vir ANTES de "/{evento_id}", senão o FastAPI tenta ler "meus" como número
@router.get("/meus", response_model=list[EventoResposta], summary="Listar meus eventos")
def listar_meus_eventos(
    usuario: Usuario = Depends(exigir_organizador),
    db: Session = Depends(get_db),
):
    """Todos os eventos do organizador logado, inclusive rascunhos."""
    consulta = (
        select(Evento)
        .options(selectinload(Evento.tipos_ingresso))
        .where(Evento.organizador_id == usuario.id)
        .order_by(Evento.data_hora.desc())
    )
    return db.scalars(consulta).all()


@router.get(
    "/{evento_id}",
    response_model=EventoResposta,
    summary="Detalhar evento",
    description="Público para eventos publicados. Rascunhos só aparecem para o organizador dono.",
    responses={404: {"description": "Evento não encontrado"}},
)
def detalhar_evento(
    evento_id: int,
    usuario: Usuario | None = Depends(get_usuario_opcional),
    db: Session = Depends(get_db),
):
    evento = _carregar_evento(db, evento_id)
    # Rascunho só o dono enxerga; para os outros é como se não existisse
    if evento.status == "rascunho" and (
        usuario is None or usuario.id != evento.organizador_id
    ):
        raise HTTPException(404, "Evento não encontrado")
    return evento


# ------------------------------------------------------- rotas do organizador
@router.post(
    "",
    response_model=EventoResposta,
    status_code=201,
    summary="Criar evento",
    responses={403: {"description": "Apenas organizadores"}, 422: {"description": "Dados inválidos ou data no passado"}},
)
def criar_evento(
    dados: EventoCriar,
    usuario: Usuario = Depends(exigir_organizador),
    db: Session = Depends(get_db),
):
    """Cria o evento como rascunho. Depois: crie os tipos de ingresso e publique."""
    evento = Evento(
        organizador_id=usuario.id,
        titulo=dados.titulo,
        descricao=dados.descricao,
        local=dados.local,
        data_hora=_exigir_data_futura(dados.data_hora),
        status="rascunho",
    )
    db.add(evento)
    db.commit()
    return _carregar_evento(db, evento.id)


@router.patch(
    "/{evento_id}",
    response_model=EventoResposta,
    summary="Atualizar ou publicar evento",
    responses={**{403: {"description": "Evento de outro organizador ou usuário não é organizador"}, 404: {"description": "Evento não encontrado"}}, 409: {"description": "Publicar exige ao menos um tipo de ingresso"}, 422: {"description": "Data no passado"}},
)
def atualizar_evento(
    evento_id: int,
    dados: EventoAtualizar,
    usuario: Usuario = Depends(exigir_organizador),
    db: Session = Depends(get_db),
):
    """Atualiza só os campos enviados. Para publicar: {"status": "publicado"}."""
    evento = _carregar_evento(db, evento_id)
    _exigir_dono(evento, usuario)
    campos = _so_campos_enviados(dados)

    if "data_hora" in campos:
        campos["data_hora"] = _exigir_data_futura(campos["data_hora"])

    if campos.get("status") == "publicado" and not evento.tipos_ingresso:
        raise HTTPException(
            409, "Crie pelo menos um tipo de ingresso antes de publicar o evento"
        )

    for campo, valor in campos.items():
        setattr(evento, campo, valor)
    db.commit()
    return _carregar_evento(db, evento_id)


@router.delete(
    "/{evento_id}",
    status_code=204,
    summary="Apagar evento",
    description="Só é possível se nenhum ingresso foi vendido. Caso contrário, mude o status para `cancelado`.",
    responses={**{403: {"description": "Evento de outro organizador ou usuário não é organizador"}, 404: {"description": "Evento não encontrado"}}, 409: {"description": "Evento com ingressos vendidos"}},
)
def apagar_evento(
    evento_id: int,
    usuario: Usuario = Depends(exigir_organizador),
    db: Session = Depends(get_db),
):
    evento = _carregar_evento(db, evento_id)
    _exigir_dono(evento, usuario)
    if any(t.quantidade_vendida > 0 for t in evento.tipos_ingresso):
        raise HTTPException(
            409,
            "Evento com ingressos vendidos não pode ser apagado. "
            "Mude o status para 'cancelado'.",
        )
    db.delete(evento)
    db.commit()


# --------------------------------------------------------- tipos de ingresso
@router.post(
    "/{evento_id}/tipos-ingresso",
    response_model=TipoIngressoResposta,
    status_code=201,
    summary="Criar tipo de ingresso",
    description="Cria um lote (ex.: Pista, VIP) com preço e quantidade para o evento.",
    responses={**{403: {"description": "Evento de outro organizador ou usuário não é organizador"}, 404: {"description": "Evento não encontrado"}}, 409: {"description": "Evento cancelado ou encerrado"}},
)
def criar_tipo_ingresso(
    evento_id: int,
    dados: TipoIngressoCriar,
    usuario: Usuario = Depends(exigir_organizador),
    db: Session = Depends(get_db),
):
    evento = _carregar_evento(db, evento_id)
    _exigir_dono(evento, usuario)
    if evento.status in ("cancelado", "encerrado"):
        raise HTTPException(409, f"Evento {evento.status} não aceita novos ingressos")

    tipo = TipoIngresso(
        evento_id=evento.id,
        nome=dados.nome,
        preco=dados.preco,
        quantidade_total=dados.quantidade_total,
    )
    db.add(tipo)
    db.commit()
    db.refresh(tipo)
    return tipo


@router.patch(
    "/{evento_id}/tipos-ingresso/{tipo_id}",
    response_model=TipoIngressoResposta,
    summary="Atualizar tipo de ingresso",
    responses={**{403: {"description": "Evento de outro organizador ou usuário não é organizador"}, 404: {"description": "Evento não encontrado"}}, 409: {"description": "Quantidade total abaixo do já vendido"}},
)
def atualizar_tipo_ingresso(
    evento_id: int,
    tipo_id: int,
    dados: TipoIngressoAtualizar,
    usuario: Usuario = Depends(exigir_organizador),
    db: Session = Depends(get_db),
):
    evento = _carregar_evento(db, evento_id)
    _exigir_dono(evento, usuario)
    tipo = _carregar_tipo(db, evento, tipo_id)
    campos = _so_campos_enviados(dados)

    nova_qtd = campos.get("quantidade_total")
    if nova_qtd is not None and nova_qtd < tipo.quantidade_vendida:
        raise HTTPException(
            409,
            f"Já foram vendidos {tipo.quantidade_vendida} ingressos; "
            "a quantidade total não pode ficar abaixo disso",
        )

    for campo, valor in campos.items():
        setattr(tipo, campo, valor)
    db.commit()
    db.refresh(tipo)
    return tipo


@router.delete(
    "/{evento_id}/tipos-ingresso/{tipo_id}",
    status_code=204,
    summary="Apagar tipo de ingresso",
    responses={**{403: {"description": "Evento de outro organizador ou usuário não é organizador"}, 404: {"description": "Evento não encontrado"}}, 409: {"description": "Tipo com ingressos vendidos, ou único tipo de evento publicado"}},
)
def apagar_tipo_ingresso(
    evento_id: int,
    tipo_id: int,
    usuario: Usuario = Depends(exigir_organizador),
    db: Session = Depends(get_db),
):
    evento = _carregar_evento(db, evento_id)
    _exigir_dono(evento, usuario)
    tipo = _carregar_tipo(db, evento, tipo_id)

    if tipo.quantidade_vendida > 0:
        raise HTTPException(409, "Esse tipo já tem ingressos vendidos e não pode ser apagado")
    if evento.status == "publicado" and len(evento.tipos_ingresso) == 1:
        raise HTTPException(
            409, "Evento publicado precisa de pelo menos um tipo de ingresso"
        )
    db.delete(tipo)
    db.commit()