import html
import math
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import email as correio
from app.config import settings
from app.database import get_db
from app.deps import get_usuario_atual
from app.imagens import FORMATOS, exigir_imagem, ler_imagem
from app.models import Avaliacao, Evento, FalhaLogin, Seguidor, FotoUsuario, Ingresso, ListaEspera, RedefinicaoSenha, TipoIngresso, Usuario, VerificacaoEmail
from app.schemas import (
    AtualizarConta,
    CodigoEnviado,
    EsqueciSenha,
    ExcluirConta,
    Mensagem,
    PedirCodigo,
    RedefinirSenha,
    Token,
    TrocarSenha,
    UsuarioCadastro,
    UsuarioLogin,
    UsuarioResposta,
)
from app.security import (
    codigos_iguais,
    criar_token,
    gerar_codigo_verificacao,
    gerar_hash,
    gerar_token_redefinicao,
    hash_codigo,
    hash_token,
    verificar_senha,
)
from app.utils import com_fuso
from app.vendas import agendar_avisos_de_vaga, cancelar_e_devolver_vagas, quem_avisar_de_vaga

router = APIRouter(prefix="/auth", tags=["Autenticação"])

# Limite de tentativas de login erradas (contra ataques de força bruta)
JANELA_LOGIN = timedelta(minutes=15)
MAX_FALHAS_POR_EMAIL = 5
MAX_FALHAS_POR_IP = 20

# "Esqueci minha senha"
VALIDADE_LINK = timedelta(minutes=30)
MAX_LINKS_POR_HORA = 3

# Código de verificação do e-mail no cadastro
VALIDADE_CODIGO = timedelta(minutes=10)
INTERVALO_REENVIO = timedelta(seconds=60)
MAX_CODIGOS_POR_HORA = 5
MAX_TENTATIVAS_CODIGO = 5

MSG_ESQUECI = "Se esse e-mail estiver cadastrado, enviamos um link para criar uma nova senha."


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


