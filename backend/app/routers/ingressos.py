import html
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app import email as correio
from app.config import settings
from app.database import get_db
from app.deps import exigir_organizador, get_usuario_atual
from app.models import Ingresso, Pedido, TipoIngresso, Transferencia, Usuario
from app.routers.relatorios import calcular_placar
from app.schemas import IngressoDetalhe, IngressoTransferido, TransferirIngresso, ValidacaoResposta, ValidarIngresso
from app.utils import com_fuso, formatar_brl, formatar_data_br
from app.vendas import agendar_avisos_de_vaga, cancelar_e_devolver_vagas, quem_avisar_de_vaga

router = APIRouter(prefix="/ingressos", tags=["Ingressos"])

_CARREGAR_TUDO = (
    selectinload(Ingresso.tipo_ingresso).selectinload(TipoIngresso.evento),
    selectinload(Ingresso.pedido),
)


@router.get("/meus", response_model=list[IngressoDetalhe], summary="Listar meus ingressos")
def listar_meus_ingressos(
    usuario: Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """Ingressos que o usuário logado tem: comprados por ele ou recebidos por transferência."""
    return db.scalars(
        select(Ingresso)
        .join(Pedido, Ingresso.pedido_id == Pedido.id)
        .where(Ingresso.dono_id == usuario.id, Pedido.status == "pago")
        .options(*_CARREGAR_TUDO)
        .order_by(Ingresso.id.desc())
    ).all()


@router.get(
    "/transferidos",
    response_model=list[IngressoTransferido],
    summary="Listar ingressos que transferi",
)
def listar_transferidos(
    usuario: Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """Ingressos que o usuário passou para outra pessoa, do mais recente ao mais antigo.

    Cada ingresso aparece uma vez, com a última transferência feita pelo usuário.
    Se ele voltou para a conta, não aparece aqui (está em `/ingressos/meus`).
    """
    ultimas = (
        select(func.max(Transferencia.id)).where(Transferencia.de_usuario_id == usuario.id)
        .group_by(Transferencia.ingresso_id)
    )
    linhas = db.execute(
        select(Transferencia, Ingresso, Usuario)
        .join(Ingresso, Transferencia.ingresso_id == Ingresso.id)
        .join(Usuario, Transferencia.para_usuario_id == Usuario.id)
        .where(Transferencia.id.in_(ultimas), Ingresso.dono_id != usuario.id)
        .options(selectinload(Ingresso.tipo_ingresso).selectinload(TipoIngresso.evento))
        .order_by(Transferencia.id.desc())
    ).all()
    return [
        IngressoTransferido(
            ingresso_id=ingresso.id,
            tipo_ingresso=ingresso.tipo_ingresso,
            preco_pago=ingresso.preco_pago,
            para=None if destino.excluido_em else destino.email,
            transferido_em=transferencia.criado_em,
        )
        for transferencia, ingresso, destino in linhas
    ]


@router.post(
    "/validar",
    response_model=ValidacaoResposta,
    summary="Validar ingresso na entrada",
    responses={
        403: {"description": "Não é organizador, ou o evento é de outro organizador"},
        404: {"description": "QR Code inválido"},
        409: {"description": "Ingresso já usado ou cancelado, evento cancelado, ou ingresso de outro evento"},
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
            .options(*_CARREGAR_TUDO)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if ingresso is None:
            raise HTTPException(404, "Ingresso não encontrado (QR Code inválido)")

        evento = ingresso.tipo_ingresso.evento
        if evento.organizador_id != organizador.id:
            raise HTTPException(403, "Esse ingresso é de um evento de outro organizador")
        if dados.evento_id is not None and evento.id != dados.evento_id:
            raise HTTPException(409, f"Este ingresso é de outro evento: {evento.titulo}")
        if evento.status == "cancelado":
            raise HTTPException(409, "O evento foi cancelado")
        if ingresso.status == "cancelado":
            raise HTTPException(409, "Ingresso cancelado")
        if ingresso.status == "usado":
            quando = formatar_data_br(ingresso.usado_em) if ingresso.usado_em else ""
            dono = db.get(Usuario, ingresso.dono_id)
            quem = ingresso.nome_convidado or dono.nome
            raise HTTPException(409, f"Ingresso já utilizado em {quando} ({quem})".replace("em  (", "("))

        ingresso.status = "usado"
        ingresso.usado_em = datetime.now(timezone.utc)
        db.commit()
    except Exception:
        db.rollback()
        raise

    ingresso = db.scalar(
        select(Ingresso)
        .where(Ingresso.id == ingresso.id)
        .options(*_CARREGAR_TUDO)
        .execution_options(populate_existing=True)
    )
    dono = db.get(Usuario, ingresso.dono_id)
    return ValidacaoResposta(
        mensagem="Entrada liberada",
        dono=dono.nome,
        convidado=ingresso.nome_convidado,
        foto_url=None if ingresso.nome_convidado else dono.foto_url,
        ingresso=ingresso,
        placar=calcular_placar(db, ingresso.tipo_ingresso.evento),
    )


# ------------------------------------------------------------ transferência
def avisar_transferencia(email: str, nome: str, de: str, evento: str, quando: str, tipo: str) -> None:
    """Aviso para quem recebeu o ingresso. Roda depois da resposta."""
    link = settings.frontend_url.rstrip("/") + "/meus-ingressos.html"
    try:
        correio.enviar_email(
            para=email,
            assunto=f"{de} transferiu um ingresso para você",
            texto=(
                f"Olá, {nome}!\n\n{de} transferiu para você um ingresso ({tipo}) de \"{evento}\" ({quando}).\n\n"
                f"O QR Code já está na sua conta: {link}"
            ),
            html=correio.html_simples(
                "Você recebeu um ingresso!",
                [f"Olá, {html.escape(nome)}! <b>{html.escape(de)}</b> transferiu para você um ingresso "
                 f"({html.escape(tipo)}) de <b>{html.escape(evento)}</b> ({html.escape(quando)})."],
                correio.bloco_botao(html.escape(link), "Ver meus ingressos"),
                ["Apresente o QR Code na entrada do evento."],
            ),
        )
    except correio.FalhaEnvio:
        pass


@router.post(
    "/{ingresso_id}/transferir",
    response_model=IngressoDetalhe,
    summary="Transferir ingresso para outra pessoa",
    description=(
        "Passa um ingresso válido para a conta do e-mail informado. O ingresso ganha um "
        "código QR novo: o antigo deixa de valer. Quem recebe é avisado por e-mail. "
        "Quem recebe também precisa respeitar o limite de ingressos por pessoa do evento. "
        "O nome de convidado do ingresso é apagado: ele passa a ser de quem recebeu."
    ),
    responses={
        404: {"description": "Ingresso não encontrado, ou não existe conta com esse e-mail"},
        409: {"description": "Ingresso usado/cancelado, evento fora de venda, para si mesmo ou limite de quem recebe"},
    },
)
def transferir_ingresso(
    ingresso_id: int,
    dados: TransferirIngresso,
    background: BackgroundTasks,
    usuario: Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    try:
        # FOR UPDATE: o mesmo ingresso transferido duas vezes ao mesmo tempo, só uma passa
        ingresso = db.scalar(
            select(Ingresso)
            .join(Pedido, Ingresso.pedido_id == Pedido.id)
            .where(Ingresso.id == ingresso_id, Pedido.status == "pago")
            .options(*_CARREGAR_TUDO)
            .with_for_update(of=Ingresso)
            .execution_options(populate_existing=True)
        )
        if ingresso is None or ingresso.dono_id != usuario.id:
            raise HTTPException(404, "Ingresso não encontrado")
        if ingresso.status != "valido":
            raise HTTPException(409, "Só ingressos válidos (ainda não usados) podem ser transferidos")
        tipo, evento = ingresso.tipo_ingresso, ingresso.tipo_ingresso.evento
        if evento.status != "publicado" or com_fuso(evento.data_hora) <= datetime.now(timezone.utc):
            raise HTTPException(409, "Este evento não aceita mais transferências")

        email = dados.email.lower()
        if email == usuario.email:
            raise HTTPException(409, "Esse ingresso já é seu")
        # Trava a conta de quem recebe, para o limite por pessoa não ser driblado
        destino = db.scalar(select(Usuario).where(Usuario.email == email).with_for_update())
        if destino is None:
            raise HTTPException(
                404, "Não existe conta com esse e-mail. Peça para a pessoa se cadastrar primeiro."
            )
        ja_tem = db.scalar(
            select(func.count(Ingresso.id))
            .join(Pedido, Ingresso.pedido_id == Pedido.id)
            .join(TipoIngresso, Ingresso.tipo_ingresso_id == TipoIngresso.id)
            .where(
                Ingresso.dono_id == destino.id,
                Pedido.status == "pago",
                Ingresso.status != "cancelado",
                TipoIngresso.evento_id == evento.id,
            )
        )
        if ja_tem + 1 > evento.limite_por_pessoa:
            raise HTTPException(409, f"Essa pessoa já tem {ja_tem} ingresso(s) deste evento (limite de {evento.limite_por_pessoa}).")

        db.add(Transferencia(
            ingresso_id=ingresso.id,
            de_usuario_id=usuario.id,
            para_usuario_id=destino.id,
            criado_em=datetime.now(timezone.utc),
        ))
        ingresso.dono_id = destino.id
        ingresso.codigo_qr = uuid.uuid4()  # o QR antigo deixa de existir
        ingresso.nome_convidado = None  # agora o ingresso é de quem recebeu
        aviso = (destino.email, destino.nome, usuario.nome, evento.titulo, formatar_data_br(evento.data_hora), tipo.nome)
        db.commit()
    except Exception:
        db.rollback()
        raise

    background.add_task(avisar_transferencia, *aviso)
    return db.scalar(
        select(Ingresso)
        .where(Ingresso.id == ingresso_id)
        .options(*_CARREGAR_TUDO)
        .execution_options(populate_existing=True)
    )


# ------------------------------------------------------------- cancelamento
def avisar_cancelamento_ingresso(email: str, nome: str, evento: str, quando: str, tipo: str, valor: str) -> None:
    """Comprovante para quem cancelou o próprio ingresso. Roda depois da resposta."""
    observacao = "O pagamento neste projeto é simulado, então não há valor a devolver."
    try:
        correio.enviar_email(
            para=email,
            assunto=f"Ingresso cancelado: {evento}",
            texto=(
                f"Olá, {nome}!\n\nSeu ingresso ({tipo}, {valor}) de \"{evento}\" ({quando}) foi cancelado a seu "
                f"pedido e não vale mais na entrada.\n\n{observacao}"
            ),
            html=correio.html_simples(
                "Ingresso cancelado",
                [f"Olá, {html.escape(nome)}! Seu ingresso ({html.escape(tipo)}, {valor}) de <b>{html.escape(evento)}</b> "
                 f"({html.escape(quando)}) foi cancelado a seu pedido e não vale mais na entrada."],
                "",
                [observacao],
            ),
        )
    except correio.FalhaEnvio:
        pass


@router.post(
    "/{ingresso_id}/cancelar",
    response_model=IngressoDetalhe,
    summary="Cancelar um ingresso comprado",
    description=(
        "Cancela um ingresso que você comprou, até 24 horas antes do evento. É definitivo, e a vaga "
        "volta para a venda. Ingressos recebidos por transferência não podem ser cancelados por quem recebeu."
    ),
    responses={
        404: {"description": "Ingresso não encontrado"},
        409: {"description": "Ingresso usado/cancelado, recebido de outra pessoa ou fora do prazo"},
    },
)
def cancelar_ingresso(
    ingresso_id: int,
    background: BackgroundTasks,
    usuario: Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    try:
        # FOR UPDATE: não cancela enquanto o ingresso é validado ou transferido
        ingresso = db.scalar(
            select(Ingresso)
            .where(Ingresso.id == ingresso_id)
            .options(*_CARREGAR_TUDO)
            .with_for_update(of=Ingresso)
            .execution_options(populate_existing=True)
        )
        if ingresso is None or ingresso.dono_id != usuario.id or ingresso.pedido.status != "pago":
            raise HTTPException(404, "Ingresso não encontrado")
        if ingresso.status != "valido":
            raise HTTPException(409, "Só ingressos válidos (ainda não usados) podem ser cancelados")
        if ingresso.pedido.usuario_id != usuario.id:
            raise HTTPException(409, "Este ingresso foi transferido para você. Só quem comprou pode cancelar.")
        if ingresso.cancelavel_ate is None:
            raise HTTPException(409, "O prazo para cancelar terminou: é até 24 horas antes do evento")

        tipo, evento = ingresso.tipo_ingresso, ingresso.tipo_ingresso.evento
        aviso = (
            usuario.email, usuario.nome, evento.titulo, formatar_data_br(evento.data_hora),
            tipo.nome, formatar_brl(ingresso.preco_pago),
        )
        cancelar_e_devolver_vagas(db, [ingresso])
        avisos = quem_avisar_de_vaga(db, [evento.id])
        db.commit()
    except Exception:
        db.rollback()
        raise

    background.add_task(avisar_cancelamento_ingresso, *aviso)
    agendar_avisos_de_vaga(background, avisos)
    return db.scalar(
        select(Ingresso)
        .where(Ingresso.id == ingresso_id)
        .options(*_CARREGAR_TUDO)
        .execution_options(populate_existing=True)
    )
