import html
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session, selectinload

from app import email as correio
from app.categorias import CATEGORIAS, Categoria
from app.database import get_db
from app.deps import exigir_organizador, get_usuario_opcional
from app.models import CapaEvento, Evento, Ingresso, Pedido, TipoIngresso, Usuario
from app.utils import formatar_brl, formatar_data_br
from app.vendas import agendar_avisos_de_vaga, quem_avisar_de_vaga
from app.schemas import (
    CategoriaInfo,
    EventoAtualizar,
    EventoCriar,
    EventoResposta,
    TipoIngressoAtualizar,
    TipoIngressoCriar,
    TipoIngressoResposta,
)

router = APIRouter(prefix="/eventos", tags=["Eventos"])

FUSO_BR = timezone(timedelta(hours=-3))

# Um evento publicado vira "encerrado" este tempo depois do horário de início
# (não sabemos quanto cada evento dura; 12 horas cobre quase todos).
ENCERRA_APOS = timedelta(hours=12)

# Situações finais: daqui o evento não muda mais de status
STATUS_FINAIS = ("cancelado", "encerrado")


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
        .options(selectinload(Evento.tipos_ingresso), selectinload(Evento.organizador))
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


def _conferir_periodo(inicio: datetime | None, fim: datetime | None) -> None:
    if inicio and fim and _com_fuso(fim) <= _com_fuso(inicio):
        raise HTTPException(422, "O fim das vendas deve ser depois do início")


def _tem_ingressos(db: Session, *filtros) -> bool:
    """Já houve alguma venda? Conta também os cancelados, que continuam no histórico."""
    return db.scalar(
        select(Ingresso.id).join(TipoIngresso, Ingresso.tipo_ingresso_id == TipoIngresso.id).where(*filtros).limit(1)
    ) is not None


def _encerrar_passados(db: Session, organizador_id: int) -> None:
    """Marca como encerrados os eventos publicados que já aconteceram."""
    db.execute(
        update(Evento)
        .where(
            Evento.organizador_id == organizador_id,
            Evento.status == "publicado",
            Evento.data_hora < datetime.now(timezone.utc) - ENCERRA_APOS,
        )
        .values(status="encerrado")
    )
    db.commit()


def avisar_cancelamento(email: str, nome: str, evento: str, quando: str, quantidade: int, total: str) -> None:
    """E-mail para quem comprou ingresso de um evento cancelado. Roda depois da resposta."""
    plural = "ingresso" if quantidade == 1 else "ingressos"
    try:
        correio.enviar_email(
            para=email,
            assunto=f"Evento cancelado: {evento}",
            texto=(
                f"Olá, {nome}!\n\nO evento \"{evento}\" ({quando}) foi cancelado pelo organizador.\n\n"
                f"Seus {quantidade} {plural} (total de {total}) foram cancelados e não valem mais na entrada.\n\n"
                "Sentimos muito pelo transtorno."
            ),
            html=correio.html_simples(
                "Evento cancelado",
                [
                    f"Olá, {html.escape(nome)}! O evento <b>{html.escape(evento)}</b> ({html.escape(quando)}) "
                    "foi cancelado pelo organizador.",
                    f"Seus <b>{quantidade} {plural}</b> (total de {total}) foram cancelados e não valem mais na entrada.",
                ],
                "",
                ["Sentimos muito pelo transtorno."],
            ),
        )
    except correio.FalhaEnvio:
        pass  # o erro já foi registrado no log; o cancelamento continua valendo


def _cancelar_ingressos(db: Session, evento: Evento) -> list[tuple]:
    """Cancela os ingressos ainda válidos do evento.

    Devolve (email, nome, quantidade, total) de cada comprador, para o aviso. Contas
    desativadas ou excluídas têm o ingresso cancelado, mas não recebem e-mail.
    Ingressos já usados na entrada ficam como estão.
    """
    compradores = db.execute(
        select(Usuario.email, Usuario.nome, func.count(Ingresso.id), func.sum(Ingresso.preco_pago))
        .select_from(Ingresso)
        .join(Pedido, Ingresso.pedido_id == Pedido.id)
        .join(Usuario, Ingresso.dono_id == Usuario.id)  # avisa quem tem o ingresso agora
        .join(TipoIngresso, Ingresso.tipo_ingresso_id == TipoIngresso.id)
        .where(
            TipoIngresso.evento_id == evento.id,
            Ingresso.status == "valido",
            Pedido.status == "pago",
            Usuario.ativo,
        )
        .group_by(Usuario.id, Usuario.email, Usuario.nome)
    ).all()
    db.execute(
        update(Ingresso)
        .where(
            Ingresso.status == "valido",
            Ingresso.tipo_ingresso_id.in_(select(TipoIngresso.id).where(TipoIngresso.evento_id == evento.id)),
        )
        .values(status="cancelado")
    )
    return compradores


