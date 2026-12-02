from datetime import datetime, timedelta, timezone

FUSO_BR = timezone(timedelta(hours=-3))


def com_fuso(data: datetime) -> datetime:
    """Se a data veio sem fuso horário, assume o horário de Brasília."""
    return data if data.tzinfo else data.replace(tzinfo=FUSO_BR)


def formatar_data_br(data: datetime) -> str:
    return com_fuso(data).astimezone(FUSO_BR).strftime("%d/%m/%Y às %H:%M")
