from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from src.core.clock import TZ_RECIFE
from src.core.exceptions import RegraNegocioError, RetroatividadeInvalidaError
from src.domain.enums import FormaPagamento, TipoMovimentacaoEstoque
from src.services.compras_service import cancelar_compra, confirmar_compra, criar_compra_aberta
from src.services.estoque_service import registrar_ajuste_inventario, registrar_consumo_interno


class TestComprasUnitValidacoes:
    def test_compra_avulsa_e_fornecedor_regras_exclusao_mutua(self):
        agora_dt = datetime(2026, 11, 25, 10, 0, 0, tzinfo=TZ_RECIFE)
        itens = [
            {
                "insumo_id": uuid4(),
                "quantidade": Decimal("1.00"),
                "custo_unitario": Decimal("2.00"),
            }
        ]

        with pytest.raises(RegraNegocioError):
            criar_compra_aberta(
                compra_avulsa=True,
                fornecedor_id=uuid4(),
                local_compra_avulsa="Loja",
                data_vencimento=date(2026, 12, 1),
                itens=itens,
                usuario_id=uuid4(),
                ocorrido_em=agora_dt,
            )

        with pytest.raises(RegraNegocioError):
            criar_compra_aberta(
                compra_avulsa=True,
                fornecedor_id=None,
                local_compra_avulsa="   ",
                data_vencimento=date(2026, 12, 1),
                itens=itens,
                usuario_id=uuid4(),
                ocorrido_em=agora_dt,
            )

        with pytest.raises(RegraNegocioError):
            criar_compra_aberta(
                compra_avulsa=False,
                fornecedor_id=None,
                local_compra_avulsa=None,
                data_vencimento=date(2026, 12, 1),
                itens=itens,
                usuario_id=uuid4(),
                ocorrido_em=agora_dt,
            )

        with pytest.raises(RegraNegocioError):
            criar_compra_aberta(
                compra_avulsa=False,
                fornecedor_id=uuid4(),
                local_compra_avulsa="Loja indevida",
                data_vencimento=date(2026, 12, 1),
                itens=itens,
                usuario_id=uuid4(),
                ocorrido_em=agora_dt,
            )

    def test_compra_a_vista_exige_forma_pagamento_e_itens_validos(self):
        agora_dt = datetime(2026, 11, 25, 10, 0, 0, tzinfo=TZ_RECIFE)
        insumo_id = uuid4()

        with pytest.raises(RegraNegocioError, match="forma de pagamento"):
            criar_compra_aberta(
                compra_avulsa=True,
                local_compra_avulsa="Papelaria",
                pago_a_vista=True,
                forma_pagamento=None,
                data_vencimento=date(2026, 12, 1),
                itens=[{"insumo_id": insumo_id, "quantidade": 1, "custo_unitario": 5}],
                usuario_id=uuid4(),
                ocorrido_em=agora_dt,
            )

        with pytest.raises(RegraNegocioError, match="ao menos um item"):
            criar_compra_aberta(
                compra_avulsa=True,
                local_compra_avulsa="Papelaria",
                pago_a_vista=False,
                data_vencimento=date(2026, 12, 1),
                itens=[],
                usuario_id=uuid4(),
                ocorrido_em=agora_dt,
            )

        with pytest.raises(RegraNegocioError, match="duplicado"):
            criar_compra_aberta(
                compra_avulsa=True,
                local_compra_avulsa="Papelaria",
                pago_a_vista=True,
                forma_pagamento=FormaPagamento.PIX,
                data_vencimento=date(2026, 12, 1),
                itens=[
                    {"insumo_id": insumo_id, "quantidade": 1, "custo_unitario": 5},
                    {"insumo_id": insumo_id, "quantidade": 2, "custo_unitario": 5},
                ],
                usuario_id=uuid4(),
                ocorrido_em=agora_dt,
            )

    def test_ocorrido_em_sem_timezone_e_motivo_obrigatorio(self):
        ingenuo = datetime(2026, 11, 25, 10, 0, 0)
        itens = [{"insumo_id": uuid4(), "quantidade": 1, "custo_unitario": 5}]

        with pytest.raises(RetroatividadeInvalidaError):
            criar_compra_aberta(
                compra_avulsa=True,
                local_compra_avulsa="Loja",
                data_vencimento=date(2026, 12, 1),
                itens=itens,
                usuario_id=uuid4(),
                ocorrido_em=ingenuo,
            )

        with pytest.raises(RetroatividadeInvalidaError):
            confirmar_compra(compra_id=uuid4(), usuario_id=uuid4(), ocorrido_em=ingenuo)

        with pytest.raises(RegraNegocioError, match="Motivo"):
            cancelar_compra(
                compra_id=uuid4(),
                usuario_id=uuid4(),
                ocorrido_em=datetime(2026, 11, 25, 10, 0, 0, tzinfo=TZ_RECIFE),
                motivo="   ",
            )


class TestEstoqueUnitValidacoes:
    def test_consumo_e_ajuste_validam_quantidade_tipo_motivo_e_fuso(self):
        agora_dt = datetime(2026, 11, 25, 10, 0, 0, tzinfo=TZ_RECIFE)
        ingenuo = datetime(2026, 11, 25, 10, 0, 0)

        with pytest.raises(RegraNegocioError):
            registrar_consumo_interno(
                insumo_id=uuid4(),
                quantidade=Decimal("0.00"),
                usuario_id=uuid4(),
                ocorrido_em=agora_dt,
            )

        with pytest.raises(RetroatividadeInvalidaError):
            registrar_consumo_interno(
                insumo_id=uuid4(),
                quantidade=Decimal("1.00"),
                usuario_id=uuid4(),
                ocorrido_em=ingenuo,
            )

        with pytest.raises(RegraNegocioError, match="Tipo de ajuste"):
            registrar_ajuste_inventario(
                insumo_id=uuid4(),
                tipo_ajuste=TipoMovimentacaoEstoque.ENTRADA_COMPRA,
                quantidade=Decimal("1.00"),
                motivo="Inválido",
                usuario_id=uuid4(),
                ocorrido_em=agora_dt,
            )

        with pytest.raises(RegraNegocioError, match="Motivo"):
            registrar_ajuste_inventario(
                insumo_id=uuid4(),
                tipo_ajuste=TipoMovimentacaoEstoque.AJUSTE_ENTRADA,
                quantidade=Decimal("1.00"),
                motivo="   ",
                usuario_id=uuid4(),
                ocorrido_em=agora_dt,
            )
