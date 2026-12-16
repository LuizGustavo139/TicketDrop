import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.config import settings

# Hash qualquer, usado quando o e-mail não existe: assim o login demora o mesmo
# tempo nos dois casos e não dá para descobrir quais e-mails estão cadastrados.
_HASH_FALSO = bcrypt.hashpw(b"senha-que-nao-existe", bcrypt.gensalt()).decode("utf-8")


def gerar_hash(senha: str) -> str:
    return bcrypt.hashpw(senha.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verificar_senha(senha: str, senha_hash: str | None) -> bool:
    if senha_hash is None:
        bcrypt.checkpw(senha.encode("utf-8"), _HASH_FALSO.encode("utf-8"))
        return False
    return bcrypt.checkpw(senha.encode("utf-8"), senha_hash.encode("utf-8"))


def criar_token(usuario_id: int) -> str:
    agora = datetime.now(timezone.utc)
    payload = {
        "sub": str(usuario_id),
        "iat": agora,
        # Momento exato da emissão (com fração de segundo): permite invalidar tokens
        # antigos. O "iat" padrão é arredondado para segundos inteiros.
        "emitido": agora.timestamp(),
        "exp": agora + timedelta(minutes=settings.access_token_expire_minutes),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)


def decodificar_token(token: str) -> dict:
    """Levanta jwt.PyJWTError se o token for inválido ou estiver expirado."""
    return jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])


def gerar_token_redefinicao() -> tuple[str, str]:
    """Devolve (token, hash). O token vai no link; no banco fica só o hash."""
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def gerar_codigo_verificacao() -> str:
    """Código de 6 dígitos, de 000000 a 999999."""
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_codigo(email: str, codigo: str) -> str:
    # HMAC com a SECRET_KEY: só 1 milhão de códigos possíveis, então um hash simples
    # seria fácil de reverter por quem visse o banco. Sem a chave, não é.
    mensagem = f"{email.lower()}:{codigo}".encode("utf-8")
    return hmac.new(settings.secret_key.encode("utf-8"), mensagem, hashlib.sha256).hexdigest()


def codigos_iguais(hash_a: str, hash_b: str) -> bool:
    """Comparação em tempo constante (não dá pistas pelo tempo de resposta)."""
    return hmac.compare_digest(hash_a, hash_b)