# ------------------------------------------------- código de verificação
def enviar_codigo_verificacao(email: str, codigo: str) -> None:
    minutos = int(VALIDADE_CODIGO.total_seconds() // 60)
    correio.enviar_email(
        para=email,
        assunto=f"Seu código de verificação: {codigo}",
        texto=(
            "Olá!\n\nUse este código para confirmar seu e-mail e criar sua conta no TicketDrop:\n\n"
            f"    {codigo}\n\nEle vale por {minutos} minutos. "
            "Se não foi você que pediu, é só ignorar este e-mail."
        ),
        html=correio.html_simples(
            "Confirme seu e-mail",
            ["Use este código para criar sua conta no TicketDrop:"],
            correio.bloco_codigo(codigo),
            [f"Ele vale por {minutos} minutos. Se não foi você que pediu, é só ignorar este e-mail."],
        ),
    )


@router.post(
    "/cadastro/codigo",
    response_model=CodigoEnviado,
    status_code=202,
    summary="Enviar código de verificação do e-mail",
    description=(
        "Primeiro passo do cadastro: envia um código de 6 dígitos para o e-mail. "
        f"Ele vale {int(VALIDADE_CODIGO.total_seconds() // 60)} minutos; pedir outro invalida o anterior. "
        f"É preciso esperar {int(INTERVALO_REENVIO.total_seconds())} segundos entre um pedido e outro "
        f"(no máximo {MAX_CODIGOS_POR_HORA} por hora)."
    ),
    responses={
        409: {"description": "E-mail já cadastrado"},
        429: {"description": "Pediu códigos demais: aguarde"},
        502: {"description": "Não foi possível enviar o e-mail"},
    },
)
def pedir_codigo(dados: PedirCodigo, db: Session = Depends(get_db)):
    email = dados.email.lower()
    if db.scalar(select(Usuario.id).where(Usuario.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "E-mail já cadastrado. Entre ou use \"Esqueci minha senha\".")

    agora = _agora()
    ultimo = db.scalar(
        select(func.max(VerificacaoEmail.criado_em)).where(VerificacaoEmail.email == email)
    )
    if ultimo is not None:
        espera = (com_fuso(ultimo) + INTERVALO_REENVIO - agora).total_seconds()
        if espera > 0:
            segundos = math.ceil(espera)
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                f"Aguarde {segundos} segundo(s) para pedir outro código.",
                headers={"Retry-After": str(segundos)},
            )
    na_ultima_hora = db.scalar(
        select(func.count()).where(
            VerificacaoEmail.email == email, VerificacaoEmail.criado_em > agora - timedelta(hours=1)
        )
    )
    if na_ultima_hora >= MAX_CODIGOS_POR_HORA:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Muitos códigos pedidos para este e-mail. Tente de novo mais tarde.",
            headers={"Retry-After": "3600"},
        )

    codigo = gerar_codigo_verificacao()
    try:
        enviar_codigo_verificacao(email, codigo)
    except correio.FalhaEnvio:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            "Não conseguimos enviar o e-mail agora. Confira o endereço ou tente de novo em instantes.",
        )

    # Só o código mais novo vale: invalida os anteriores ainda não usados
    db.execute(
        update(VerificacaoEmail)
        .where(VerificacaoEmail.email == email, VerificacaoEmail.usado_em.is_(None))
        .values(usado_em=agora)
    )
    db.add(
        VerificacaoEmail(
            email=email,
            codigo_hash=hash_codigo(email, codigo),
            expira_em=agora + VALIDADE_CODIGO,
            criado_em=agora,
        )
    )
    db.execute(delete(VerificacaoEmail).where(VerificacaoEmail.criado_em < agora - timedelta(days=1)))
    db.commit()
    return CodigoEnviado(
        mensagem=f"Enviamos um código de 6 dígitos para {email}.",
        expira_em_minutos=int(VALIDADE_CODIGO.total_seconds() // 60),
        reenviar_em_segundos=int(INTERVALO_REENVIO.total_seconds()),
        enviado_por="email" if correio.envio_configurado() else "terminal",
    )


def _conferir_codigo(db: Session, email: str, codigo: str) -> VerificacaoEmail:
    """Confere o código do e-mail. Errou? Conta a tentativa e responde 400."""
    verificacao = db.scalar(
        select(VerificacaoEmail)
        .where(VerificacaoEmail.email == email, VerificacaoEmail.usado_em.is_(None))
        .order_by(VerificacaoEmail.criado_em.desc())
        .limit(1)
        .with_for_update()  # o mesmo código enviado duas vezes ao mesmo tempo: só um passa
    )
    if verificacao is None or com_fuso(verificacao.expira_em) <= _agora():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Código expirado ou não solicitado. Peça um novo código.")
    if verificacao.tentativas >= MAX_TENTATIVAS_CODIGO:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Muitas tentativas erradas. Peça um novo código.")
    if not codigos_iguais(verificacao.codigo_hash, hash_codigo(email, codigo)):
        verificacao.tentativas += 1
        db.commit()
        restam = MAX_TENTATIVAS_CODIGO - verificacao.tentativas
        if restam <= 0:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Código incorreto. Peça um novo código.")
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Código incorreto. Você ainda tem {restam} tentativa(s)."
        )
    return verificacao


# ----------------------------------------------------------------- cadastro
@router.post(
    "/cadastro",
    response_model=UsuarioResposta,
    status_code=201,
    summary="Cadastrar usuário",
    description=(
        "Segundo passo do cadastro: cria a conta se o `codigo` enviado para o e-mail "
        "(veja `POST /auth/cadastro/codigo`) estiver certo. "
        "O `tipo` pode ser `cliente` (padrão) ou `organizador`. "
        "Quem escolhe `organizador` já pode criar eventos, sem aprovação. "
        "A senha é guardada com hash e nunca é devolvida."
    ),
    responses={
        400: {"description": "Código incorreto, expirado ou não solicitado"},
        409: {"description": "E-mail já cadastrado"},
    },
)
def cadastrar(dados: UsuarioCadastro, db: Session = Depends(get_db)):
    email = dados.email.lower()

    if db.scalar(select(Usuario).where(Usuario.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "E-mail já cadastrado")

    verificacao = _conferir_codigo(db, email, dados.codigo)
    verificacao.usado_em = _agora()  # gravado junto com a conta, na mesma transação

    quer_organizar = dados.tipo == "organizador"
    usuario = Usuario(
        nome=dados.nome.strip(),
        email=email,
        senha_hash=gerar_hash(dados.senha),
        tipo="organizador" if quer_organizar else "cliente",
        organizador_status="aprovado" if quer_organizar else None,
        termos_aceitos_em=_agora(),
    )
    db.add(usuario)
    try:
        db.commit()
    except IntegrityError:  # dois cadastros iguais ao mesmo tempo
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "E-mail já cadastrado")

    db.refresh(usuario)
    return usuario


