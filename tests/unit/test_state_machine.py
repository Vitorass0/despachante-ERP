from __future__ import annotations

import pytest

from src.core.exceptions import RegraNegocioError, TransicaoInvalidaError
from src.domain.enums import StatusOrdemServico
from src.domain.state_machine import (
    TRANSICOES,
    listar_proximas_etapas,
    validar_transicao,
)


class TestMaquinaEstadosOS:
    def test_servico_com_vistoria_bloqueia_protocolo_sem_vistoria_e_libera_apos_vistoria(self):
        # AGUARDANDO_DUA -> PROTOCOLADO_DETRAN bloqueado sem vistoria prévia
        with pytest.raises(TransicaoInvalidaError, match="[Vv]istoria"):
            validar_transicao(
                StatusOrdemServico.AGUARDANDO_DUA,
                StatusOrdemServico.PROTOCOLADO_DETRAN,
                exige_vistoria=True,
                ja_passou_por_vistoria=False,
            )

        # AGUARDANDO_DOCUMENTOS -> PROTOCOLADO_DETRAN também bloqueado sem vistoria prévia
        with pytest.raises(TransicaoInvalidaError, match="[Vv]istoria"):
            validar_transicao(
                StatusOrdemServico.AGUARDANDO_DOCUMENTOS,
                StatusOrdemServico.PROTOCOLADO_DETRAN,
                exige_vistoria=True,
                ja_passou_por_vistoria=False,
            )

        # Entrada em EM_VISTORIA é permitida quando exige_vistoria=True
        validar_transicao(
            StatusOrdemServico.AGUARDANDO_DUA,
            StatusOrdemServico.EM_VISTORIA,
            exige_vistoria=True,
            ja_passou_por_vistoria=False,
        )

        # Estando em EM_VISTORIA (já passou por vistoria), protocolar é permitido
        validar_transicao(
            StatusOrdemServico.EM_VISTORIA,
            StatusOrdemServico.PROTOCOLADO_DETRAN,
            exige_vistoria=True,
            ja_passou_por_vistoria=True,
        )

        # Retornando para AGUARDANDO_DUA ou saindo de PENDENCIA_DETRAN após vistoria prévia
        validar_transicao(
            StatusOrdemServico.AGUARDANDO_DUA,
            StatusOrdemServico.PROTOCOLADO_DETRAN,
            exige_vistoria=True,
            ja_passou_por_vistoria=True,
        )
        validar_transicao(
            StatusOrdemServico.PENDENCIA_DETRAN,
            StatusOrdemServico.PROTOCOLADO_DETRAN,
            exige_vistoria=True,
            ja_passou_por_vistoria=True,
        )

    def test_servico_sem_vistoria_bloqueia_em_vistoria_e_permite_protocolar_direto(self):
        for origem in (
            StatusOrdemServico.AGUARDANDO_DOCUMENTOS,
            StatusOrdemServico.AGUARDANDO_DUA,
            StatusOrdemServico.PENDENCIA_DETRAN,
        ):
            with pytest.raises(TransicaoInvalidaError, match="[Vv]istoria"):
                validar_transicao(
                    origem,
                    StatusOrdemServico.EM_VISTORIA,
                    exige_vistoria=False,
                    ja_passou_por_vistoria=False,
                )

            validar_transicao(
                origem,
                StatusOrdemServico.PROTOCOLADO_DETRAN,
                exige_vistoria=False,
                ja_passou_por_vistoria=False,
            )

    def test_estados_terminais_rejeitam_qualquer_transicao(self):
        assert TRANSICOES[StatusOrdemServico.CONCLUIDO] == frozenset()
        assert TRANSICOES[StatusOrdemServico.CANCELADO] == frozenset()

        for terminal in (StatusOrdemServico.CONCLUIDO, StatusOrdemServico.CANCELADO):
            for destino in StatusOrdemServico:
                with pytest.raises(TransicaoInvalidaError):
                    validar_transicao(
                        terminal,
                        destino,
                        exige_vistoria=False,
                        ja_passou_por_vistoria=False,
                    )
                with pytest.raises(TransicaoInvalidaError):
                    validar_transicao(
                        terminal,
                        destino,
                        exige_vistoria=True,
                        ja_passou_por_vistoria=True,
                    )

    def test_transicoes_estruturalmente_invalidas_e_autotransicoes(self):
        invalidas = [
            (StatusOrdemServico.AGUARDANDO_DOCUMENTOS, StatusOrdemServico.CONCLUIDO),
            (StatusOrdemServico.AGUARDANDO_DOCUMENTOS, StatusOrdemServico.PENDENCIA_DETRAN),
            (StatusOrdemServico.AGUARDANDO_DUA, StatusOrdemServico.CONCLUIDO),
            (StatusOrdemServico.AGUARDANDO_DUA, StatusOrdemServico.AGUARDANDO_DOCUMENTOS),
            (StatusOrdemServico.EM_VISTORIA, StatusOrdemServico.CONCLUIDO),
            (StatusOrdemServico.EM_VISTORIA, StatusOrdemServico.AGUARDANDO_DOCUMENTOS),
            (StatusOrdemServico.PROTOCOLADO_DETRAN, StatusOrdemServico.AGUARDANDO_DUA),
            (StatusOrdemServico.PROTOCOLADO_DETRAN, StatusOrdemServico.EM_VISTORIA),
            (StatusOrdemServico.PENDENCIA_DETRAN, StatusOrdemServico.CONCLUIDO),
            (StatusOrdemServico.PENDENCIA_DETRAN, StatusOrdemServico.AGUARDANDO_DOCUMENTOS),
        ]
        for atual, novo in invalidas:
            with pytest.raises(TransicaoInvalidaError):
                validar_transicao(atual, novo, exige_vistoria=True, ja_passou_por_vistoria=True)

        for status in StatusOrdemServico:
            with pytest.raises(TransicaoInvalidaError):
                validar_transicao(status, status, exige_vistoria=True, ja_passou_por_vistoria=True)

    def test_aceita_strings_e_rejeita_status_ou_flags_invalidas(self):
        validar_transicao(
            "aguardando_documentos",
            "aguardando_dua",
            exige_vistoria=True,
            ja_passou_por_vistoria=False,
        )

        with pytest.raises(TransicaoInvalidaError):
            validar_transicao(
                "STATUS_INEXISTENTE",
                StatusOrdemServico.AGUARDANDO_DUA,
                exige_vistoria=False,
                ja_passou_por_vistoria=False,
            )

        with pytest.raises(TransicaoInvalidaError):
            validar_transicao(
                StatusOrdemServico.AGUARDANDO_DOCUMENTOS,
                "OUTRO_INEXISTENTE",
                exige_vistoria=False,
                ja_passou_por_vistoria=False,
            )

        with pytest.raises(RegraNegocioError):
            validar_transicao(
                StatusOrdemServico.AGUARDANDO_DOCUMENTOS,
                StatusOrdemServico.AGUARDANDO_DUA,
                exige_vistoria="sim",  # type: ignore[arg-type]
                ja_passou_por_vistoria=False,
            )

    def test_listar_proximas_etapas_filtra_por_vistoria_e_historico(self):
        assert listar_proximas_etapas(
            StatusOrdemServico.AGUARDANDO_DUA,
            exige_vistoria=True,
            ja_passou_por_vistoria=False,
        ) == [
            StatusOrdemServico.EM_VISTORIA,
            StatusOrdemServico.PENDENCIA_DETRAN,
        ]

        assert listar_proximas_etapas(
            StatusOrdemServico.AGUARDANDO_DUA,
            exige_vistoria=True,
            ja_passou_por_vistoria=True,
        ) == [
            StatusOrdemServico.EM_VISTORIA,
            StatusOrdemServico.PROTOCOLADO_DETRAN,
            StatusOrdemServico.PENDENCIA_DETRAN,
        ]

        assert listar_proximas_etapas(
            StatusOrdemServico.AGUARDANDO_DOCUMENTOS,
            exige_vistoria=False,
            ja_passou_por_vistoria=False,
        ) == [
            StatusOrdemServico.AGUARDANDO_DUA,
            StatusOrdemServico.PROTOCOLADO_DETRAN,
        ]

        assert (
            listar_proximas_etapas(
                StatusOrdemServico.CONCLUIDO,
                exige_vistoria=True,
                ja_passou_por_vistoria=True,
                incluir_cancelado=True,
            )
            == []
        )
