"""Dependências reutilizáveis: usuário logado e controle de perfil."""
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Usuario
from app.security import decodificar_token

bearer = HTTPBearer()
bearer_opcional = HTTPBearer(auto_error=False)


def _usuario_do_token(token: str, db: Session) -> Usuario | None:
    try:
        payload = decodificar_token(token)
        usuario_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None
    usuario = db.get(Usuario, usuario_id)
    if usuario is None or not usuario.ativo or usuario.excluido_em is not None:
        return None  # conta desativada ou excluída: o login aberto deixa de valer
    # Trocou a senha depois que o token foi emitido? O token antigo não vale mais.
    if usuario.senha_alterada_em is not None:
        emitido = payload.get("emitido")
        if not isinstance(emitido, (int, float)) or emitido < usuario.senha_alterada_em.timestamp():
            return None
    return usuario


def get_usuario_atual(
    credenciais: HTTPAuthorizationCredentials = Depends(bearer),
    db: Session = Depends(get_db),
) -> Usuario:
    usuario = _usuario_do_token(credenciais.credentials, db)
    if usuario is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido ou expirado",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return usuario


def get_usuario_opcional(
    credenciais: HTTPAuthorizationCredentials | None = Depends(bearer_opcional),
    db: Session = Depends(get_db),
) -> Usuario | None:
    """Para rotas públicas que mudam um pouco quando há alguém logado."""
    if credenciais is None:
        return None
    return _usuario_do_token(credenciais.credentials, db)


def exigir_organizador(usuario: Usuario = Depends(get_usuario_atual)) -> Usuario:
    """Use nas rotas que só organizadores podem acessar."""
    if usuario.tipo != "organizador":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas organizadores podem fazer isso",
        )
    return usuario


def exigir_admin(usuario: Usuario = Depends(get_usuario_atual)) -> Usuario:
    """Use nas rotas de administração (ex.: aprovar organizadores)."""
    if usuario.tipo != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas administradores podem fazer isso",
        )
    return usuario