# -------------------------------------------------------------------- login
def _checar_bloqueio(db: Session, email: str, ip: str | None) -> None:
    """Muitas tentativas erradas recentes (pelo e-mail ou pelo IP)? Responde 429."""
    agora = _agora()
    desde = agora - JANELA_LOGIN
    limites = [(FalhaLogin.email, email, MAX_FALHAS_POR_EMAIL)]
    if ip:
        limites.append((FalhaLogin.ip, ip, MAX_FALHAS_POR_IP))

    for coluna, valor, maximo in limites:
        qtd, primeira = db.execute(
            select(func.count(), func.min(FalhaLogin.criado_em)).where(
                coluna == valor, FalhaLogin.criado_em > desde
            )
        ).one()
        if qtd >= maximo:
            espera = (com_fuso(primeira) + JANELA_LOGIN - agora).total_seconds()
            minutos = max(1, math.ceil(espera / 60))
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                f"Muitas tentativas de login. Tente de novo em {minutos} minuto(s).",
                headers={"Retry-After": str(max(1, math.ceil(espera)))},
            )


@router.post(
    "/login",
    response_model=Token,
    summary="Fazer login",
    description=(
        "Devolve o `access_token` (JWT). Use-o no botão **Authorize** ou no cabeçalho "
        "`Authorization: Bearer <token>`. Depois de "
        f"{MAX_FALHAS_POR_EMAIL} senhas erradas para o mesmo e-mail (ou {MAX_FALHAS_POR_IP} "
        f"vindas do mesmo IP) em {int(JANELA_LOGIN.total_seconds() // 60)} minutos, "
        "o login fica bloqueado por um tempo."
    ),
    responses={
        401: {"description": "E-mail ou senha incorretos"},
        429: {"description": "Muitas tentativas erradas: aguarde e tente de novo"},
    },
)
def login(dados: UsuarioLogin, request: Request, db: Session = Depends(get_db)):
    email = dados.email.lower()
    ip = _ip(request)
    _checar_bloqueio(db, email, ip)

    usuario = db.scalar(select(Usuario).where(Usuario.email == email))
    # verificar_senha roda o bcrypt mesmo sem usuário, para o tempo de resposta ser igual
    if not verificar_senha(dados.senha, usuario.senha_hash if usuario else None):
        db.add(FalhaLogin(email=email, ip=ip, criado_em=_agora()))
        db.commit()
        # Mesma mensagem nos dois casos, para não revelar quais e-mails existem
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "E-mail ou senha incorretos")

    if not usuario.ativo:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Esta conta foi desativada pelo administrador. Se acha que foi um engano, use o contato da página de privacidade.",
        )

    # Acertou: zera as falhas desse e-mail e limpa registros com mais de um dia
    db.execute(delete(FalhaLogin).where(FalhaLogin.email == email))
    db.execute(delete(FalhaLogin).where(FalhaLogin.criado_em < _agora() - timedelta(days=1)))
    db.commit()
    return Token(access_token=criar_token(usuario.id))


@router.get(
    "/eu",
    response_model=UsuarioResposta,
    summary="Ver meus dados",
    description="Dados do usuário dono do token.",
    responses={401: {"description": "Token inválido ou expirado"}},
)
def meus_dados(usuario: Usuario = Depends(get_usuario_atual)):
    return usuario


