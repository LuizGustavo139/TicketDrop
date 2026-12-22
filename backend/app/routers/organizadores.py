"""Página pública de cada organizador."""
from datetime import datetime, timezone

import html

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app import email as correio
from app.config import settings
from app.database import get_db
from app.deps import get_usuario_atual, get_usuario_opcional
from app.models import Avaliacao, Evento, Seguidor, Usuario
from app.utils import com_fuso, formatar_data_br
from app.routers.avaliacoes import media_e_total
from app.schemas import OrganizadorPublico, SituacaoSeguir

router = APIRouter(prefix="/organizadores", tags=["Organizadores"])


@router.get(
    "/{organizador_id}",
    response_model=OrganizadorPublico,
    summary="Página pública do organizador",
    description="Nome, desde quando organiza, os próximos eventos publicados e quantos já aconteceram. Não mostra o e-mail.",
    responses={404: {"description": "Organizador não encontrado"}},
)
def ver_organizador(
    organizador_id: int,
    usuario: Usuario | None = Depends(get_usuario_opcional),
    db: Session = Depends(get_db),
):
    org = _organizador(db, organizador_id)
    agora = datetime.now(timezone.utc)
    proximos = db.scalars(
        select(Evento)
        .options(selectinload(Evento.tipos_ingresso), selectinload(Evento.organizador))
        .where(Evento.organizador_id == org.id, Evento.status == "publicado", Evento.data_hora >= agora)
        .order_by(Evento.data_hora)
    ).all()
    realizados = db.scalar(
        select(func.count(Evento.id)).where(
            Evento.organizador_id == org.id,
            (Evento.status == "encerrado") | ((Evento.status == "publicado") & (Evento.data_hora < agora)),
        )
    )
    media, total = media_e_total(db, Avaliacao.evento_id.in_(select(Evento.id).where(Evento.organizador_id == org.id)))
    return OrganizadorPublico(
        id=org.id,
        nome=org.nome,
        foto_url=org.foto_url,
        organizador_desde=org.criado_em,
        eventos=proximos,
        eventos_realizados=realizados,
        nota_media=media,
        total_avaliacoes=total,
        seguidores=_contar_seguidores(db, org.id),
        seguindo=bool(usuario and _segue(db, usuario.id, org.id)),
    )


# ------------------------------------------------------------------ seguir
def _organizador(db: Session, organizador_id: int) -> Usuario:
    org = db.get(Usuario, organizador_id)
    if org is None or org.tipo != "organizador" or not org.ativo or org.excluido_em:
        raise HTTPException(404, "Organizador não encontrado")
    return org


def _segue(db: Session, usuario_id: int, organizador_id: int) -> bool:
    return db.scalar(
        select(Seguidor.id).where(Seguidor.organizador_id == organizador_id, Seguidor.usuario_id == usuario_id)
    ) is not None


def _contar_seguidores(db: Session, organizador_id: int) -> int:
    return db.scalar(
        select(func.count(Seguidor.id)).join(Usuario, Seguidor.usuario_id == Usuario.id)
        .where(Seguidor.organizador_id == organizador_id, Usuario.ativo)
    )


@router.post(
    "/{organizador_id}/seguir",
    response_model=SituacaoSeguir,
    summary="Seguir organizador",
    description="Você passa a receber um e-mail quando ele publicar um evento novo.",
    responses={404: {"description": "Organizador não encontrado"}, 409: {"description": "Não dá para seguir a si mesmo"}},
)
def seguir(organizador_id: int, usuario: Usuario = Depends(get_usuario_atual), db: Session = Depends(get_db)):
    org = _organizador(db, organizador_id)
    if org.id == usuario.id:
        raise HTTPException(409, "Você não pode seguir a si mesmo")
    if not _segue(db, usuario.id, org.id):
        db.add(Seguidor(organizador_id=org.id, usuario_id=usuario.id, criado_em=datetime.now(timezone.utc)))
        try:
            db.commit()
        except IntegrityError:  # dois cliques ao mesmo tempo: já está seguindo
            db.rollback()
    return SituacaoSeguir(seguindo=True, seguidores=_contar_seguidores(db, org.id))


@router.delete("/{organizador_id}/seguir", response_model=SituacaoSeguir, summary="Deixar de seguir organizador")
def deixar_de_seguir(organizador_id: int, usuario: Usuario = Depends(get_usuario_atual), db: Session = Depends(get_db)):
    db.execute(delete(Seguidor).where(Seguidor.organizador_id == organizador_id, Seguidor.usuario_id == usuario.id))
    db.commit()
    return SituacaoSeguir(seguindo=False, seguidores=_contar_seguidores(db, organizador_id))


def quem_avisar_de_evento_novo(db: Session, evento: Evento) -> list[tuple]:
    """Na primeira publicação de um evento futuro, marca o aviso e devolve os seguidores para o e-mail.

    Chame antes do commit. Voltar a rascunho e publicar de novo não avisa outra vez.
    """
    if evento.status != "publicado" or evento.seguidores_avisados_em is not None:
        return []
    agora = datetime.now(timezone.utc)
    evento.seguidores_avisados_em = agora
    if com_fuso(evento.data_hora) <= agora:
        return []
    org = db.get(Usuario, evento.organizador_id)
    pessoas = db.execute(
        select(Usuario.email, Usuario.nome)
        .join(Seguidor, Seguidor.usuario_id == Usuario.id)
        .where(Seguidor.organizador_id == evento.organizador_id, Usuario.ativo)
    ).all()
    quando = formatar_data_br(evento.data_hora)
    return [(email, nome, org.nome, org.id, evento.titulo, quando, evento.local, evento.id) for email, nome in pessoas]


def avisar_evento_novo(email: str, nome: str, organizador: str, organizador_id: int, evento: str,
                       quando: str, local: str, evento_id: int) -> None:
    """E-mail para quem segue o organizador. Roda depois da resposta."""
    base = settings.frontend_url.rstrip("/")
    link, pagina = f"{base}/evento.html?id={evento_id}", f"{base}/organizador.html?id={organizador_id}"
    try:
        correio.enviar_email(
            para=email,
            assunto=f"{organizador} publicou um evento: {evento}",
            texto=(
                f"Olá, {nome}!\n\n{organizador}, que você segue, publicou um evento novo:\n\n"
                f"{evento}\n{quando} · {local}\n\nIngressos: {link}\n\n"
                f"Para não receber mais estes avisos, deixe de seguir em {pagina}"
            ),
            html=correio.html_simples(
                "Evento novo!",
                [f"Olá, {html.escape(nome)}! <b>{html.escape(organizador)}</b>, que você segue, publicou um evento novo:",
                 f"<b>{html.escape(evento)}</b><br>{html.escape(quando)} · {html.escape(local)}"],
                correio.bloco_botao(html.escape(link), "Ver ingressos"),
                [f'Para não receber mais estes avisos, <a href="{html.escape(pagina)}">deixe de seguir</a>.'],
            ),
        )
    except correio.FalhaEnvio:
        pass
