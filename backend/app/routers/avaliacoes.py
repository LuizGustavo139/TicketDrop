"""Avaliação dos eventos: nota de 1 a 5 e comentário, só de quem entrou no evento."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import exigir_admin, get_usuario_atual, get_usuario_opcional
from app.models import Avaliacao, Evento, Ingresso, TipoIngresso, Usuario
from app.schemas import AvaliacaoEnviar, AvaliacaoPublica, AvaliacoesEvento

router = APIRouter(tags=["Avaliações"])


def primeiro_nome(nome: str) -> str:
    return (nome or "").strip().split(" ")[0] or "Alguém"


def entrou_no_evento(db: Session, usuario_id: int, evento_id: int) -> bool:
    """Tem algum ingresso deste evento que já passou pela portaria?"""
    return db.scalar(
        select(Ingresso.id)
        .join(TipoIngresso, Ingresso.tipo_ingresso_id == TipoIngresso.id)
        .where(TipoIngresso.evento_id == evento_id, Ingresso.dono_id == usuario_id, Ingresso.status == "usado")
        .limit(1)
    ) is not None


def media_e_total(db: Session, *filtros) -> tuple[float | None, int]:
    """Média (1 casa) e quantidade das avaliações de contas ativas."""
    media, total = db.execute(
        select(func.avg(Avaliacao.nota), func.count(Avaliacao.id))
        .join(Usuario, Avaliacao.usuario_id == Usuario.id)
        .where(Usuario.ativo, *filtros)
    ).one()
    return (round(float(media), 1) if media is not None else None), int(total)


def _evento_visivel(db: Session, evento_id: int) -> Evento:
    evento = db.get(Evento, evento_id)
    if evento is None or evento.status == "rascunho":
        raise HTTPException(404, "Evento não encontrado")
    return evento


@router.get(
    "/eventos/{evento_id}/avaliacoes",
    response_model=AvaliacoesEvento,
    summary="Avaliações de um evento",
    description="Público. Logado, diz também se você pode avaliar e qual foi a sua avaliação. Mostra só o primeiro nome de cada pessoa.",
)
def listar(evento_id: int, usuario: Usuario | None = Depends(get_usuario_opcional), db: Session = Depends(get_db)):
    _evento_visivel(db, evento_id)
    media, total = media_e_total(db, Avaliacao.evento_id == evento_id)
    linhas = db.execute(
        select(Avaliacao, Usuario.nome)
        .join(Usuario, Avaliacao.usuario_id == Usuario.id)
        .where(Avaliacao.evento_id == evento_id, Usuario.ativo)
        .order_by(Avaliacao.atualizado_em.desc())
        .limit(50)
    ).all()
    minha = None
    if usuario:
        minha = db.scalar(select(Avaliacao).where(Avaliacao.evento_id == evento_id, Avaliacao.usuario_id == usuario.id))
    publicas = [
        AvaliacaoPublica(id=a.id, nome=primeiro_nome(nome), nota=a.nota, comentario=a.comentario, criado_em=a.atualizado_em)
        for a, nome in linhas
    ]
    return AvaliacoesEvento(
        media=media,
        total=total,
        avaliacoes=publicas,
        pode_avaliar=bool(usuario and entrou_no_evento(db, usuario.id, evento_id)),
        minha=AvaliacaoEnviar(nota=minha.nota, comentario=minha.comentario) if minha else None,
    )


@router.put(
    "/eventos/{evento_id}/avaliacoes/minha",
    response_model=AvaliacaoEnviar,
    summary="Avaliar o evento (ou mudar a avaliação)",
    responses={403: {"description": "Só quem entrou no evento pode avaliar"}, 404: {"description": "Evento não encontrado"}},
)
def avaliar(
    evento_id: int,
    dados: AvaliacaoEnviar,
    usuario: Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    _evento_visivel(db, evento_id)
    if not entrou_no_evento(db, usuario.id, evento_id):
        raise HTTPException(403, "Só quem entrou no evento pode avaliar")
    agora = datetime.now(timezone.utc)
    item = db.scalar(select(Avaliacao).where(Avaliacao.evento_id == evento_id, Avaliacao.usuario_id == usuario.id))
    if item is None:
        item = Avaliacao(evento_id=evento_id, usuario_id=usuario.id, criado_em=agora)
        db.add(item)
    item.nota, item.comentario, item.atualizado_em = dados.nota, dados.comentario, agora
    try:
        db.commit()
    except IntegrityError:  # duas avaliações ao mesmo tempo: a outra já gravou
        db.rollback()
        raise HTTPException(409, "Sua avaliação acabou de ser salva. Recarregue a página.") from None
    return dados


@router.delete("/eventos/{evento_id}/avaliacoes/minha", status_code=204, summary="Apagar a minha avaliação")
def apagar_minha(evento_id: int, usuario: Usuario = Depends(get_usuario_atual), db: Session = Depends(get_db)):
    db.execute(delete(Avaliacao).where(Avaliacao.evento_id == evento_id, Avaliacao.usuario_id == usuario.id))
    db.commit()


@router.delete(
    "/admin/avaliacoes/{avaliacao_id}",
    status_code=204,
    summary="Remover avaliação (moderação)",
    tags=["Administração"],
    responses={404: {"description": "Avaliação não encontrada"}},
)
def remover(avaliacao_id: int, admin: Usuario = Depends(exigir_admin), db: Session = Depends(get_db)):
    item = db.get(Avaliacao, avaliacao_id)
    if item is None:
        raise HTTPException(404, "Avaliação não encontrada")
    db.delete(item)
    db.commit()