# --------------------------------------------------------------- minha conta
@router.patch(
    "/eu",
    response_model=UsuarioResposta,
    summary="Alterar meu nome",
    description="Por enquanto só o nome pode ser alterado (o e-mail é confirmado no cadastro).",
    responses={401: {"description": "Token inválido ou expirado"}},
)
def atualizar_meus_dados(
    dados: AtualizarConta,
    usuario: Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    usuario.nome = dados.nome
    db.commit()
    db.refresh(usuario)
    return usuario


# ----------------------------------------------------------- foto de perfil
TAMANHO_MAX_FOTO = 1024 * 1024  # 1 MB (o site já recorta e reduz a foto antes de enviar)


async def _ler_foto(request: Request, usuario: Usuario = Depends(get_usuario_atual)) -> bytes:
    # Depende do usuário para só ler o arquivo de quem está logado
    return await ler_imagem(request, TAMANHO_MAX_FOTO)


@router.put(
    "/eu/foto",
    response_model=UsuarioResposta,
    summary="Enviar ou trocar minha foto de perfil",
    description=(
        "Envie a imagem direto no corpo da requisição, com `Content-Type` image/jpeg, "
        f"image/png ou image/webp (até {TAMANHO_MAX_FOTO // (1024 * 1024)} MB)."
    ),
    openapi_extra={"requestBody": {"required": True, "content": {
        t: {"schema": {"type": "string", "format": "binary"}} for t in FORMATOS
    }}},
    responses={
        401: {"description": "Token inválido ou expirado"},
        413: {"description": "Imagem grande demais"},
        415: {"description": "Formato não aceito"},
    },
)
def enviar_foto(
    dados: bytes = Depends(_ler_foto),
    usuario: Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    tipo = exigir_imagem(dados)
    # Trava a conta: dois envios ao mesmo tempo são gravados um de cada vez
    db.execute(select(Usuario.id).where(Usuario.id == usuario.id).with_for_update())
    foto = db.get(FotoUsuario, usuario.id)
    if foto is None:
        db.add(FotoUsuario(usuario_id=usuario.id, tipo=tipo, conteudo=dados))
    else:
        foto.tipo, foto.conteudo = tipo, dados
    usuario.foto_chave = uuid.uuid4()
    db.commit()
    db.refresh(usuario)
    return usuario


@router.delete(
    "/eu/foto",
    response_model=UsuarioResposta,
    summary="Remover minha foto de perfil",
    responses={401: {"description": "Token inválido ou expirado"}},
)
def remover_foto(usuario: Usuario = Depends(get_usuario_atual), db: Session = Depends(get_db)):
    db.execute(delete(FotoUsuario).where(FotoUsuario.usuario_id == usuario.id))
    usuario.foto_chave = None
    db.commit()
    db.refresh(usuario)
    return usuario


@router.get(
    "/fotos/{chave}",
    summary="Ver uma foto de perfil",
    description=(
        "Devolve a imagem. Não exige login, para poder ser usada numa tag <img>. A `chave` é aleatória "
        "(vem em `foto_url`) e muda quando a foto é trocada. Contas desativadas não mostram a foto."
    ),
    response_class=Response,
    responses={200: {"content": {t: {} for t in FORMATOS}}, 404: {"description": "Foto não encontrada"}},
)
def ver_foto(chave: uuid.UUID, db: Session = Depends(get_db)):
    foto = db.scalar(
        select(FotoUsuario).join(Usuario, Usuario.id == FotoUsuario.usuario_id).where(
            Usuario.foto_chave == chave, Usuario.ativo
        )
    )
    if foto is None:
        raise HTTPException(404, "Foto não encontrada")
    # O endereço muda a cada troca, então o navegador da pessoa pode guardar a imagem
    return Response(
        content=foto.conteudo,
        media_type=foto.tipo,
        headers={"Cache-Control": "private, max-age=31536000, immutable"},
    )


def avisar_troca_senha(email: str, nome: str) -> None:
    """Aviso de segurança: se não foi a pessoa, ela sabe que precisa agir."""
    try:
        correio.enviar_email(
            para=email,
            assunto="Sua senha foi alterada",
            texto=(
                f"Olá, {nome}!\n\nA senha da sua conta no TicketDrop acabou de ser alterada.\n\n"
                "Se foi você, está tudo certo. Se não foi, use \"Esqueci minha senha\" na tela de "
                "login para criar uma nova agora mesmo."
            ),
            html=correio.html_simples(
                "Sua senha foi alterada",
                [f"Olá, {html.escape(nome)}! A senha da sua conta no TicketDrop acabou de ser alterada."],
                "",
                ["Se foi você, está tudo certo. Se não foi, use <b>Esqueci minha senha</b> na tela de "
                 "login para criar uma nova agora mesmo."],
            ),
        )
    except correio.FalhaEnvio:
        pass


@router.post(
    "/trocar-senha",
    response_model=Token,
    summary="Trocar minha senha",
    description=(
        "Exige a senha atual. Todos os logins abertos com a senha antiga são encerrados, "
        "e a resposta traz um token novo para continuar logado. Um e-mail avisa a troca. "
        "Senhas atuais erradas contam no mesmo bloqueio do login."
    ),
    responses={
        400: {"description": "Senha atual incorreta, ou nova senha igual à atual"},
        429: {"description": "Muitas tentativas erradas"},
    },
)
def trocar_senha(
    dados: TrocarSenha,
    request: Request,
    background: BackgroundTasks,
    usuario: Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    ip = _ip(request)
    _checar_bloqueio(db, usuario.email, ip)
    if not verificar_senha(dados.senha_atual, usuario.senha_hash):
        db.add(FalhaLogin(email=usuario.email, ip=ip, criado_em=_agora()))
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Senha atual incorreta")
    if verificar_senha(dados.nova_senha, usuario.senha_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A nova senha precisa ser diferente da atual")

    usuario.senha_hash = gerar_hash(dados.nova_senha)
    usuario.senha_alterada_em = _agora()  # encerra os logins com a senha antiga
    db.execute(delete(FalhaLogin).where(FalhaLogin.email == usuario.email))
    db.commit()
    background.add_task(avisar_troca_senha, usuario.email, usuario.nome)
    return Token(access_token=criar_token(usuario.id))


def avisar_exclusao(email: str, nome: str) -> None:
    """Confirmação enviada para o e-mail antigo, antes de ele ser apagado."""
    try:
        correio.enviar_email(
            para=email,
            assunto="Sua conta foi excluída",
            texto=(
                f"Olá, {nome}!\n\nSua conta no TicketDrop foi excluída e seus dados pessoais foram apagados. "
                "Ingressos de eventos que ainda não aconteceram foram cancelados.\n\n"
                "Se não foi você, responda este e-mail ou use o contato da página de privacidade."
            ),
            html=correio.html_simples(
                "Sua conta foi excluída",
                [f"Olá, {html.escape(nome)}! Sua conta no TicketDrop foi excluída e seus dados pessoais foram apagados.",
                 "Ingressos de eventos que ainda não aconteceram foram cancelados."],
                "",
                ["Se não foi você, use o contato da página de privacidade."],
            ),
        )
    except correio.FalhaEnvio:
        pass


@router.delete(
    "/eu",
    status_code=204,
    summary="Excluir minha conta",
    description=(
        "Exige a senha. Os dados pessoais (nome, e-mail e foto) são apagados e a conta deixa de "
        "funcionar. Ingressos válidos de eventos futuros são cancelados. Os registros de venda "
        "continuam (sem os dados pessoais) para os relatórios dos organizadores. Organizadores "
        "com eventos publicados precisam cancelá-los antes; administradores não podem se excluir por aqui."
    ),
    responses={
        400: {"description": "Senha incorreta"},
        409: {"description": "Organizador com eventos publicados, ou administrador"},
        429: {"description": "Muitas tentativas erradas"},
    },
)
def excluir_minha_conta(
    dados: ExcluirConta,
    request: Request,
    background: BackgroundTasks,
    usuario: Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    ip = _ip(request)
    _checar_bloqueio(db, usuario.email, ip)
    if not verificar_senha(dados.senha, usuario.senha_hash):
        db.add(FalhaLogin(email=usuario.email, ip=ip, criado_em=_agora()))
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Senha incorreta")
    if usuario.tipo == "admin":
        raise HTTPException(status.HTTP_409_CONFLICT, "Contas de administrador não podem ser excluídas por aqui")
    publicados = db.scalar(
        select(func.count(Evento.id)).where(Evento.organizador_id == usuario.id, Evento.status == "publicado")
    )
    if publicados:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Você tem {publicados} evento(s) publicado(s). Cancele-os em Meus eventos (os compradores são avisados) antes de excluir a conta.",
        )

    agora = _agora()
    email_antigo, nome_antigo = usuario.email, usuario.nome
    # Ingressos válidos de eventos que ainda não aconteceram: cancelados, e as vagas voltam
    # para a venda. Trava a conta antes, na mesma ordem da compra.
    db.execute(select(Usuario.id).where(Usuario.id == usuario.id).with_for_update())
    futuros = select(Ingresso).join(TipoIngresso, Ingresso.tipo_ingresso_id == TipoIngresso.id).join(
        Evento, TipoIngresso.evento_id == Evento.id
    ).where(Ingresso.dono_id == usuario.id, Ingresso.status == "valido", Evento.data_hora > agora).order_by(Ingresso.id).with_for_update(of=Ingresso)
    cancelados = list(db.scalars(futuros))
    cancelar_e_devolver_vagas(db, cancelados)
    avisos = quem_avisar_de_vaga(db, [i.tipo_ingresso.evento_id for i in cancelados])
    db.execute(delete(ListaEspera).where(ListaEspera.usuario_id == usuario.id))
    db.execute(delete(Avaliacao).where(Avaliacao.usuario_id == usuario.id))  # comentários também são dados pessoais
    db.execute(delete(Seguidor).where((Seguidor.usuario_id == usuario.id) | (Seguidor.organizador_id == usuario.id)))

    # Apaga os dados pessoais e trava a conta
    db.execute(delete(FotoUsuario).where(FotoUsuario.usuario_id == usuario.id))
    usuario.foto_chave = None
    usuario.nome = "Conta excluída"
    usuario.email = f"excluido-{usuario.id}@contas.invalid"
    usuario.senha_hash = gerar_hash(gerar_token_redefinicao()[0])  # senha que ninguém conhece
    usuario.ativo = False
    usuario.excluido_em = agora
    usuario.senha_alterada_em = agora
    db.execute(delete(RedefinicaoSenha).where(RedefinicaoSenha.usuario_id == usuario.id))
    db.execute(delete(FalhaLogin).where(FalhaLogin.email == email_antigo))
    db.execute(delete(VerificacaoEmail).where(VerificacaoEmail.email == email_antigo))
    db.commit()
    background.add_task(avisar_exclusao, email_antigo, nome_antigo)
    agendar_avisos_de_vaga(background, avisos)


# ---------------------------------------------------- esqueci minha senha
def enviar_link_redefinicao(email: str, nome: str, token: str) -> None:
    """Manda o link por e-mail (ou mostra no terminal, se não houver SMTP).

    Recebe valores simples (e não o objeto do banco) porque roda depois da
    resposta, quando a sessão com o banco já foi fechada.
    """
    link = f"{settings.frontend_url.rstrip('/')}/redefinir-senha.html?token={token}"
    minutos = int(VALIDADE_LINK.total_seconds() // 60)
    try:
        correio.enviar_email(
            para=email,
            assunto="Redefinição de senha",
            texto=(
                f"Olá, {nome}!\n\nPara criar uma nova senha, abra o link abaixo "
                f"(vale {minutos} minutos e funciona uma vez):\n\n{link}\n\n"
                "Se não foi você que pediu, ignore este e-mail: sua senha continua a mesma."
            ),
            html=correio.html_simples(
                "Redefinição de senha",
                [f"Olá, {html.escape(nome)}! Clique no botão para criar uma nova senha."],
                correio.bloco_botao(html.escape(link), "Criar nova senha"),
                [f"O link vale {minutos} minutos e funciona uma vez. Se não foi você que pediu, "
                 "ignore este e-mail: sua senha continua a mesma."],
            ),
        )
    except correio.FalhaEnvio:
        pass  # já registrado no terminal; a resposta continua a mesma para não revelar nada


@router.post(
    "/esqueci-senha",
    response_model=Mensagem,
    status_code=202,
    summary="Pedir link para redefinir a senha",
    description=(
        "Gera um link de uso único que vale "
        f"{int(VALIDADE_LINK.total_seconds() // 60)} minutos. A resposta é sempre a mesma, "
        "exista ou não o e-mail, para não revelar quem tem conta. Sem SMTP configurado, "
        "o link aparece no terminal do backend."
    ),
)
def esqueci_senha(dados: EsqueciSenha, background: BackgroundTasks, db: Session = Depends(get_db)):
    usuario = db.scalar(select(Usuario).where(Usuario.email == dados.email.lower()))
    if usuario is not None:
        agora = _agora()
        recentes = db.scalar(
            select(func.count()).where(
                RedefinicaoSenha.usuario_id == usuario.id,
                RedefinicaoSenha.criado_em > agora - timedelta(hours=1),
            )
        )
        if recentes < MAX_LINKS_POR_HORA:
            token, token_hash = gerar_token_redefinicao()
            db.add(
                RedefinicaoSenha(
                    usuario_id=usuario.id,
                    token_hash=token_hash,
                    expira_em=agora + VALIDADE_LINK,
                    criado_em=agora,
                )
            )
            db.commit()
            # Envia depois de responder: o tempo de resposta não revela se a conta existe
            background.add_task(enviar_link_redefinicao, usuario.email, usuario.nome, token)
    return Mensagem(mensagem=MSG_ESQUECI)


@router.post(
    "/redefinir-senha",
    status_code=204,
    summary="Criar nova senha com o link recebido",
    description=(
        "Troca a senha usando o token do link. O link só funciona uma vez, e todos os "
        "logins abertos com a senha antiga deixam de valer."
    ),
    responses={400: {"description": "Link inválido, já usado ou expirado"}},
)
def redefinir_senha(dados: RedefinirSenha, db: Session = Depends(get_db)):
    agora = _agora()
    try:
        pedido = db.scalar(
            select(RedefinicaoSenha)
            .where(RedefinicaoSenha.token_hash == hash_token(dados.token))
            .with_for_update()  # o mesmo link usado duas vezes ao mesmo tempo: só um passa
        )
        if pedido is None or pedido.usado_em is not None or com_fuso(pedido.expira_em) <= agora:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "Link inválido ou expirado. Peça um novo em \"Esqueci minha senha\".",
            )

        usuario = db.get(Usuario, pedido.usuario_id)
        usuario.senha_hash = gerar_hash(dados.nova_senha)
        usuario.senha_alterada_em = agora
        # Invalida este e qualquer outro link pendente do mesmo usuário
        db.execute(
            update(RedefinicaoSenha)
            .where(RedefinicaoSenha.usuario_id == usuario.id, RedefinicaoSenha.usado_em.is_(None))
            .values(usado_em=agora)
        )
        db.execute(delete(FalhaLogin).where(FalhaLogin.email == usuario.email))
        db.commit()
    except Exception:
        db.rollback()
        raise


@router.post(
    "/eu/organizador",
    response_model=UsuarioResposta,
    summary="Passar a organizar eventos",
    description="Transforma a conta de cliente em organizador, na hora. Os ingressos comprados continuam na conta.",
    responses={409: {"description": "A conta já é de organizador ou é de administrador"}},
)
def virar_organizador(usuario: Usuario = Depends(get_usuario_atual), db: Session = Depends(get_db)):
    if usuario.tipo != "cliente":
        raise HTTPException(status.HTTP_409_CONFLICT, "Esta conta já é de organizador" if usuario.tipo == "organizador"
                            else "Contas de administrador não organizam eventos")
    usuario.tipo = "organizador"
    usuario.organizador_status = "aprovado"
    db.commit()
    db.refresh(usuario)
    return usuario
