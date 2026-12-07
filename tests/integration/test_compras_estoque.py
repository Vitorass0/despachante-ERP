from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from src.core.clock import TZ_RECIFE, reset_clock_provider, set_clock_provider
from src.core.exceptions import (
    EntidadeNaoEncontradaError,
    EstoqueInsuficienteError,
    PermissaoNegadaError,
    RegraNegocioError,
    RetroatividadeInvalidaError,
)
from src.domain.enums import (
    FormaPagamento,
    NaturezaTitulo,
    OrigemEstoque,
    OrigemTitulo,
    SituacaoTitulo,
    StatusCompra,
    TipoMovimentacaoEstoque,
    TipoTitulo,
)
from src.services.cadastros_service import (
    alterar_status_fornecedor,
    alterar_status_insumo,
    criar_fornecedor,
    criar_insumo,
    obter_insumo,
)
from src.services.compras_service import (
    cancelar_compra,
    confirmar_compra,
    criar_compra_aberta,
    listar_compras,
    obter_compra,
    registrar_e_confirmar_compra,
)
from src.services.estoque_service import (
    listar_extrato_estoque,
    listar_posicao_estoque,
    registrar_ajuste_inventario,
    registrar_consumo_interno,
)
from src.services.financeiro_service import listar_titulos, registrar_baixa


@pytest.fixture(autouse=True)
def _restaurar_relogio():
    yield
    reset_clock_provider()


def _inserir_usuario(conn, *, perfil: str = "ADMIN", ativo: bool = True) -> dict:
    email = f"ce.{perfil.lower()}.{uuid4().hex[:8]}@ufape.edu.br"
    return conn.execute(
        """
        INSERT INTO usuarios (email, nome, perfil, ativo)
        VALUES (%s, %s, %s, %s)
        RETURNING id, email, nome, perfil, ativo
        """,
        (email, f"Usuário CE {perfil}", perfil, ativo),
    ).fetchone()


def _criar_insumo_teste(
    conn,
    usuario_id,
    *,
    nome: str | None = None,
    estoque_minimo: Decimal = Decimal("5.00"),
    localizacao: str = "Armário 1 - Prateleira A",
) -> dict:
    insumo_id = criar_insumo(
        nome=nome or f"Insumo {uuid4().hex[:8]}",
        categoria="Papelaria",
        unidade_medida="un",
        localizacao=localizacao,
        estoque_minimo=estoque_minimo,
        usuario_id=usuario_id,
        conn=conn,
    )
    return obter_insumo(insumo_id, conn=conn)


def _criar_fornecedor_teste(conn, usuario_id, *, nome: str | None = None) -> dict:
    fornecedor_id = criar_fornecedor(
        nome_fantasia=nome or f"Fornecedor {uuid4().hex[:8]}",
        cnpj_cpf=None,
        telefone="8133330000",
        categoria="Papelaria",
        usuario_id=usuario_id,
        conn=conn,
    )
    return {"id": fornecedor_id}


