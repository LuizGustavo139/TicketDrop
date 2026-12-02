from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_usuario_atual
from app.models import Usuario
from app.schemas import Token, UsuarioCadastro, UsuarioLogin, UsuarioResposta
from app.security import criar_token, gerar_hash, verificar_senha

router = APIRouter(prefix="/auth", tags=["Autenticação"])


@router.post(
    "/cadastro",
    response_model=UsuarioResposta,
    status_code=201,
    summary="Cadastrar usuário",
    description="Cria uma conta. O `tipo` pode ser `cliente` (padrão) ou `organizador`. A senha é guardada com hash e nunca é devolvida.",
    responses={409: {"description": "E-mail já cadastrado"}},
)
def cadastrar(dados: UsuarioCadastro, db: Session = Depends(get_db)):
    email = dados.email.lower()

    if db.scalar(select(Usuario).where(Usuario.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "E-mail já cadastrado")

    usuario = Usuario(
        nome=dados.nome.strip(),
        email=email,
        senha_hash=gerar_hash(dados.senha),
        tipo=dados.tipo,
    )
    db.add(usuario)
    try:
        db.commit()
    except IntegrityError:  # dois cadastros iguais ao mesmo tempo
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "E-mail já cadastrado")

    db.refresh(usuario)
    return usuario


@router.post(
    "/login",
    response_model=Token,
    summary="Fazer login",
    description="Devolve o `access_token` (JWT). Use-o no botão **Authorize** ou no cabeçalho `Authorization: Bearer <token>`.",
    responses={401: {"description": "E-mail ou senha incorretos"}},
)
def login(dados: UsuarioLogin, db: Session = Depends(get_db)):
    usuario = db.scalar(select(Usuario).where(Usuario.email == dados.email.lower()))

    # Mesma mensagem nos dois casos, para não revelar quais e-mails existem
    if usuario is None or not verificar_senha(dados.senha, usuario.senha_hash):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "E-mail ou senha incorretos"
        )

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