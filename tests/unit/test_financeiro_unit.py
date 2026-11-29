from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from src.core.clock import TZ_RECIFE, reset_clock_provider, set_clock_provider
from src.core.exceptions import RegraNegocioError, RetroatividadeInvalidaError
from src.services.financeiro_service import (
    cancelar_titulo_manual_sem_baixa,
    cancelar_titulo_sem_baixa,
    cancelar_titulos_por_origens_sem_baixa,
    criar_titulo,
    criar_titulo_manual,
    listar_baixas_titulo,
    listar_extrato_baixas,
    listar_titulos,
    obter_resumo_fluxo_caixa,
    obter_titulo,
    registrar_baixa,
)


@pytest.fixture(autouse=True)
def _restaurar_relogio():
    yield
    reset_clock_provider()


class TestFinanceiroValidacoesUnitarias:
    def test_helpers_transacionais_exigem_conexao(self):
        agora_recife = datetime(2026, 11, 29, 10, 0, 0, tzinfo=TZ_RECIFE)
        with pytest.raises(RegraNegocioError, match="Conexão"):
            criar_titulo(
                None,  # type: ignore[arg-type]
                tipo="RECEITA",
                natureza="HONORARIO_SERVICO",
                descricao="Sem conexão",
                valor_original=Decimal("100.00"),
                data_vencimento=date(2026, 12, 1),
                origem_tipo="MANUAL",
                origem_id=None,
                usuario_id=uuid4(),
                ocorrido_em=agora_recife,
            )

        with pytest.raises(RegraNegocioError, match="Conexão"):
            cancelar_titulo_sem_baixa(
                None,  # type: ignore[arg-type]
                titulo_id=uuid4(),
                usuario_id=uuid4(),
                ocorrido_em=agora_recife,
                motivo="Sem conexão",
            )

        with pytest.raises(RegraNegocioError, match="Conexão"):
            cancelar_titulos_por_origens_sem_baixa(
                None,  # type: ignore[arg-type]
                origens=[("VENDA", uuid4())],
                usuario_id=uuid4(),
                ocorrido_em=agora_recife,
                motivo="Sem conexão",
            )

    def test_criar_titulo_valida_regras_de_entrada_antes_do_banco(self):
        conn = MagicMock()
        agora_recife = datetime(2026, 11, 29, 10, 0, 0, tzinfo=TZ_RECIFE)
        base_kwargs = {
            "tipo": "RECEITA",
            "natureza": "HONORARIO_SERVICO",
            "descricao": "Honorário padrão",
            "valor_original": Decimal("100.00"),
            "data_vencimento": date(2026, 12, 1),
            "origem_tipo": "MANUAL",
            "origem_id": None,
            "usuario_id": uuid4(),
            "ocorrido_em": agora_recife,
        }

        with pytest.raises(RegraNegocioError, match="Tipo"):
            criar_titulo(conn, **{**base_kwargs, "tipo": "OUTRO"})

        with pytest.raises(RegraNegocioError, match="Natureza"):
            criar_titulo(conn, **{**base_kwargs, "natureza": "INVALIDA"})

        with pytest.raises(RegraNegocioError, match="incompatível"):
            criar_titulo(conn, **{**base_kwargs, "natureza": "COMPRA_INSUMO"})

        with pytest.raises(RegraNegocioError, match="Descrição"):
            criar_titulo(conn, **{**base_kwargs, "descricao": "   "})

        for valor_invalido in (
            Decimal("0.00"),
            Decimal("-50.00"),
            Decimal("0.005"),
            Decimal("100.004"),
            "10.999",
            0.005,
            Decimal("1e30"),
            Decimal("10000000000.00"),
            Decimal("NaN"),
            True,
        ):
            with pytest.raises(RegraNegocioError):
                criar_titulo(conn, **{**base_kwargs, "valor_original": valor_invalido})

        with pytest.raises(RegraNegocioError, match="Data de vencimento"):
            criar_titulo(
                conn,
                **{**base_kwargs, "data_vencimento": datetime(2026, 12, 1, 10, 0)},
            )

        with pytest.raises(RegraNegocioError, match="Origem"):
            criar_titulo(conn, **{**base_kwargs, "origem_tipo": "OUTRA"})

        with pytest.raises(RegraNegocioError, match="MANUAL"):
            criar_titulo(conn, **{**base_kwargs, "origem_id": uuid4()})

        with pytest.raises(RegraNegocioError, match="origem_id"):
            criar_titulo(
                conn,
                **{**base_kwargs, "origem_tipo": "VENDA", "origem_id": None},
            )

        with pytest.raises(RetroatividadeInvalidaError, match="fuso horário"):
            criar_titulo(
                conn,
                **{**base_kwargs, "ocorrido_em": datetime(2026, 11, 29, 10, 0)},
            )

        assert not conn.cursor.called

    def test_registrar_baixa_e_cancelamentos_rejeitam_payload_invalido_sem_tocar_banco(self):
        set_clock_provider(lambda: datetime(2026, 11, 29, 12, 0, 0, tzinfo=TZ_RECIFE))
        conn = MagicMock()
        agora_recife = datetime(2026, 11, 29, 12, 0, 0, tzinfo=TZ_RECIFE)

        with pytest.raises(RegraNegocioError, match="título"):
            registrar_baixa(
                titulo_id="nao-e-uuid",
                valor_pago=Decimal("10.00"),
                forma_pagamento="PIX",
                usuario_id=uuid4(),
                ocorrido_em=agora_recife,
                conn=conn,
            )

        with pytest.raises(RetroatividadeInvalidaError):
            registrar_baixa(
                titulo_id=uuid4(),
                valor_pago=Decimal("10.00"),
                forma_pagamento="PIX",
                usuario_id=uuid4(),
                ocorrido_em="2026-11-29",  # type: ignore[arg-type]
                conn=conn,
            )

        with pytest.raises(RetroatividadeInvalidaError, match="fuso horário"):
            registrar_baixa(
                titulo_id=uuid4(),
                valor_pago=Decimal("10.00"),
                forma_pagamento="PIX",
                usuario_id=uuid4(),
                ocorrido_em=datetime(2026, 11, 29, 12, 0),
                conn=conn,
            )

        with pytest.raises(RegraNegocioError, match="Forma de pagamento"):
            registrar_baixa(
                titulo_id=uuid4(),
                valor_pago=Decimal("10.00"),
                forma_pagamento="CHEQUE",
                usuario_id=uuid4(),
                ocorrido_em=agora_recife,
                conn=conn,
            )

        for valor_invalido in (
            Decimal("0.00"),
            Decimal("-1.00"),
            Decimal("0.005"),
            Decimal("10.004"),
            "5.125",
            0.005,
            Decimal("1e30"),
        ):
            with pytest.raises(RegraNegocioError):
                registrar_baixa(
                    titulo_id=uuid4(),
                    valor_pago=valor_invalido,
                    forma_pagamento="PIX",
                    usuario_id=uuid4(),
                    ocorrido_em=agora_recife,
                    conn=conn,
                )

        with pytest.raises(RegraNegocioError, match="Motivo"):
            cancelar_titulo_sem_baixa(
                conn,
                titulo_id=uuid4(),
                usuario_id=uuid4(),
                ocorrido_em=agora_recife,
                motivo="   ",
            )

        with pytest.raises(RegraNegocioError, match="MANUAL"):
            cancelar_titulos_por_origens_sem_baixa(
                conn,
                origens=[("MANUAL", uuid4())],
                usuario_id=uuid4(),
                ocorrido_em=agora_recife,
                motivo="Motivo válido",
            )

        with pytest.raises(RegraNegocioError, match="origem"):
            cancelar_titulos_por_origens_sem_baixa(
                conn,
                origens=[("VENDA", "id-invalido")],
                usuario_id=uuid4(),
                ocorrido_em=agora_recife,
                motivo="Motivo válido",
            )

        assert not conn.cursor.called

    def test_consultas_validam_filtros_datas_e_conversao_recife(self):
        with pytest.raises(RegraNegocioError, match="data inicial"):
            obter_resumo_fluxo_caixa(date(2026, 12, 10), date(2026, 12, 1))

        with pytest.raises(RegraNegocioError, match="Data inicial"):
            obter_resumo_fluxo_caixa("2026-12-01", date(2026, 12, 10))  # type: ignore[arg-type]

        with pytest.raises(RegraNegocioError, match="fuso horário"):
            obter_resumo_fluxo_caixa(
                datetime(2026, 12, 1, 10, 0),
                date(2026, 12, 10),
            )

        with pytest.raises(RegraNegocioError, match="data inicial"):
            listar_extrato_baixas(date(2026, 12, 10), date(2026, 12, 1))

        with pytest.raises(RegraNegocioError, match="Tipo"):
            listar_extrato_baixas(tipo="INVALIDO")

        with pytest.raises(RegraNegocioError, match="Tipo"):
            listar_titulos(tipo="INVALIDO")

        with pytest.raises(RegraNegocioError, match="Situação"):
            listar_titulos(situacao="FECHADO")

        with pytest.raises(RegraNegocioError, match="Natureza"):
            listar_titulos(natureza="QUALQUER")

        with pytest.raises(RegraNegocioError, match="Origem"):
            listar_titulos(origem_tipo="INVALIDA")

        with pytest.raises(RegraNegocioError, match="origem"):
            listar_titulos(origem_id="invalido")

        with pytest.raises(RegraNegocioError, match="atrasados"):
            listar_titulos(apenas_atrasados="sim")  # type: ignore[arg-type]

        with pytest.raises(RegraNegocioError, match="vencimento inicial"):
            listar_titulos(
                vencimento_inicio=date(2026, 12, 10),
                vencimento_fim=date(2026, 12, 1),
            )

        with pytest.raises(RegraNegocioError, match="título"):
            obter_titulo("nao-e-uuid")

        with pytest.raises(RegraNegocioError, match="título"):
            listar_baixas_titulo("nao-e-uuid")

        # API pública converte datetime UTC (01:30 do dia 30) para dia local Recife (29/11)
        capturado = {}

        def _fake_fluxo_db(conn, *, data_inicio, data_fim, inicio_ts, fim_exclusivo_ts):
            capturado["data_inicio"] = data_inicio
            capturado["data_fim"] = data_fim
            capturado["inicio_ts"] = inicio_ts
            capturado["fim_exclusivo_ts"] = fim_exclusivo_ts
            return {
                "honorarios_recebidos": Decimal("0"),
                "repasse_dua_entradas": Decimal("0"),
                "repasse_dua_saidas": Decimal("0"),
                "compras_insumos_pagas": Decimal("0"),
                "despesas_fixas_pagas": Decimal("0"),
                "estornos_reembolsos_pagos": Decimal("0"),
                "total_receitas_realizadas": Decimal("0"),
                "total_despesas_realizadas": Decimal("0"),
                "honorarios_a_receber": Decimal("0"),
                "repasse_dua_a_receber": Decimal("0"),
                "repasse_dua_a_pagar": Decimal("0"),
                "compras_insumos_a_pagar": Decimal("0"),
                "despesas_fixas_a_pagar": Decimal("0"),
                "estornos_reembolsos_a_pagar": Decimal("0"),
                "total_a_receber": Decimal("0"),
                "total_a_pagar": Decimal("0"),
                "a_receber_vencimento_periodo": Decimal("0"),
                "a_pagar_vencimento_periodo": Decimal("0"),
                "a_receber_em_atraso": Decimal("0"),
                "a_pagar_em_atraso": Decimal("0"),
                "qtd_titulos_abertos_receber": 0,
                "qtd_titulos_abertos_pagar": 0,
                "qtd_titulos_atrasados_receber": 0,
                "qtd_titulos_atrasados_pagar": 0,
            }

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(
                "src.services.financeiro_service.obter_resumo_fluxo_caixa_db",
                _fake_fluxo_db,
            )
            dt_utc = datetime(2026, 11, 30, 1, 30, 0, tzinfo=UTC)
            resumo = obter_resumo_fluxo_caixa(dt_utc, dt_utc, conn=MagicMock())

        assert resumo["data_inicio"] == date(2026, 11, 29)
        assert resumo["data_fim"] == date(2026, 11, 29)
        assert capturado["inicio_ts"] == datetime(2026, 11, 29, 0, 0, 0, tzinfo=TZ_RECIFE)
        assert capturado["fim_exclusivo_ts"] == datetime(2026, 11, 30, 0, 0, 0, tzinfo=TZ_RECIFE)

    def test_data_fim_maxima_nao_causa_overflow_e_wrappers_manuais_validam_entrada(self):
        set_clock_provider(lambda: datetime(2026, 11, 29, 12, 0, 0, tzinfo=TZ_RECIFE))
        capturado_fluxo = {}
        capturado_extrato = {}

        def _fake_fluxo_db(conn, *, data_inicio, data_fim, inicio_ts, fim_exclusivo_ts):
            capturado_fluxo["data_fim"] = data_fim
            capturado_fluxo["fim_exclusivo_ts"] = fim_exclusivo_ts
            return {
                "honorarios_recebidos": Decimal("0"),
                "repasse_dua_entradas": Decimal("0"),
                "repasse_dua_saidas": Decimal("0"),
                "compras_insumos_pagas": Decimal("0"),
                "despesas_fixas_pagas": Decimal("0"),
                "estornos_reembolsos_pagos": Decimal("0"),
                "total_receitas_realizadas": Decimal("0"),
                "total_despesas_realizadas": Decimal("0"),
                "honorarios_a_receber": Decimal("0"),
                "repasse_dua_a_receber": Decimal("0"),
                "repasse_dua_a_pagar": Decimal("0"),
                "compras_insumos_a_pagar": Decimal("0"),
                "despesas_fixas_a_pagar": Decimal("0"),
                "estornos_reembolsos_a_pagar": Decimal("0"),
                "total_a_receber": Decimal("0"),
                "total_a_pagar": Decimal("0"),
                "a_receber_vencimento_periodo": Decimal("0"),
                "a_pagar_vencimento_periodo": Decimal("0"),
                "a_receber_em_atraso": Decimal("0"),
                "a_pagar_em_atraso": Decimal("0"),
                "qtd_titulos_abertos_receber": 0,
                "qtd_titulos_abertos_pagar": 0,
                "qtd_titulos_atrasados_receber": 0,
                "qtd_titulos_atrasados_pagar": 0,
            }

        def _fake_extrato_db(conn, *, inicio_ts, fim_exclusivo_ts, tipo):
            capturado_extrato["inicio_ts"] = inicio_ts
            capturado_extrato["fim_exclusivo_ts"] = fim_exclusivo_ts
            return []

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(
                "src.services.financeiro_service.obter_resumo_fluxo_caixa_db",
                _fake_fluxo_db,
            )
            mp.setattr(
                "src.services.financeiro_service.listar_extrato_baixas_db",
                _fake_extrato_db,
            )
            resumo = obter_resumo_fluxo_caixa(date(2026, 11, 29), date.max, conn=MagicMock())
            extrato = listar_extrato_baixas(
                date(2026, 11, 29),
                date.max,
                conn=MagicMock(),
            )

        assert extrato == []
        assert resumo["data_fim"] == date.max
        assert capturado_fluxo["data_fim"] == date.max
        assert capturado_fluxo["fim_exclusivo_ts"] is None
        assert capturado_extrato["fim_exclusivo_ts"] is None

        fake_conn = MagicMock()
        agora_recife = datetime(2026, 11, 29, 12, 0, 0, tzinfo=TZ_RECIFE)
        with pytest.raises(RegraNegocioError, match="incompatível"):
            criar_titulo_manual(
                tipo="RECEITA",
                natureza="DESPESA_FIXA_OPERACIONAL",
                descricao="Despesa inválida",
                valor_original=Decimal("100.00"),
                data_vencimento=date(2026, 12, 5),
                usuario_id=uuid4(),
                ocorrido_em=agora_recife,
                conn=fake_conn,
            )
        with pytest.raises(RegraNegocioError, match="título"):
            cancelar_titulo_manual_sem_baixa(
                titulo_id="invalido",
                usuario_id=uuid4(),
                ocorrido_em=agora_recife,
                motivo="Cancelamento",
                conn=fake_conn,
            )
        with pytest.raises(RegraNegocioError, match="Motivo"):
            cancelar_titulo_manual_sem_baixa(
                titulo_id=uuid4(),
                usuario_id=uuid4(),
                ocorrido_em=agora_recife,
                motivo="   ",
                conn=fake_conn,
            )
        with pytest.raises(RetroatividadeInvalidaError, match="fuso horário"):
            cancelar_titulo_manual_sem_baixa(
                titulo_id=uuid4(),
                usuario_id=uuid4(),
                ocorrido_em=datetime(2026, 11, 29, 12, 0),
                motivo="Sem tz",
                conn=fake_conn,
            )
        assert not fake_conn.cursor.called
