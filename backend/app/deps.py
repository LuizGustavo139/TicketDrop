"""Dependências reutilizáveis: usuário logado e controle de perfil."""
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Usuario
from app.security import decodificar_token

bearer = HTTPBearer()


def get_usuario_atual(
    credenciais: HTTPAuthorizationCredentials = Depends(bearer),
    db: Session = Depends(get_db),
) -> Usuario:
    erro = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Token inválido ou expirado",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decodificar_token(credenciais.credentials)
        usuario_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise erro

    usuario = db.get(Usuario, usuario_id)
    if usuario is None:
        raise erro
    return usuario


def exigir_organizador(usuario: Usuario = Depends(get_usuario_atual)) -> Usuario:
    """Use nas rotas que só organizadores podem acessar."""
    if usuario.tipo != "organizador":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas organizadores podem fazer isso",
        )
    return usuario
