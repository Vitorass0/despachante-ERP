from __future__ import annotations

from src.core.exceptions import RegraNegocioError, TransicaoInvalidaError
from src.domain.enums import StatusOrdemServico

TRANSICOES: dict[StatusOrdemServico, frozenset[StatusOrdemServico]] = {
    StatusOrdemServico.AGUARDANDO_DOCUMENTOS: frozenset(
        {
            StatusOrdemServico.AGUARDANDO_DUA,
            StatusOrdemServico.EM_VISTORIA,
            StatusOrdemServico.PROTOCOLADO_DETRAN,
            StatusOrdemServico.CANCELADO,
        }
    ),
    StatusOrdemServico.AGUARDANDO_DUA: frozenset(
        {
            StatusOrdemServico.EM_VISTORIA,
            StatusOrdemServico.PROTOCOLADO_DETRAN,
            StatusOrdemServico.PENDENCIA_DETRAN,
            StatusOrdemServico.CANCELADO,
        }
    ),
    StatusOrdemServico.EM_VISTORIA: frozenset(
        {
            StatusOrdemServico.AGUARDANDO_DUA,
            StatusOrdemServico.PROTOCOLADO_DETRAN,
            StatusOrdemServico.PENDENCIA_DETRAN,
            StatusOrdemServico.CANCELADO,
        }
    ),
    StatusOrdemServico.PROTOCOLADO_DETRAN: frozenset(
        {
            StatusOrdemServico.CONCLUIDO,
            StatusOrdemServico.PENDENCIA_DETRAN,
            StatusOrdemServico.CANCELADO,
        }
    ),
    StatusOrdemServico.PENDENCIA_DETRAN: frozenset(
        {
            StatusOrdemServico.AGUARDANDO_DUA,
            StatusOrdemServico.EM_VISTORIA,
            StatusOrdemServico.PROTOCOLADO_DETRAN,
            StatusOrdemServico.CANCELADO,
        }
    ),
    StatusOrdemServico.CONCLUIDO: frozenset(),
    StatusOrdemServico.CANCELADO: frozenset(),
}

ESTADOS_TERMINAIS_OS: frozenset[StatusOrdemServico] = frozenset(
    {
        StatusOrdemServico.CONCLUIDO,
        StatusOrdemServico.CANCELADO,
    }
)

ESTADOS_ATIVOS_BAIXA_INSUMOS: frozenset[StatusOrdemServico] = frozenset(
    {
        StatusOrdemServico.AGUARDANDO_DUA,
        StatusOrdemServico.EM_VISTORIA,
        StatusOrdemServico.PROTOCOLADO_DETRAN,
    }
)

_ORDEM_EXIBICAO_ETAPAS: tuple[StatusOrdemServico, ...] = (
    StatusOrdemServico.AGUARDANDO_DUA,
    StatusOrdemServico.EM_VISTORIA,
    StatusOrdemServico.PROTOCOLADO_DETRAN,
    StatusOrdemServico.PENDENCIA_DETRAN,
    StatusOrdemServico.CONCLUIDO,
    StatusOrdemServico.CANCELADO,
)


def normalizar_status_os(status: str | StatusOrdemServico) -> StatusOrdemServico:
    """Converte texto ou enum para StatusOrdemServico, lançando TransicaoInvalidaError."""
    if isinstance(status, StatusOrdemServico):
        return status
    if not isinstance(status, str):
        raise TransicaoInvalidaError("Status de Ordem de Serviço inválido.")
    try:
        return StatusOrdemServico(status.strip().upper())
    except ValueError as exc:
        raise TransicaoInvalidaError(f"Status de Ordem de Serviço inválido: '{status}'.") from exc


def validar_transicao(
    atual: str | StatusOrdemServico,
    novo: str | StatusOrdemServico,
    exige_vistoria: bool,
    ja_passou_por_vistoria: bool,
) -> None:
    """Valida transição de status da Ordem de Serviço conforme regras do Detran-PE."""
    if not isinstance(exige_vistoria, bool) or not isinstance(ja_passou_por_vistoria, bool):
        raise RegraNegocioError(
            "Os indicadores exige_vistoria e ja_passou_por_vistoria devem ser booleanos."
        )

    atual_enum = normalizar_status_os(atual)
    novo_enum = normalizar_status_os(novo)

    if novo_enum not in TRANSICOES[atual_enum]:
        raise TransicaoInvalidaError(f"Transição inválida: {atual_enum.value} -> {novo_enum.value}")
    if novo_enum == StatusOrdemServico.EM_VISTORIA and not exige_vistoria:
        raise TransicaoInvalidaError("Este serviço não exige vistoria.")
    if (
        novo_enum == StatusOrdemServico.PROTOCOLADO_DETRAN
        and exige_vistoria
        and not ja_passou_por_vistoria
    ):
        raise TransicaoInvalidaError("Vistoria obrigatória antes de protocolar no Detran-PE.")


def listar_proximas_etapas(
    atual: str | StatusOrdemServico,
    exige_vistoria: bool,
    ja_passou_por_vistoria: bool,
    *,
    incluir_cancelado: bool = False,
) -> list[StatusOrdemServico]:
    """Lista os próximos status válidos a partir do estado atual e regras do serviço."""
    proximos: list[StatusOrdemServico] = []
    for candidato in _ORDEM_EXIBICAO_ETAPAS:
        if candidato == StatusOrdemServico.CANCELADO and not incluir_cancelado:
            continue
        try:
            validar_transicao(atual, candidato, exige_vistoria, ja_passou_por_vistoria)
        except TransicaoInvalidaError:
            continue
        proximos.append(candidato)
    return proximos
