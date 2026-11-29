from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from src.core.clock import TZ_RECIFE
from src.core.exceptions import (
    RegraNegocioError,
    RetroatividadeInvalidaError,
    TransicaoInvalidaError,
)
from src.domain.enums import MotivoCancelamentoVenda, PapelCliente, StatusOrdemServico
from src.services.operacional_service import avancar_status_os, registrar_repasse_dua
from src.services.vendas_service import (
    cancelar_venda_ou_os,
    contratar_venda,
    criar_orcamento,
    criar_ou_atualizar_vaga,
)


class TestVendasUnitValidacoes:
    def test_vaga_valida_turno_e_capacidade_positiva(self):
        with pytest.raises(RegraNegocioError, match="Turno"):
            criar_ou_atualizar_vaga(
                data_atendimento=date(2026, 12, 1),
                turno="NOITE",
                capacidade_maxima=5,
                usuario_id=uuid4(),
            )

        with pytest.raises(RegraNegocioError, match="Capacidade"):
            criar_ou_atualizar_vaga(
                data_atendimento=date(2026, 12, 1),
                turno="MANHA",
                capacidade_maxima=0,
                usuario_id=uuid4(),
            )

        with pytest.raises(RegraNegocioError, match="Capacidade"):
            criar_ou_atualizar_vaga(
                data_atendimento=date(2026, 12, 1),
                turno="TARDE",
                capacidade_maxima=True,  # type: ignore[arg-type]
                usuario_id=uuid4(),
            )

    def test_orcamento_valida_desconto_valores_negativos_e_fuso_horario(self):
        agora_dt = datetime(2026, 11, 29, 10, 0, 0, tzinfo=TZ_RECIFE)
        ingenuo = datetime(2026, 11, 29, 10, 0, 0)

        with pytest.raises(RegraNegocioError, match="desconto"):
            criar_orcamento(
                cliente_id=uuid4(),
                papel_cliente=PapelCliente.PROPRIETARIO,
                veiculo_id=uuid4(),
                servico_id=uuid4(),
                agenda_vaga_id=None,
                valor_honorarios=Decimal("200.00"),
                valor_taxas_detran=Decimal("100.00"),
                valor_desconto=Decimal("250.00"),
                data_vencimento_recebimento=date(2026, 12, 10),
                usuario_id=uuid4(),
                ocorrido_em=agora_dt,
            )

        with pytest.raises(RegraNegocioError, match="negativo"):
            criar_orcamento(
                cliente_id=uuid4(),
                papel_cliente="COMPRADOR",
                veiculo_id=uuid4(),
                servico_id=uuid4(),
                agenda_vaga_id=None,
                valor_honorarios=Decimal("-10.00"),
                valor_taxas_detran=Decimal("50.00"),
                valor_desconto=Decimal("0.00"),
                data_vencimento_recebimento=date(2026, 12, 10),
                usuario_id=uuid4(),
                ocorrido_em=agora_dt,
            )

        with pytest.raises(RetroatividadeInvalidaError):
            criar_orcamento(
                cliente_id=uuid4(),
                papel_cliente="PROPRIETARIO",
                veiculo_id=uuid4(),
                servico_id=uuid4(),
                agenda_vaga_id=None,
                valor_honorarios=Decimal("100.00"),
                valor_taxas_detran=Decimal("50.00"),
                valor_desconto=Decimal("0.00"),
                data_vencimento_recebimento=date(2026, 12, 10),
                usuario_id=uuid4(),
                ocorrido_em=ingenuo,
            )

        with pytest.raises(RegraNegocioError, match="Papel do cliente"):
            criar_orcamento(
                cliente_id=uuid4(),
                papel_cliente="DESPACHANTE",
                veiculo_id=uuid4(),
                servico_id=uuid4(),
                agenda_vaga_id=None,
                valor_honorarios=Decimal("100.00"),
                valor_taxas_detran=Decimal("50.00"),
                valor_desconto=Decimal("0.00"),
                data_vencimento_recebimento=date(2026, 12, 10),
                usuario_id=uuid4(),
                ocorrido_em=agora_dt,
            )

    def test_contratar_e_cancelar_validam_ids_motivo_e_fuso(self):
        ingenuo = datetime(2026, 11, 29, 10, 0, 0)
        agora_dt = datetime(2026, 11, 29, 10, 0, 0, tzinfo=TZ_RECIFE)

        with pytest.raises(RetroatividadeInvalidaError):
            contratar_venda(venda_id=uuid4(), usuario_id=uuid4(), ocorrido_em=ingenuo)

        with pytest.raises(RegraNegocioError, match="venda"):
            contratar_venda(venda_id="nao-eh-uuid", usuario_id=uuid4(), ocorrido_em=agora_dt)

        with pytest.raises(RegraNegocioError, match="Motivo"):
            cancelar_venda_ou_os(
                venda_id=uuid4(),
                motivo_cancelamento="MOTIVO_ALEATORIO",
                usuario_id=uuid4(),
                ocorrido_em=agora_dt,
            )

        with pytest.raises(RetroatividadeInvalidaError):
            cancelar_venda_ou_os(
                venda_id=uuid4(),
                motivo_cancelamento=MotivoCancelamentoVenda.DESISTENCIA_CLIENTE,
                usuario_id=uuid4(),
                ocorrido_em=ingenuo,
            )


class TestOperacionalUnitValidacoes:
    def test_repasse_dua_e_avancar_os_validam_entradas_basicas(self):
        agora_dt = datetime(2026, 11, 29, 10, 0, 0, tzinfo=TZ_RECIFE)
        ingenuo = datetime(2026, 11, 29, 10, 0, 0)

        with pytest.raises(RegraNegocioError, match="maior que zero"):
            registrar_repasse_dua(
                os_id=uuid4(),
                valor_dua_real=Decimal("0.00"),
                forma_pagamento="PIX",
                usuario_id=uuid4(),
                ocorrido_em=agora_dt,
            )

        with pytest.raises(RegraNegocioError, match="Forma de pagamento"):
            registrar_repasse_dua(
                os_id=uuid4(),
                valor_dua_real=Decimal("180.00"),
                forma_pagamento="CHEQUE",
                usuario_id=uuid4(),
                ocorrido_em=agora_dt,
            )

        with pytest.raises(RetroatividadeInvalidaError):
            registrar_repasse_dua(
                os_id=uuid4(),
                valor_dua_real=Decimal("180.00"),
                forma_pagamento="PIX",
                usuario_id=uuid4(),
                ocorrido_em=ingenuo,
            )

        with pytest.raises(TransicaoInvalidaError):
            avancar_status_os(
                os_id=uuid4(),
                novo_status="ETAPA_INVALIDA",
                usuario_id=uuid4(),
                ocorrido_em=agora_dt,
            )

        with pytest.raises(RetroatividadeInvalidaError):
            avancar_status_os(
                os_id=uuid4(),
                novo_status=StatusOrdemServico.AGUARDANDO_DUA,
                usuario_id=uuid4(),
                ocorrido_em=ingenuo,
            )

        with pytest.raises(RegraNegocioError, match="Motivo da pendência"):
            avancar_status_os(
                os_id=uuid4(),
                novo_status=StatusOrdemServico.PENDENCIA_DETRAN,
                usuario_id=uuid4(),
                ocorrido_em=agora_dt,
                motivo_pendencia="MOTIVO_INVALIDO",
            )
