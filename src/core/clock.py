from __future__ import annotations

from collections.abc import Callable
from contextlib import contextmanager
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

TZ_RECIFE = ZoneInfo("America/Recife")

_clock_provider: Callable[[], datetime] | None = None


def set_clock_provider(provider: Callable[[], datetime] | None) -> None:
    """Injeta um provedor de data/hora (usado em testes e no seed histórico)."""
    global _clock_provider
    _clock_provider = provider


def reset_clock_provider() -> None:
    """Restaura o relógio padrão do sistema em America/Recife."""
    global _clock_provider
    _clock_provider = None


@contextmanager
def usar_relogio(provider: Callable[[], datetime]):
    """Context manager para sobrescrever temporariamente o relógio de domínio."""
    anterior = _clock_provider
    set_clock_provider(provider)
    try:
        yield
    finally:
        set_clock_provider(anterior)


def garantir_aware_recife(dt: datetime) -> datetime:
    """Valida que um datetime possui fuso horário e o converte para America/Recife."""
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("Datetime deve possuir fuso horário (timezone-aware).")
    return dt.astimezone(TZ_RECIFE)


def agora() -> datetime:
    """Retorna o instante atual no fuso horário único America/Recife."""
    if _clock_provider is not None:
        instante = _clock_provider()
        return garantir_aware_recife(instante)
    return datetime.now(TZ_RECIFE)


def dia_recife(dt: datetime) -> date:
    """Extrai a data local em America/Recife a partir de um datetime aware."""
    return garantir_aware_recife(dt).date()


def combinar_data_ui(data: date, minimo: datetime | None = None) -> datetime:
    """Converte data selecionada na UI para timestamp em America/Recife.

    Se a data corresponder ao dia corrente em Recife, preserva a hora atual de agora();
    caso contrário, fixa ao meio-dia (12:00:00) em Recife.

    `minimo` é o instante do evento pai/anterior (ex.: criação do título, última baixa,
    último evento da OS). Quando a data escolhida é passada, cai no mesmo dia de `minimo`
    em Recife e as 12:00:00 seriam anteriores a ele, o meio-dia violaria a monotonicidade
    (RN-06); nesse caso devolve `min(agora(), minimo)`, ou seja, o próprio `minimo`.
    Nos demais casos o comportamento é o de sempre (12:00:00).
    """
    data_alvo = dia_recife(data) if isinstance(data, datetime) else data
    atual = agora()
    if data_alvo == atual.date():
        return atual
    meio_dia = datetime.combine(data_alvo, time(12, 0, 0), tzinfo=TZ_RECIFE)
    if minimo is not None:
        minimo_recife = garantir_aware_recife(minimo)
        if minimo_recife.date() == data_alvo and meio_dia < minimo_recife:
            return min(atual, minimo_recife)
    return meio_dia
