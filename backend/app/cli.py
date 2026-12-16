"""Comandos de terminal do backend.

Uso (de dentro da pasta backend/, com o ambiente virtual ativo):
    python -m app.cli criar-admin

Cria um administrador, ou transforma em administrador uma conta que já existe.
Atenção: age no banco do DATABASE_URL do .env.
"""
import argparse
import getpass
import sys
from urllib.parse import urlsplit

from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.models import Usuario
from app.security import gerar_hash


def criar_admin() -> None:
    destino = urlsplit(settings.database_url)
    print(f"Banco: {destino.hostname}{destino.path}")
    email = input("E-mail do administrador: ").strip().lower()
    if "@" not in email:
        sys.exit("E-mail inválido.")

    with SessionLocal() as db:
        usuario = db.scalar(select(Usuario).where(Usuario.email == email))
        if usuario is not None:
            if usuario.tipo == "admin":
                print("Essa conta já é administradora.")
                return
            resposta = input(f"A conta de {usuario.nome} ({usuario.tipo}) vai virar admin. Confirmar? [s/N] ")
            if resposta.strip().lower() != "s":
                sys.exit("Cancelado.")
            usuario.tipo = "admin"
        else:
            nome = input("Nome: ").strip()
            senha = getpass.getpass("Senha (8 a 64 caracteres): ")
            if len(nome) < 2 or not 8 <= len(senha) <= 64:
                sys.exit("Nome precisa de 2+ letras e a senha de 8 a 64 caracteres.")
            if senha != getpass.getpass("Repita a senha: "):
                sys.exit("As senhas não conferem.")
            db.add(Usuario(nome=nome, email=email, senha_hash=gerar_hash(senha), tipo="admin"))
        db.commit()
    print("Pronto: administrador configurado.")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="Comandos do Sistema de Ingressos")
    sub = parser.add_subparsers(dest="comando", required=True)
    sub.add_parser("criar-admin", help="Cria um administrador ou promove uma conta existente")
    args = parser.parse_args()
    if args.comando == "criar-admin":
        criar_admin()


if __name__ == "__main__":
    main()
