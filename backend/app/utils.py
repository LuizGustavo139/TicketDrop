from datetime import datetime, timedelta, timezone

FUSO_BR = timezone(timedelta(hours=-3))

# O cliente pode cancelar um ingresso que comprou até este tempo antes do evento
PRAZO_CANCELAMENTO = timedelta(hours=24)


def com_fuso(data: datetime) -> datetime:
    """Se a data veio sem fuso horário, assume o horário de Brasília."""
    return data if data.tzinfo else data.replace(tzinfo=FUSO_BR)


def formatar_data_br(data: datetime) -> str:
    return com_fuso(data).astimezone(FUSO_BR).strftime("%d/%m/%Y às %H:%M")


def formatar_brl(valor) -> str:
    """1234.5 -> "R$ 1.234,50" """
    return "R$ " + f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
