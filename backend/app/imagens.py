"""Leitura das imagens enviadas no corpo da requisição (capa de evento e foto de perfil)."""
from fastapi import HTTPException, Request

FORMATOS = ("image/jpeg", "image/png", "image/webp")


def tipo_da_imagem(dados: bytes) -> str | None:
    """Descobre o formato pelos primeiros bytes do arquivo (não confia no nome nem no cabeçalho)."""
    if dados.startswith(bytes.fromhex("ffd8ff")):
        return "image/jpeg"
    if dados.startswith(bytes.fromhex("89504e470d0a1a0a")):
        return "image/png"
    if dados[:4] == b"RIFF" and dados[8:12] == b"WEBP":
        return "image/webp"
    return None


def exigir_imagem(dados: bytes) -> str:
    """Devolve o formato da imagem, ou responde 422 (vazia) ou 415 (formato não aceito)."""
    if not dados:
        raise HTTPException(422, "Envie a imagem no corpo da requisição")
    tipo = tipo_da_imagem(dados)
    if tipo is None:
        raise HTTPException(415, "Formato não aceito. Use uma imagem JPEG, PNG ou WebP.")
    return tipo


async def ler_imagem(request: Request, tamanho_max: int) -> bytes:
    """Lê o corpo da requisição (a imagem), parando se passar do tamanho máximo."""
    mensagem = f"A imagem pode ter no máximo {tamanho_max // (1024 * 1024)} MB"
    tamanho = request.headers.get("content-length", "")
    if tamanho.isdigit() and int(tamanho) > tamanho_max:
        raise HTTPException(413, mensagem)
    dados = bytearray()
    async for parte in request.stream():
        dados.extend(parte)
        if len(dados) > tamanho_max:
            raise HTTPException(413, mensagem)
    return bytes(dados)
