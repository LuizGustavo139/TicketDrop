"""Categorias de evento: valor guardado no banco -> nome mostrado no site.

Para criar uma categoria nova: acrescente aqui E faça uma migração que
atualize o CHECK da coluna eventos.categoria.
"""
from typing import Literal

CATEGORIAS: dict[str, str] = {
    "show": "Shows e música",
    "festa": "Festas",
    "teatro": "Teatro e dança",
    "comedia": "Stand-up e comédia",
    "esporte": "Esportes",
    "curso": "Cursos e palestras",
    "infantil": "Infantil",
    "outro": "Outros",
}

Categoria = Literal["show", "festa", "teatro", "comedia", "esporte", "curso", "infantil", "outro"]
