"""Schemas (o que a API recebe e devolve)."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UsuarioCadastro(BaseModel):
    nome: str = Field(min_length=2, max_length=100)
    email: EmailStr
    # bcrypt só aceita até 72 bytes, por isso o limite
    senha: str = Field(min_length=8, max_length=64)
    tipo: Literal["cliente", "organizador"] = "cliente"


class UsuarioLogin(BaseModel):
    email: EmailStr
    senha: str


class UsuarioResposta(BaseModel):
    # A resposta NUNCA inclui a senha nem o hash
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str
    email: EmailStr
    tipo: str


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