class TestComprasFluxoPrincipal:
    def test_compra_avulsa_confirmada_atualiza_estoque_custo_medio_e_gera_titulo(self, db_conn):
        t0 = datetime(2026, 11, 20, 9, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 21, 14, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t1)

        operador = _inserir_usuario(db_conn, perfil="OPERADOR")
        insumo = _criar_insumo_teste(db_conn, operador["id"], estoque_minimo=Decimal("15.00"))

        # Primeira compra avulsa: 10 un a R$ 2,0000
        compra1_id = criar_compra_aberta(
            compra_avulsa=True,
            fornecedor_id=None,
            local_compra_avulsa="  Papelaria do Centro  ",
            numero_documento="  NF-101 ",
            pago_a_vista=False,
            forma_pagamento=None,
            data_vencimento=date(2026, 11, 30),
            itens=[
                {
                    "insumo_id": insumo["id"],
                    "quantidade": Decimal("10.00"),
                    "custo_unitario": Decimal("2.0000"),
                }
            ],
            usuario_id=operador["id"],
            ocorrido_em=t0,
            observacao="Compra emergencial",
            conn=db_conn,
        )

        aberta = obter_compra(compra1_id, conn=db_conn)
        assert aberta["status"] == StatusCompra.ABERTA
        assert aberta["compra_avulsa"] is True
        assert aberta["local_compra_avulsa"] == "Papelaria do Centro"
        assert aberta["numero_documento"] == "NF-101"

        # Estoque e financeiro ainda não alterados enquanto ABERTA
        assert obter_insumo(insumo["id"], conn=db_conn)["saldo_atual"] == Decimal("0.00")
        assert (
            listar_titulos(origem_tipo=OrigemTitulo.COMPRA, origem_id=compra1_id, conn=db_conn)
            == []
        )

        confirmar_compra(
            compra_id=compra1_id,
            usuario_id=operador["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )

        apos_c1 = obter_insumo(insumo["id"], conn=db_conn)
        assert apos_c1["saldo_atual"] == Decimal("10.00")
        assert apos_c1["custo_medio_atual"] == Decimal("2.0000")

        # Segunda compra avulsa: 10 un a R$ 4,0000 -> média ponderada deve ser R$ 3,0000
        compra2_id = registrar_e_confirmar_compra(
            compra_avulsa=True,
            fornecedor_id=None,
            local_compra_avulsa="Kalunga Recife",
            numero_documento="NFC-202",
            pago_a_vista=False,
            forma_pagamento=None,
            data_vencimento=date(2026, 12, 5),
            itens=[
                {
                    "insumo_id": insumo["id"],
                    "quantidade": Decimal("10.00"),
                    "custo_unitario": Decimal("4.0000"),
                }
            ],
            usuario_id=operador["id"],
            ocorrido_em=t1,
            conn=db_conn,
        )

        apos_c2 = obter_insumo(insumo["id"], conn=db_conn)
        assert apos_c2["saldo_atual"] == Decimal("20.00")
        assert apos_c2["custo_medio_atual"] == Decimal("3.0000")

        compra2 = obter_compra(compra2_id, conn=db_conn)
        assert compra2["status"] == StatusCompra.CONFIRMADA
        assert compra2["valor_total"] == Decimal("40.00")
        assert compra2["confirmado_em"] == t1

        # Verifica ledger de movimentações
        extrato = listar_extrato_estoque(insumo_id=insumo["id"], conn=db_conn)
        assert len(extrato) == 2
        assert extrato[0]["tipo"] == TipoMovimentacaoEstoque.ENTRADA_COMPRA
        assert extrato[0]["origem_tipo"] == OrigemEstoque.COMPRA
        assert extrato[0]["origem_id"] == compra1_id
        assert extrato[0]["saldo_anterior"] == Decimal("0.00")
        assert extrato[0]["saldo_posterior"] == Decimal("10.00")
        assert extrato[0]["custo_unitario_momento"] == Decimal("2.0000")

        assert extrato[1]["tipo"] == TipoMovimentacaoEstoque.ENTRADA_COMPRA
        assert extrato[1]["origem_id"] == compra2_id
        assert extrato[1]["saldo_anterior"] == Decimal("10.00")
        assert extrato[1]["saldo_posterior"] == Decimal("20.00")
        assert extrato[1]["custo_unitario_momento"] == Decimal("4.0000")

        # Verifica títulos financeiros gerados
        titulos_c1 = listar_titulos(
            origem_tipo=OrigemTitulo.COMPRA, origem_id=compra1_id, conn=db_conn
        )
        assert len(titulos_c1) == 1
        assert titulos_c1[0]["tipo"] == TipoTitulo.DESPESA
        assert titulos_c1[0]["natureza"] == NaturezaTitulo.COMPRA_INSUMO
        assert titulos_c1[0]["valor_original"] == Decimal("20.00")
        assert titulos_c1[0]["situacao"] == SituacaoTitulo.ABERTO

        titulos_c2 = listar_titulos(
            origem_tipo=OrigemTitulo.COMPRA, origem_id=compra2_id, conn=db_conn
        )
        assert len(titulos_c2) == 1
        assert titulos_c2[0]["valor_original"] == Decimal("40.00")
        assert titulos_c2[0]["situacao"] == SituacaoTitulo.ABERTO

    def test_compra_paga_a_vista_nasce_com_titulo_pago_em_vw_titulos_status(self, db_conn):
        t0 = datetime(2026, 11, 25, 11, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t0)

        operador = _inserir_usuario(db_conn, perfil="OPERADOR")
        fornecedor = _criar_fornecedor_teste(db_conn, operador["id"], nome="Fornecedor Alfa")
        insumo = _criar_insumo_teste(db_conn, operador["id"])

        compra_id = criar_compra_aberta(
            compra_avulsa=False,
            fornecedor_id=fornecedor["id"],
            local_compra_avulsa=None,
            numero_documento="NF-900",
            pago_a_vista=True,
            forma_pagamento=FormaPagamento.PIX,
            data_vencimento=date(2026, 11, 25),
            itens=[
                {
                    "insumo_id": insumo["id"],
                    "quantidade": Decimal("5.00"),
                    "custo_unitario": Decimal("12.3450"),
                }
            ],
            usuario_id=operador["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )
        confirmar_compra(
            compra_id=compra_id,
            usuario_id=operador["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )

        # ROUND(5 * 12.3450, 2) = 61.73
        compra = obter_compra(compra_id, conn=db_conn)
        assert compra["valor_total"] == Decimal("61.73")

        titulos = listar_titulos(
            origem_tipo=OrigemTitulo.COMPRA, origem_id=compra_id, conn=db_conn
        )
        assert len(titulos) == 1
        assert titulos[0]["situacao"] == SituacaoTitulo.PAGO
        assert titulos[0]["total_pago"] == Decimal("61.73")
        assert titulos[0]["saldo_aberto"] == Decimal("0.00")

    def test_duplo_clique_em_confirmar_compra_rejeita_sem_duplicar_estoque_nem_titulo(
        self, db_conn
    ):
        t0 = datetime(2026, 11, 25, 10, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t0)

        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        insumo = _criar_insumo_teste(db_conn, admin["id"])

        compra_id = criar_compra_aberta(
            compra_avulsa=True,
            fornecedor_id=None,
            local_compra_avulsa="Banca do Recife",
            numero_documento=None,
            pago_a_vista=False,
            forma_pagamento=None,
            data_vencimento=date(2026, 12, 1),
            itens=[
                {
                    "insumo_id": insumo["id"],
                    "quantidade": Decimal("3.00"),
                    "custo_unitario": Decimal("5.0000"),
                }
            ],
            usuario_id=admin["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )

        confirmar_compra(
            compra_id=compra_id, usuario_id=admin["id"], ocorrido_em=t0, conn=db_conn
        )

        with pytest.raises(RegraNegocioError, match="ABERTA|confirmada|status"):
            confirmar_compra(
                compra_id=compra_id, usuario_id=admin["id"], ocorrido_em=t0, conn=db_conn
            )

        assert obter_insumo(insumo["id"], conn=db_conn)["saldo_atual"] == Decimal("3.00")
        assert len(listar_extrato_estoque(insumo_id=insumo["id"], conn=db_conn)) == 1
        assert (
            len(
                listar_titulos(
                    origem_tipo=OrigemTitulo.COMPRA, origem_id=compra_id, conn=db_conn
                )
            )
            == 1
        )

    def test_confirmar_compra_retroativa_anterior_a_movimentacao_faz_rollback_total(
        self, db_conn
    ):
        t_antigo = datetime(2026, 11, 10, 9, 0, 0, tzinfo=TZ_RECIFE)
        t_medio = datetime(2026, 11, 15, 12, 0, 0, tzinfo=TZ_RECIFE)
        t_atual = datetime(2026, 11, 20, 15, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t_atual)

        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        insumo_ok = _criar_insumo_teste(db_conn, admin["id"], nome="Insumo OK")
        insumo_travado = _criar_insumo_teste(db_conn, admin["id"], nome="Insumo Travado")

        # Cria movimentação em t_atual apenas no insumo_travado
        registrar_ajuste_inventario(
            insumo_id=insumo_travado["id"],
            tipo_ajuste=TipoMovimentacaoEstoque.AJUSTE_ENTRADA,
            quantidade=Decimal("2.00"),
            motivo="Saldo inicial inventário",
            usuario_id=admin["id"],
            ocorrido_em=t_atual,
            conn=db_conn,
        )

        # Cria compra aberta em t_antigo envolvendo os dois insumos
        compra_id = criar_compra_aberta(
            compra_avulsa=True,
            fornecedor_id=None,
            local_compra_avulsa="Comércio Local",
            numero_documento="001",
            pago_a_vista=False,
            forma_pagamento=None,
            data_vencimento=date(2026, 11, 30),
            itens=[
                {
                    "insumo_id": insumo_ok["id"],
                    "quantidade": Decimal("5.00"),
                    "custo_unitario": Decimal("3.0000"),
                },
                {
                    "insumo_id": insumo_travado["id"],
                    "quantidade": Decimal("4.00"),
                    "custo_unitario": Decimal("6.0000"),
                },
            ],
            usuario_id=admin["id"],
            ocorrido_em=t_antigo,
            conn=db_conn,
        )

        # Confirmar em t_medio (< t_atual do insumo_travado) deve falhar e fazer rollback completo
        with pytest.raises(RetroatividadeInvalidaError):
            confirmar_compra(
                compra_id=compra_id,
                usuario_id=admin["id"],
                ocorrido_em=t_medio,
                conn=db_conn,
            )

        compra = obter_compra(compra_id, conn=db_conn)
        assert compra["status"] == StatusCompra.ABERTA
        assert compra["confirmado_em"] is None
        assert obter_insumo(insumo_ok["id"], conn=db_conn)["saldo_atual"] == Decimal("0.00")
        assert obter_insumo(insumo_travado["id"], conn=db_conn)["saldo_atual"] == Decimal("2.00")
        assert listar_extrato_estoque(insumo_id=insumo_ok["id"], conn=db_conn) == []
        assert (
            listar_titulos(origem_tipo=OrigemTitulo.COMPRA, origem_id=compra_id, conn=db_conn)
            == []
        )

    def test_custo_medio_ponderado_precisao_4_casas(self, db_conn):
        t0 = datetime(2026, 11, 20, 9, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 21, 9, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t1)

        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        insumo = _criar_insumo_teste(db_conn, admin["id"])

        # 3 un a R$ 1,0000
        registrar_e_confirmar_compra(
            compra_avulsa=True,
            local_compra_avulsa="Loja A",
            data_vencimento=date(2026, 12, 1),
            itens=[
                {
                    "insumo_id": insumo["id"],
                    "quantidade": Decimal("3.00"),
                    "custo_unitario": Decimal("1.0000"),
                }
            ],
            usuario_id=admin["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )
        # + 6 un a R$ 2,0000 -> (3*1 + 6*2) / 9 = 15/9 = 1.6667
        registrar_e_confirmar_compra(
            compra_avulsa=True,
            local_compra_avulsa="Loja B",
            data_vencimento=date(2026, 12, 1),
            itens=[
                {
                    "insumo_id": insumo["id"],
                    "quantidade": Decimal("6.00"),
                    "custo_unitario": Decimal("2.0000"),
                }
            ],
            usuario_id=admin["id"],
            ocorrido_em=t1,
            conn=db_conn,
        )

        atualizado = obter_insumo(insumo["id"], conn=db_conn)
        assert atualizado["saldo_atual"] == Decimal("9.00")
        assert atualizado["custo_medio_atual"] == Decimal("1.6667")


class TestCancelamentoCompras:
    def test_cancelar_compra_confirmada_admin_gera_estorno_e_cancela_titulo(self, db_conn):
        t0 = datetime(2026, 11, 20, 10, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 21, 10, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t1)

        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        operador = _inserir_usuario(db_conn, perfil="OPERADOR")
        insumo = _criar_insumo_teste(db_conn, admin["id"])

        compra_id = registrar_e_confirmar_compra(
            compra_avulsa=True,
            local_compra_avulsa="Papelaria Recife",
            numero_documento="NF-555",
            pago_a_vista=False,
            data_vencimento=date(2026, 12, 10),
            itens=[
                {
                    "insumo_id": insumo["id"],
                    "quantidade": Decimal("8.00"),
                    "custo_unitario": Decimal("5.5000"),
                }
            ],
            usuario_id=operador["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )

        # OPERADOR não pode cancelar compra confirmada
        with pytest.raises(PermissaoNegadaError):
            cancelar_compra(
                compra_id=compra_id,
                usuario_id=operador["id"],
                ocorrido_em=t1,
                motivo="Erro de lançamento",
                conn=db_conn,
            )

        # ADMIN cancela normalmente quando sem baixa e com saldo suficiente
        cancelar_compra(
            compra_id=compra_id,
            usuario_id=admin["id"],
            ocorrido_em=t1,
            motivo="Compra lançada em duplicidade",
            conn=db_conn,
        )

        compra = obter_compra(compra_id, conn=db_conn)
        assert compra["status"] == StatusCompra.CANCELADA
        assert compra["cancelado_em"] == t1
        assert compra["cancelado_por"] == admin["id"]

        insumo_pos = obter_insumo(insumo["id"], conn=db_conn)
        assert insumo_pos["saldo_atual"] == Decimal("0.00")
        # Simplificação documentada: custo_medio_atual não é recalculado no estorno
        assert insumo_pos["custo_medio_atual"] == Decimal("5.5000")

        extrato = listar_extrato_estoque(insumo_id=insumo["id"], conn=db_conn)
        assert [m["tipo"] for m in extrato] == [
            TipoMovimentacaoEstoque.ENTRADA_COMPRA,
            TipoMovimentacaoEstoque.ESTORNO_COMPRA,
        ]
        assert extrato[1]["saldo_anterior"] == Decimal("8.00")
        assert extrato[1]["saldo_posterior"] == Decimal("0.00")
        assert extrato[1]["origem_id"] == compra_id

        titulos = listar_titulos(
            origem_tipo=OrigemTitulo.COMPRA, origem_id=compra_id, conn=db_conn
        )
        assert len(titulos) == 1
        assert titulos[0]["situacao"] == SituacaoTitulo.CANCELADO
        assert titulos[0]["motivo_cancelamento"] == "Compra lançada em duplicidade"

    def test_cancelar_compra_confirmada_bloqueado_se_saldo_consumido_ou_titulo_pago(self, db_conn):
        t0 = datetime(2026, 11, 20, 10, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 21, 10, 0, 0, tzinfo=TZ_RECIFE)
        t2 = datetime(2026, 11, 22, 10, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t2)

        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        insumo = _criar_insumo_teste(db_conn, admin["id"])

        # Compra 1: saldo consumido abaixo da quantidade comprada
        compra1_id = registrar_e_confirmar_compra(
            compra_avulsa=True,
            local_compra_avulsa="Loja 1",
            pago_a_vista=False,
            data_vencimento=date(2026, 12, 1),
            itens=[
                {
                    "insumo_id": insumo["id"],
                    "quantidade": Decimal("10.00"),
                    "custo_unitario": Decimal("2.0000"),
                }
            ],
            usuario_id=admin["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )
        registrar_consumo_interno(
            insumo_id=insumo["id"],
            quantidade=Decimal("3.00"),
            usuario_id=admin["id"],
            ocorrido_em=t1,
            motivo="Consumo escritório",
            conn=db_conn,
        )

        with pytest.raises(EstoqueInsuficienteError):
            cancelar_compra(
                compra_id=compra1_id,
                usuario_id=admin["id"],
                ocorrido_em=t2,
                motivo="Tentativa estorno sem saldo",
                conn=db_conn,
            )
        assert obter_compra(compra1_id, conn=db_conn)["status"] == StatusCompra.CONFIRMADA

        # Compra 2: título já possui baixa financeira parcial
        insumo2 = _criar_insumo_teste(db_conn, admin["id"])
        compra2_id = registrar_e_confirmar_compra(
            compra_avulsa=True,
            local_compra_avulsa="Loja 2",
            pago_a_vista=False,
            data_vencimento=date(2026, 12, 1),
            itens=[
                {
                    "insumo_id": insumo2["id"],
                    "quantidade": Decimal("10.00"),
                    "custo_unitario": Decimal("5.0000"),
                }
            ],
            usuario_id=admin["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )
        titulo2 = listar_titulos(
            origem_tipo=OrigemTitulo.COMPRA, origem_id=compra2_id, conn=db_conn
        )[0]
        registrar_baixa(
            titulo_id=titulo2["id"],
            valor_pago=Decimal("10.00"),
            forma_pagamento=FormaPagamento.DINHEIRO,
            usuario_id=admin["id"],
            ocorrido_em=t1,
            conn=db_conn,
        )

        with pytest.raises(RegraNegocioError, match="baixa|à vista|pago"):
            cancelar_compra(
                compra_id=compra2_id,
                usuario_id=admin["id"],
                ocorrido_em=t2,
                motivo="Tentativa com baixa",
                conn=db_conn,
            )
        assert obter_compra(compra2_id, conn=db_conn)["status"] == StatusCompra.CONFIRMADA
        assert obter_insumo(insumo2["id"], conn=db_conn)["saldo_atual"] == Decimal("10.00")

        # Compra 3: paga à vista também não pode ser cancelada
        insumo3 = _criar_insumo_teste(db_conn, admin["id"])
        compra3_id = registrar_e_confirmar_compra(
            compra_avulsa=True,
            local_compra_avulsa="Loja 3",
            pago_a_vista=True,
            forma_pagamento=FormaPagamento.PIX,
            data_vencimento=date(2026, 11, 20),
            itens=[
                {
                    "insumo_id": insumo3["id"],
                    "quantidade": Decimal("5.00"),
                    "custo_unitario": Decimal("10.0000"),
                }
            ],
            usuario_id=admin["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )
        with pytest.raises(RegraNegocioError):
            cancelar_compra(
                compra_id=compra3_id,
                usuario_id=admin["id"],
                ocorrido_em=t2,
                motivo="Tentativa à vista",
                conn=db_conn,
            )

    def test_operador_pode_cancelar_compra_aberta(self, db_conn):
        t0 = datetime(2026, 11, 25, 9, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 25, 10, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t1)

        operador = _inserir_usuario(db_conn, perfil="OPERADOR")
        insumo = _criar_insumo_teste(db_conn, operador["id"])

        compra_id = criar_compra_aberta(
            compra_avulsa=True,
            local_compra_avulsa="Loja Aberta",
            data_vencimento=date(2026, 12, 1),
            itens=[
                {
                    "insumo_id": insumo["id"],
                    "quantidade": Decimal("2.00"),
                    "custo_unitario": Decimal("10.0000"),
                }
            ],
            usuario_id=operador["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )

        cancelar_compra(
            compra_id=compra_id,
            usuario_id=operador["id"],
            ocorrido_em=t1,
            motivo="Fornecedor sem estoque",
            conn=db_conn,
        )

        compra = obter_compra(compra_id, conn=db_conn)
        assert compra["status"] == StatusCompra.CANCELADA
        assert compra["cancelado_por"] == operador["id"]
        assert listar_extrato_estoque(insumo_id=insumo["id"], conn=db_conn) == []


class TestEstoqueConsumoAjusteERegras:
    def test_operador_nao_pode_registrar_ajuste_inventario(self, db_conn):
        t0 = datetime(2026, 11, 25, 10, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t0)

        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        operador = _inserir_usuario(db_conn, perfil="OPERADOR")
        insumo = _criar_insumo_teste(db_conn, admin["id"])

        with pytest.raises(PermissaoNegadaError):
            registrar_ajuste_inventario(
                insumo_id=insumo["id"],
                tipo_ajuste=TipoMovimentacaoEstoque.AJUSTE_ENTRADA,
                quantidade=Decimal("5.00"),
                motivo="Contagem física",
                usuario_id=operador["id"],
                ocorrido_em=t0,
                conn=db_conn,
            )

    def test_consumo_interno_e_ajuste_inventario_admin_com_estoque_critico(self, db_conn):
        t0 = datetime(2026, 11, 20, 9, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 21, 10, 0, 0, tzinfo=TZ_RECIFE)
        t2 = datetime(2026, 11, 22, 11, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t2)

        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        operador = _inserir_usuario(db_conn, perfil="OPERADOR")
        insumo_critico = _criar_insumo_teste(
            db_conn,
            admin["id"],
            nome="Toner Impressora Teste",
            estoque_minimo=Decimal("3.00"),
            localizacao="Armário 2 - Prateleira B",
        )
        insumo_normal = _criar_insumo_teste(
            db_conn,
            admin["id"],
            nome="Pasta Suspensa Teste",
            estoque_minimo=Decimal("2.00"),
        )

        # Entrada inicial nos dois insumos
        registrar_e_confirmar_compra(
            compra_avulsa=True,
            local_compra_avulsa="Loja TI",
            data_vencimento=date(2026, 12, 1),
            itens=[
                {
                    "insumo_id": insumo_critico["id"],
                    "quantidade": Decimal("5.00"),
                    "custo_unitario": Decimal("100.0000"),
                },
                {
                    "insumo_id": insumo_normal["id"],
                    "quantidade": Decimal("10.00"),
                    "custo_unitario": Decimal("4.0000"),
                },
            ],
            usuario_id=admin["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )

        # Operador registra consumo interno de 3 toners -> saldo cai para 2 (<= mínimo 3)
        mov_consumo = registrar_consumo_interno(
            insumo_id=insumo_critico["id"],
            quantidade=Decimal("3.00"),
            usuario_id=operador["id"],
            ocorrido_em=t1,
            motivo="Troca de toner impressora balcão",
            conn=db_conn,
        )
        assert mov_consumo is not None

        # Admin registra ajuste de saída de 1 pasta -> saldo cai para 9 (> mínimo 2)
        mov_ajuste = registrar_ajuste_inventario(
            insumo_id=insumo_normal["id"],
            tipo_ajuste=TipoMovimentacaoEstoque.AJUSTE_SAIDA,
            quantidade=Decimal("1.00"),
            motivo="Pasta danificada por umidade",
            usuario_id=admin["id"],
            ocorrido_em=t2,
            conn=db_conn,
        )
        assert mov_ajuste is not None

        # Consumo acima do saldo disponível falha
        with pytest.raises(EstoqueInsuficienteError):
            registrar_consumo_interno(
                insumo_id=insumo_critico["id"],
                quantidade=Decimal("3.00"),
                usuario_id=operador["id"],
                ocorrido_em=t2,
                conn=db_conn,
            )

        # Ajuste retroativo antes de t1 falha
        with pytest.raises(RetroatividadeInvalidaError):
            registrar_ajuste_inventario(
                insumo_id=insumo_critico["id"],
                tipo_ajuste=TipoMovimentacaoEstoque.AJUSTE_ENTRADA,
                quantidade=Decimal("1.00"),
                motivo="Retroativo indevido",
                usuario_id=admin["id"],
                ocorrido_em=t0,
                conn=db_conn,
            )

        posicao_criticos = listar_posicao_estoque(apenas_criticos=True, conn=db_conn)
        ids_criticos = {item["id"] for item in posicao_criticos}
        assert insumo_critico["id"] in ids_criticos
        assert insumo_normal["id"] not in ids_criticos

        item_critico = next(i for i in posicao_criticos if i["id"] == insumo_critico["id"])
        assert item_critico["localizacao"] == "Armário 2 - Prateleira B"
        assert item_critico["saldo_atual"] == Decimal("2.00")
        assert item_critico["estoque_critico"] is True

        extrato_critico = listar_extrato_estoque(insumo_id=insumo_critico["id"], conn=db_conn)
        assert [m["tipo"] for m in extrato_critico] == [
            TipoMovimentacaoEstoque.ENTRADA_COMPRA,
            TipoMovimentacaoEstoque.SAIDA_CONSUMO_INTERNO,
        ]
        assert extrato_critico[1]["custo_unitario_momento"] == Decimal("100.0000")
        assert extrato_critico[1]["origem_tipo"] == OrigemEstoque.MANUAL
        assert extrato_critico[1]["origem_id"] is None

    def test_validacoes_insumo_inativo_fornecedor_inativo_e_limites(self, db_conn):
        t_atual = datetime(2026, 11, 25, 12, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t_atual)

        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        operador = _inserir_usuario(db_conn, perfil="OPERADOR")
        insumo_ativo = _criar_insumo_teste(db_conn, admin["id"])
        insumo_inativo = _criar_insumo_teste(db_conn, admin["id"])
        alterar_status_insumo(insumo_inativo["id"], False, usuario_id=admin["id"], conn=db_conn)

        fornecedor_inativo = _criar_fornecedor_teste(db_conn, admin["id"])
        alterar_status_fornecedor(
            fornecedor_inativo["id"], False, usuario_id=admin["id"], conn=db_conn
        )

        # Insumo inativo bloqueado em nova compra
        with pytest.raises(RegraNegocioError, match="inativo"):
            criar_compra_aberta(
                compra_avulsa=True,
                local_compra_avulsa="Loja Teste",
                data_vencimento=date(2026, 12, 1),
                itens=[
                    {
                        "insumo_id": insumo_inativo["id"],
                        "quantidade": Decimal("1.00"),
                        "custo_unitario": Decimal("10.0000"),
                    }
                ],
                usuario_id=admin["id"],
                ocorrido_em=t_atual,
                conn=db_conn,
            )

        # Fornecedor inativo bloqueado em nova compra
        with pytest.raises(RegraNegocioError, match="inativo"):
            criar_compra_aberta(
                compra_avulsa=False,
                fornecedor_id=fornecedor_inativo["id"],
                data_vencimento=date(2026, 12, 1),
                itens=[
                    {
                        "insumo_id": insumo_ativo["id"],
                        "quantidade": Decimal("1.00"),
                        "custo_unitario": Decimal("10.0000"),
                    }
                ],
                usuario_id=admin["id"],
                ocorrido_em=t_atual,
                conn=db_conn,
            )

        # Compra com total zero criada aberta mas rejeitada ao confirmar
        compra_zero_id = criar_compra_aberta(
            compra_avulsa=True,
            local_compra_avulsa="Brinde",
            data_vencimento=date(2026, 12, 1),
            itens=[
                {
                    "insumo_id": insumo_ativo["id"],
                    "quantidade": Decimal("1.00"),
                    "custo_unitario": Decimal("0.0000"),
                }
            ],
            usuario_id=admin["id"],
            ocorrido_em=t_atual,
            conn=db_conn,
        )
        with pytest.raises(RegraNegocioError, match="maior que zero|total"):
            confirmar_compra(
                compra_id=compra_zero_id,
                usuario_id=admin["id"],
                ocorrido_em=t_atual,
                conn=db_conn,
            )

        # Operador não pode retroagir mais de 7 dias
        t_muito_antigo = t_atual - timedelta(days=8)
        with pytest.raises(RetroatividadeInvalidaError):
            criar_compra_aberta(
                compra_avulsa=True,
                local_compra_avulsa="Loja Antiga",
                data_vencimento=date(2026, 12, 1),
                itens=[
                    {
                        "insumo_id": insumo_ativo["id"],
                        "quantidade": Decimal("1.00"),
                        "custo_unitario": Decimal("10.0000"),
                    }
                ],
                usuario_id=operador["id"],
                ocorrido_em=t_muito_antigo,
                conn=db_conn,
            )

        # Listagem de compras retorna registros e filtros funcionam
        lista_avulsas = listar_compras(compra_avulsa=True, conn=db_conn)
        assert any(c["id"] == compra_zero_id for c in lista_avulsas)

        # Insumo inexistente lança EntidadeNaoEncontradaError
        with pytest.raises(EntidadeNaoEncontradaError):
            registrar_consumo_interno(
                insumo_id=uuid4(),
                quantidade=Decimal("1.00"),
                usuario_id=admin["id"],
                ocorrido_em=t_atual,
                conn=db_conn,
            )

        # Insumo inativado após compra aberta é bloqueado na confirmação
        insumo_futuro_inativo = _criar_insumo_teste(db_conn, admin["id"])
        compra_inativado_id = criar_compra_aberta(
            compra_avulsa=True,
            local_compra_avulsa="Loja Teste",
            data_vencimento=date(2026, 12, 1),
            itens=[
                {
                    "insumo_id": insumo_futuro_inativo["id"],
                    "quantidade": Decimal("2.00"),
                    "custo_unitario": Decimal("10.0000"),
                }
            ],
            usuario_id=admin["id"],
            ocorrido_em=t_atual,
            conn=db_conn,
        )
        alterar_status_insumo(
            insumo_futuro_inativo["id"], False, usuario_id=admin["id"], conn=db_conn
        )
        with pytest.raises(RegraNegocioError, match="inativo"):
            confirmar_compra(
                compra_id=compra_inativado_id,
                usuario_id=admin["id"],
                ocorrido_em=t_atual,
                conn=db_conn,
            )
        assert obter_compra(compra_inativado_id, conn=db_conn)["status"] == StatusCompra.ABERTA

    def test_consumo_interno_bloqueado_em_insumo_inativo_mas_ajuste_admin_permitido(
        self, db_conn
    ):
        t0 = datetime(2026, 11, 20, 9, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 21, 10, 0, 0, tzinfo=TZ_RECIFE)
        t2 = datetime(2026, 11, 22, 11, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t2)

        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        operador = _inserir_usuario(db_conn, perfil="OPERADOR")
        insumo = _criar_insumo_teste(db_conn, admin["id"], nome="Insumo Desativado Saldo")

        registrar_e_confirmar_compra(
            compra_avulsa=True,
            local_compra_avulsa="Kalunga",
            data_vencimento=date(2026, 12, 1),
            itens=[
                {
                    "insumo_id": insumo["id"],
                    "quantidade": Decimal("5.00"),
                    "custo_unitario": Decimal("10.0000"),
                }
            ],
            usuario_id=admin["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )

        alterar_status_insumo(insumo["id"], False, usuario_id=admin["id"], conn=db_conn)

        with pytest.raises(RegraNegocioError, match="inativo.*consumo interno"):
            registrar_consumo_interno(
                insumo_id=insumo["id"],
                quantidade=Decimal("1.00"),
                usuario_id=operador["id"],
                ocorrido_em=t1,
                motivo="Tentativa em inativo",
                conn=db_conn,
            )
        assert obter_insumo(insumo["id"], conn=db_conn)["saldo_atual"] == Decimal("5.00")

        # ADMIN continua podendo zerar saldo residual via ajuste de inventário
        registrar_ajuste_inventario(
            insumo_id=insumo["id"],
            tipo_ajuste=TipoMovimentacaoEstoque.AJUSTE_SAIDA,
            quantidade=Decimal("5.00"),
            motivo="Baixa de saldo residual após inativação",
            usuario_id=admin["id"],
            ocorrido_em=t2,
            conn=db_conn,
        )
        assert obter_insumo(insumo["id"], conn=db_conn)["saldo_atual"] == Decimal("0.00")