def _so_campos_enviados(dados) -> dict:
    """Pega só o que o cliente mandou. Campos obrigatórios não aceitam null."""
    campos = dados.model_dump(exclude_unset=True)
    # Campos opcionais podem ser apagados enviando null
    return {k: v for k, v in campos.items() if v is not None or k in ("descricao", "categoria", "vendas_inicio", "vendas_fim")}


# ------------------------------------------------------------ rotas públicas
@router.get(
    "/categorias",
    response_model=list[CategoriaInfo],
    summary="Listar categorias de evento",
)
def listar_categorias():
    return [CategoriaInfo(valor=v, nome=n) for v, n in CATEGORIAS.items()]


@router.get("", response_model=list[EventoResposta], summary="Listar eventos publicados")
def listar_eventos(
    busca: str | None = Query(None, max_length=100, description="Busca no nome ou no local (ex.: cidade)"),
    categoria: Categoria | None = Query(None, description="Veja GET /eventos/categorias"),
    de: date | None = Query(None, description="A partir deste dia (horário de Brasília)"),
    ate: date | None = Query(None, description="Até este dia, inclusive (horário de Brasília)"),
    limite: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """Eventos publicados que ainda não aconteceram, do mais próximo ao mais distante."""
    consulta = (
        select(Evento)
        .options(selectinload(Evento.tipos_ingresso), selectinload(Evento.organizador))
        .where(
            Evento.status == "publicado",
            Evento.data_hora >= datetime.now(timezone.utc),
        )
    )
    if busca:
        termo = f"%{busca}%"
        consulta = consulta.where(or_(Evento.titulo.ilike(termo), Evento.local.ilike(termo)))
    if categoria:
        consulta = consulta.where(Evento.categoria == categoria)
    if de:
        consulta = consulta.where(Evento.data_hora >= datetime.combine(de, time.min, FUSO_BR))
    if ate:
        consulta = consulta.where(Evento.data_hora < datetime.combine(ate + timedelta(days=1), time.min, FUSO_BR))
    consulta = consulta.order_by(Evento.data_hora).limit(limite).offset(offset)
    return db.scalars(consulta).all()


# "/meus" precisa vir ANTES de "/{evento_id}", senão o FastAPI tenta ler "meus" como número
@router.get("/meus", response_model=list[EventoResposta], summary="Listar meus eventos")
def listar_meus_eventos(
    usuario: Usuario = Depends(exigir_organizador),
    db: Session = Depends(get_db),
):
    """Todos os eventos do organizador logado, inclusive rascunhos.

    Eventos publicados que já aconteceram são marcados como `encerrado` aqui.
    """
    _encerrar_passados(db, usuario.id)
    consulta = (
        select(Evento)
        .options(selectinload(Evento.tipos_ingresso), selectinload(Evento.organizador))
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
        categoria=dados.categoria,
        limite_por_pessoa=dados.limite_por_pessoa,
        status="rascunho",
    )
    db.add(evento)
    db.commit()
    return _carregar_evento(db, evento.id)


@router.patch(
    "/{evento_id}",
    response_model=EventoResposta,
    summary="Atualizar ou publicar evento",
    responses={**{403: {"description": "Evento de outro organizador ou usuário não é organizador"}, 404: {"description": "Evento não encontrado"}}, 409: {"description": "Publicar exige ao menos um tipo de ingresso, ou evento cancelado/encerrado não muda de situação"}, 422: {"description": "Data no passado"}},
)
def atualizar_evento(
    evento_id: int,
    dados: EventoAtualizar,
    background: BackgroundTasks,
    usuario: Usuario = Depends(exigir_organizador),
    db: Session = Depends(get_db),
):
    """Atualiza só os campos enviados. Para publicar: {"status": "publicado"}.

    Cancelar (`{"status": "cancelado"}`) é definitivo: os ingressos ainda válidos são
    cancelados e cada comprador recebe um e-mail avisando.
    """
    evento = _carregar_evento(db, evento_id)
    _exigir_dono(evento, usuario)
    campos = _so_campos_enviados(dados)

    novo_status = campos.get("status")
    if novo_status and novo_status != evento.status and evento.status in STATUS_FINAIS:
        raise HTTPException(409, f"Evento {evento.status} não pode mudar de situação")

    if "data_hora" in campos:
        campos["data_hora"] = _exigir_data_futura(campos["data_hora"])

    if campos.get("status") == "publicado" and not evento.tipos_ingresso:
        raise HTTPException(
            409, "Crie pelo menos um tipo de ingresso antes de publicar o evento"
        )

    cancelando = novo_status == "cancelado" and evento.status != "cancelado"
    for campo, valor in campos.items():
        setattr(evento, campo, valor)
    compradores = _cancelar_ingressos(db, evento) if cancelando else []
    db.commit()

    # Avisos por e-mail depois de responder (não atrasa o organizador)
    quando = formatar_data_br(evento.data_hora)
    for email, nome, quantidade, total in compradores:
        background.add_task(avisar_cancelamento, email, nome, evento.titulo, quando, quantidade, formatar_brl(total))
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
    if _tem_ingressos(db, TipoIngresso.evento_id == evento.id):
        raise HTTPException(
            409,
            "Evento com ingressos vendidos (mesmo que cancelados) não pode ser apagado. "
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
    background: BackgroundTasks,
    usuario: Usuario = Depends(exigir_organizador),
    db: Session = Depends(get_db),
):
    evento = _carregar_evento(db, evento_id)
    _exigir_dono(evento, usuario)
    if evento.status in ("cancelado", "encerrado"):
        raise HTTPException(409, f"Evento {evento.status} não aceita novos ingressos")

    _conferir_periodo(dados.vendas_inicio, dados.vendas_fim)
    tipo = TipoIngresso(
        evento_id=evento.id,
        nome=dados.nome,
        preco=dados.preco,
        quantidade_total=dados.quantidade_total,
        vendas_inicio=dados.vendas_inicio and _com_fuso(dados.vendas_inicio),
        vendas_fim=dados.vendas_fim and _com_fuso(dados.vendas_fim),
    )
    db.add(tipo)
    db.flush()
    avisos = quem_avisar_de_vaga(db, [evento.id])  # um tipo novo pode abrir vaga
    db.commit()
    agendar_avisos_de_vaga(background, avisos)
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
    background: BackgroundTasks,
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

    for campo in ("vendas_inicio", "vendas_fim"):
        if campos.get(campo):
            campos[campo] = _com_fuso(campos[campo])
    _conferir_periodo(campos.get("vendas_inicio", tipo.vendas_inicio), campos.get("vendas_fim", tipo.vendas_fim))

    for campo, valor in campos.items():
        setattr(tipo, campo, valor)
    db.flush()
    avisos = quem_avisar_de_vaga(db, [evento.id])  # mais ingressos ou período reaberto
    db.commit()
    agendar_avisos_de_vaga(background, avisos)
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

    if _tem_ingressos(db, TipoIngresso.id == tipo.id):
        raise HTTPException(409, "Esse tipo já tem ingressos vendidos (mesmo que cancelados) e não pode ser apagado")
    if evento.status == "publicado" and len(evento.tipos_ingresso) == 1:
        raise HTTPException(
            409, "Evento publicado precisa de pelo menos um tipo de ingresso"
        )
    db.delete(tipo)
    db.commit()


# -------------------------------------------------------------------- capa
TAMANHO_MAX_CAPA = 2 * 1024 * 1024  # 2 MB (o site já reduz a imagem antes de enviar)
_FORMATOS = ("image/jpeg", "image/png", "image/webp")


def _tipo_da_imagem(dados: bytes) -> str | None:
    """Descobre o formato pelos primeiros bytes do arquivo (não confia no nome nem no cabeçalho)."""
    if dados.startswith(bytes.fromhex("ffd8ff")):
        return "image/jpeg"
    if dados.startswith(bytes.fromhex("89504e470d0a1a0a")):
        return "image/png"
    if dados[:4] == b"RIFF" and dados[8:12] == b"WEBP":
        return "image/webp"
    return None


async def _ler_imagem(request: Request) -> bytes:
    """Lê o corpo da requisição (a imagem), parando se passar do tamanho máximo."""
    mensagem = f"A imagem pode ter no máximo {TAMANHO_MAX_CAPA // (1024 * 1024)} MB"
    tamanho = request.headers.get("content-length", "")
    if tamanho.isdigit() and int(tamanho) > TAMANHO_MAX_CAPA:
        raise HTTPException(413, mensagem)
    dados = bytearray()
    async for parte in request.stream():
        dados.extend(parte)
        if len(dados) > TAMANHO_MAX_CAPA:
            raise HTTPException(413, mensagem)
    return bytes(dados)


def _evento_editavel(db: Session, evento_id: int, usuario: Usuario) -> Evento:
    evento = _carregar_evento(db, evento_id)
    _exigir_dono(evento, usuario)
    if evento.status in STATUS_FINAIS:
        raise HTTPException(409, f"Evento {evento.status} não pode ter a capa alterada")
    return evento


@router.put(
    "/{evento_id}/capa",
    response_model=EventoResposta,
    summary="Enviar ou trocar a capa do evento",
    description=(
        "Envie a imagem direto no corpo da requisição, com `Content-Type` image/jpeg, "
        f"image/png ou image/webp (até {TAMANHO_MAX_CAPA // (1024 * 1024)} MB). Funciona em "
        "rascunhos e eventos publicados."
    ),
    openapi_extra={"requestBody": {"required": True, "content": {
        t: {"schema": {"type": "string", "format": "binary"}} for t in _FORMATOS
    }}},
    responses={
        403: {"description": "Evento de outro organizador"},
        409: {"description": "Evento cancelado ou encerrado"},
        413: {"description": "Imagem grande demais"},
        415: {"description": "Formato não aceito"},
    },
)
def enviar_capa(
    evento_id: int,
    dados: bytes = Depends(_ler_imagem),
    usuario: Usuario = Depends(exigir_organizador),
    db: Session = Depends(get_db),
):
    evento = _evento_editavel(db, evento_id, usuario)
    if not dados:
        raise HTTPException(422, "Envie a imagem no corpo da requisição")
    tipo = _tipo_da_imagem(dados)
    if tipo is None:
        raise HTTPException(415, "Formato não aceito. Use uma imagem JPEG, PNG ou WebP.")

    capa = db.get(CapaEvento, evento.id)
    if capa is None:
        db.add(CapaEvento(evento_id=evento.id, tipo=tipo, conteudo=dados))
    else:
        capa.tipo, capa.conteudo = tipo, dados
    evento.capa_atualizada_em = datetime.now(timezone.utc)
    db.commit()
    return _carregar_evento(db, evento_id)


@router.delete(
    "/{evento_id}/capa",
    response_model=EventoResposta,
    summary="Remover a capa do evento",
    responses={403: {"description": "Evento de outro organizador"}, 409: {"description": "Evento cancelado ou encerrado"}},
)
def remover_capa(
    evento_id: int,
    usuario: Usuario = Depends(exigir_organizador),
    db: Session = Depends(get_db),
):
    evento = _evento_editavel(db, evento_id, usuario)
    capa = db.get(CapaEvento, evento.id)
    if capa is not None:
        db.delete(capa)
    evento.capa_atualizada_em = None
    db.commit()
    return _carregar_evento(db, evento_id)


@router.get(
    "/{evento_id}/capa",
    summary="Ver a capa do evento",
    description="Devolve a imagem. Pública, para poder ser usada direto numa tag <img>.",
    response_class=Response,
    responses={200: {"content": {t: {} for t in _FORMATOS}}, 404: {"description": "Evento sem capa"}},
)
def ver_capa(evento_id: int, v: int | None = None, db: Session = Depends(get_db)):
    capa = db.get(CapaEvento, evento_id)
    if capa is None:
        raise HTTPException(404, "Este evento não tem capa")
    # Com ?v= (que muda a cada troca), o navegador pode guardar a imagem para sempre
    cache = "public, max-age=31536000, immutable" if v is not None else "public, max-age=300"
    return Response(content=capa.conteudo, media_type=capa.tipo, headers={"Cache-Control": cache})
