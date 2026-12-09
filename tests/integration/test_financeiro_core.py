from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest

from src.core.clock import TZ_RECIFE, combinar_data_ui, reset_clock_provider, set_clock_provider
from src.core.database import get_pool
from src.core.exceptions import (
    EntidadeNaoEncontradaError,
    PermissaoNegadaError,
    RegraNegocioError,
    RetroatividadeInvalidaError,
)
from src.domain.enums import (
    FormaPagamento,
    NaturezaTitulo,
    OrigemTitulo,
    SituacaoTitulo,
    TipoTitulo,
)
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
from tests.conftest import _obter_dsn_teste


@pytest.fixture(autouse=True)
def _restaurar_relogio():
    yield
    reset_clock_provider()


def _inserir_usuario(conn, *, perfil: str = "ADMIN", ativo: bool = True) -> dict:
    email = f"fin.{perfil.lower()}.{uuid4().hex[:8]}@ufape.edu.br"
    return conn.execute(
        """
        INSERT INTO usuarios (email, nome, perfil, ativo)
        VALUES (%s, %s, %s, %s)
        RETURNING id, email, nome, perfil, ativo
        """,
        (email, f"Usuário Fin {perfil}", perfil, ativo),
    ).fetchone()


def _hoje_recife_banco(conn) -> date:
    row = conn.execute("SELECT (NOW() AT TIME ZONE 'America/Recife')::date AS hoje").fetchone()
    return row["hoje"]


class TestFinanceiroCoreCasosPrincipais:
    def test_baixas_parcial_e_total_atualizam_situacao_e_saldo_na_view(self, db_conn):
        t0 = datetime(2026, 11, 20, 9, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 20, 10, 0, 0, tzinfo=TZ_RECIFE)
        t2 = datetime(2026, 11, 21, 14, 30, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t2)

        operador = _inserir_usuario(db_conn, perfil="OPERADOR")
        venda_id = uuid4()

        titulo_id = criar_titulo(
            db_conn,
            tipo=TipoTitulo.RECEITA,
            natureza=NaturezaTitulo.HONORARIO_SERVICO,
            descricao="Honorários transferência veículo",
            valor_original=Decimal("100.00"),
            data_vencimento=date(2026, 11, 25),
            origem_tipo=OrigemTitulo.VENDA,
            origem_id=venda_id,
            usuario_id=operador["id"],
            ocorrido_em=t0,
        )

        titulo_inicial = obter_titulo(titulo_id, conn=db_conn)
        assert titulo_inicial["situacao"] == SituacaoTitulo.ABERTO
        assert titulo_inicial["total_pago"] == Decimal("0.00")
        assert titulo_inicial["saldo_aberto"] == Decimal("100.00")

        baixa1_id = registrar_baixa(
            titulo_id=titulo_id,
            valor_pago=Decimal("40.00"),
            forma_pagamento=FormaPagamento.PIX,
            usuario_id=operador["id"],
            ocorrido_em=t1,
            observacao="  Sinal inicial  ",
            conn=db_conn,
        )

        apos_parcial = obter_titulo(titulo_id, conn=db_conn)
        assert apos_parcial["situacao"] == SituacaoTitulo.ABERTO
        assert apos_parcial["total_pago"] == Decimal("40.00")
        assert apos_parcial["saldo_aberto"] == Decimal("60.00")

        baixa2_id = registrar_baixa(
            titulo_id=titulo_id,
            valor_pago=Decimal("60.00"),
            forma_pagamento="DINHEIRO",
            usuario_id=operador["id"],
            ocorrido_em=t2,
            observacao="   ",
            conn=db_conn,
        )

        apos_quitacao = obter_titulo(titulo_id, conn=db_conn)
        assert apos_quitacao["situacao"] == SituacaoTitulo.PAGO
        assert apos_quitacao["total_pago"] == Decimal("100.00")
        assert apos_quitacao["saldo_aberto"] == Decimal("0.00")
        assert apos_quitacao["em_atraso"] is False

        baixas = listar_baixas_titulo(titulo_id, conn=db_conn)
        assert [b["id"] for b in baixas] == [baixa1_id, baixa2_id]
        assert [b["valor_pago"] for b in baixas] == [Decimal("40.00"), Decimal("60.00")]
        assert baixas[0]["observacao"] == "Sinal inicial"
        assert baixas[1]["observacao"] is None

        # Título já quitado (saldo == 0) deve recusar nova baixa
        with pytest.raises(RegraNegocioError, match="quitado"):
            registrar_baixa(
                titulo_id=titulo_id,
                valor_pago=Decimal("0.01"),
                forma_pagamento="PIX",
                usuario_id=operador["id"],
                ocorrido_em=t2,
                conn=db_conn,
            )

    def test_baixa_acima_do_saldo_e_precisao_monetaria_estrita(self, db_conn):
        t0 = datetime(2026, 11, 25, 10, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 25, 11, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t1)
        admin = _inserir_usuario(db_conn, perfil="ADMIN")

        titulo_id = criar_titulo(
            db_conn,
            tipo="RECEITA",
            natureza="HONORARIO_SERVICO",
            descricao="Honorários 1º emplacamento",
            valor_original=Decimal("100.00"),
            data_vencimento=date(2026, 11, 30),
            origem_tipo="MANUAL",
            origem_id=None,
            usuario_id=admin["id"],
            ocorrido_em=t0,
        )

        registrar_baixa(
            titulo_id=titulo_id,
            valor_pago=Decimal("60.00"),
            forma_pagamento="PIX",
            usuario_id=admin["id"],
            ocorrido_em=t1,
            conn=db_conn,
        )

        with pytest.raises(RegraNegocioError, match="saldo"):
            registrar_baixa(
                titulo_id=titulo_id,
                valor_pago=Decimal("50.00"),
                forma_pagamento="DINHEIRO",
                usuario_id=admin["id"],
                ocorrido_em=t1,
                conn=db_conn,
            )

        for valor_invalido in (
            Decimal("0.00"),
            Decimal("-10.00"),
            Decimal("0.001"),
            Decimal("0.005"),
            Decimal("40.004"),
            "10.123",
        ):
            with pytest.raises(RegraNegocioError):
                registrar_baixa(
                    titulo_id=titulo_id,
                    valor_pago=valor_invalido,
                    forma_pagamento="PIX",
                    usuario_id=admin["id"],
                    ocorrido_em=t1,
                    conn=db_conn,
                )

        titulo = obter_titulo(titulo_id, conn=db_conn)
        assert titulo["total_pago"] == Decimal("60.00")
        assert titulo["saldo_aberto"] == Decimal("40.00")
        assert len(listar_baixas_titulo(titulo_id, conn=db_conn)) == 1

    def test_baixa_em_titulo_cancelado_e_duplo_cancelamento(self, db_conn):
        t0 = datetime(2026, 11, 25, 9, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 25, 10, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t1)
        admin = _inserir_usuario(db_conn, perfil="ADMIN")

        titulo_id = criar_titulo(
            db_conn,
            tipo="DESPESA",
            natureza="COMPRA_INSUMO",
            descricao="Compra papelaria cancelada",
            valor_original=Decimal("100.00"),
            data_vencimento=date(2026, 11, 28),
            origem_tipo="COMPRA",
            origem_id=uuid4(),
            usuario_id=admin["id"],
            ocorrido_em=t0,
        )

        cancelar_titulo_sem_baixa(
            db_conn,
            titulo_id=titulo_id,
            usuario_id=admin["id"],
            ocorrido_em=t1,
            motivo="Compra cancelada antes do pagamento",
        )

        status = obter_titulo(titulo_id, conn=db_conn)
        assert status["situacao"] == SituacaoTitulo.CANCELADO
        assert status["saldo_aberto"] == Decimal("0.00")
        assert status["em_atraso"] is False
        assert status["motivo_cancelamento"] == "Compra cancelada antes do pagamento"

        with pytest.raises(RegraNegocioError, match="cancelado"):
            registrar_baixa(
                titulo_id=titulo_id,
                valor_pago=Decimal("10.00"),
                forma_pagamento="PIX",
                usuario_id=admin["id"],
                ocorrido_em=t1,
                conn=db_conn,
            )

        with pytest.raises(RegraNegocioError, match="já está cancelado"):
            cancelar_titulo_sem_baixa(
                db_conn,
                titulo_id=titulo_id,
                usuario_id=admin["id"],
                ocorrido_em=t1,
                motivo="Segundo cancelamento",
            )

    def test_atraso_e_fronteira_22h30_america_recife(self, db_conn):
        hoje_db = _hoje_recife_banco(db_conn)
        ontem_db = hoje_db - timedelta(days=1)

        # 22:30 em Recife no dia de ontem equivale a 01:30 UTC do dia de hoje.
        # Em America/Recife, a data local permanece `ontem_db` e não vira dia antes da meia-noite.
        evento_ontem_22h30_recife = datetime.combine(
            ontem_db, time(22, 30, 0), tzinfo=TZ_RECIFE
        )
        evento_ontem_22h45_utc = (evento_ontem_22h30_recife + timedelta(minutes=15)).astimezone(
            UTC
        )
        assert evento_ontem_22h45_utc.date() == hoje_db

        # Relógio simulando hoje às 22:30 em Recife (01:30 UTC de amanhã)
        relogio_hoje_22h30 = datetime.combine(hoje_db, time(22, 30, 0), tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: relogio_hoje_22h30)

        operador = _inserir_usuario(db_conn, perfil="OPERADOR")

        titulo_atrasado_id = criar_titulo(
            db_conn,
            tipo="RECEITA",
            natureza="HONORARIO_SERVICO",
            descricao="Título vencido ontem após 22h30",
            valor_original=Decimal("100.00"),
            data_vencimento=evento_ontem_22h30_recife.date(),
            origem_tipo="VENDA",
            origem_id=uuid4(),
            usuario_id=operador["id"],
            ocorrido_em=evento_ontem_22h30_recife,
        )
        baixa_22h45_id = registrar_baixa(
            titulo_id=titulo_atrasado_id,
            valor_pago=Decimal("40.00"),
            forma_pagamento="PIX",
            usuario_id=operador["id"],
            ocorrido_em=evento_ontem_22h45_utc,
            conn=db_conn,
        )

        titulo_hoje_id = criar_titulo(
            db_conn,
            tipo="RECEITA",
            natureza="REPASSE_DUA_ENTRADA",
            descricao="Título vencendo hoje às 22h30 Recife",
            valor_original=Decimal("80.00"),
            data_vencimento=relogio_hoje_22h30.date(),
            origem_tipo="VENDA",
            origem_id=uuid4(),
            usuario_id=operador["id"],
            ocorrido_em=relogio_hoje_22h30,
        )

        status_atrasado = obter_titulo(titulo_atrasado_id, conn=db_conn)
        assert status_atrasado["situacao"] == SituacaoTitulo.ABERTO
        assert status_atrasado["saldo_aberto"] == Decimal("60.00")
        assert status_atrasado["em_atraso"] is True

        status_hoje = obter_titulo(titulo_hoje_id, conn=db_conn)
        assert status_hoje["situacao"] == SituacaoTitulo.ABERTO
        assert status_hoje["em_atraso"] is False

        # No fluxo de caixa e no extrato, a baixa das 22h45 em Recife (01h45 UTC do dia seguinte)
        # pertence ao dia `ontem_db` em America/Recife, e nunca ao dia `hoje_db`.
        fluxo_ontem = obter_resumo_fluxo_caixa(ontem_db, ontem_db, conn=db_conn)
        fluxo_hoje = obter_resumo_fluxo_caixa(hoje_db, hoje_db, conn=db_conn)
        assert fluxo_ontem["honorarios_recebidos"] == Decimal("40.00")
        assert fluxo_hoje["honorarios_recebidos"] == Decimal("0.00")

        extrato_ontem = listar_extrato_baixas(ontem_db, ontem_db, conn=db_conn)
        extrato_hoje = listar_extrato_baixas(hoje_db, hoje_db, conn=db_conn)
        assert [b["id"] for b in extrato_ontem] == [baixa_22h45_id]
        assert extrato_hoje == []

    def test_retroatividade_e_monotonicidade_em_criacao_baixas_e_cancelamento(self, db_conn):
        t_criacao = datetime(2026, 11, 20, 10, 0, 0, tzinfo=TZ_RECIFE)
        t_baixa1 = datetime(2026, 11, 22, 15, 0, 0, tzinfo=TZ_RECIFE)
        t_agora = datetime(2026, 11, 29, 12, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t_agora)

        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        operador = _inserir_usuario(db_conn, perfil="OPERADOR")

        # OPERADOR não pode criar título retroativo > 7 dias; ADMIN pode retroagir 60 dias
        with pytest.raises(RetroatividadeInvalidaError, match="7 dias"):
            criar_titulo(
                db_conn,
                tipo="RECEITA",
                natureza="HONORARIO_SERVICO",
                descricao="Retroativo bloqueado para operador",
                valor_original=Decimal("100.00"),
                data_vencimento=date(2026, 11, 30),
                origem_tipo="MANUAL",
                origem_id=None,
                usuario_id=operador["id"],
                ocorrido_em=t_agora - timedelta(days=8),
            )

        titulo_60d = criar_titulo(
            db_conn,
            tipo="DESPESA",
            natureza="DESPESA_FIXA_OPERACIONAL",
            descricao="Retroativo 60d admin",
            valor_original=Decimal("100.00"),
            data_vencimento=date(2026, 10, 10),
            origem_tipo="MANUAL",
            origem_id=None,
            usuario_id=admin["id"],
            ocorrido_em=t_agora - timedelta(days=60),
        )
        # Cancelamento no exato mesmo instante da criação é válido para ADMIN
        cancelar_titulo_sem_baixa(
            db_conn,
            titulo_id=titulo_60d,
            usuario_id=admin["id"],
            ocorrido_em=t_agora - timedelta(days=60),
            motivo="Cancelamento no mesmo instante",
        )
        assert obter_titulo(titulo_60d, conn=db_conn)["situacao"] == SituacaoTitulo.CANCELADO

        titulo_id = criar_titulo(
            db_conn,
            tipo="RECEITA",
            natureza="HONORARIO_SERVICO",
            descricao="Título controle monotonicidade",
            valor_original=Decimal("100.00"),
            data_vencimento=date(2026, 11, 30),
            origem_tipo="VENDA",
            origem_id=uuid4(),
            usuario_id=admin["id"],
            ocorrido_em=t_criacao,
        )

        # Baixa anterior à criação do título deve falhar
        with pytest.raises(RetroatividadeInvalidaError, match="anterior"):
            registrar_baixa(
                titulo_id=titulo_id,
                valor_pago=Decimal("20.00"),
                forma_pagamento="PIX",
                usuario_id=admin["id"],
                ocorrido_em=t_criacao - timedelta(minutes=1),
                conn=db_conn,
            )

        # Operador tentando retroagir > 7 dias deve falhar em baixa e em cancelamento
        with pytest.raises(RetroatividadeInvalidaError, match="7 dias"):
            registrar_baixa(
                titulo_id=titulo_id,
                valor_pago=Decimal("20.00"),
                forma_pagamento="PIX",
                usuario_id=operador["id"],
                ocorrido_em=t_agora - timedelta(days=8),
                conn=db_conn,
            )
        with pytest.raises(RetroatividadeInvalidaError, match="7 dias"):
            cancelar_titulo_sem_baixa(
                db_conn,
                titulo_id=titulo_id,
                usuario_id=operador["id"],
                ocorrido_em=t_agora - timedelta(days=8),
                motivo="Cancelamento fora da janela do operador",
            )

        # Admin registra primeira baixa em t_baixa1
        registrar_baixa(
            titulo_id=titulo_id,
            valor_pago=Decimal("30.00"),
            forma_pagamento="PIX",
            usuario_id=admin["id"],
            ocorrido_em=t_baixa1,
            conn=db_conn,
        )

        # Baixa anterior à última baixa do mesmo título deve falhar
        with pytest.raises(RetroatividadeInvalidaError, match="última baixa"):
            registrar_baixa(
                titulo_id=titulo_id,
                valor_pago=Decimal("20.00"),
                forma_pagamento="DINHEIRO",
                usuario_id=admin["id"],
                ocorrido_em=t_baixa1 - timedelta(seconds=1),
                conn=db_conn,
            )

        # Baixa no futuro deve falhar mesmo para ADMIN
        with pytest.raises(RetroatividadeInvalidaError, match="futura"):
            registrar_baixa(
                titulo_id=titulo_id,
                valor_pago=Decimal("20.00"),
                forma_pagamento="PIX",
                usuario_id=admin["id"],
                ocorrido_em=t_agora + timedelta(seconds=1),
                conn=db_conn,
            )

        # Baixa no mesmo instante (empate >=) da última baixa é permitida e desempata por seq
        b2_id = registrar_baixa(
            titulo_id=titulo_id,
            valor_pago=Decimal("20.00"),
            forma_pagamento="DINHEIRO",
            usuario_id=admin["id"],
            ocorrido_em=t_baixa1,
            conn=db_conn,
        )
        baixas = listar_baixas_titulo(titulo_id, conn=db_conn)
        assert len(baixas) == 2
        assert baixas[1]["id"] == b2_id
        assert baixas[1]["seq"] > baixas[0]["seq"]

        # Cancelamento anterior à criação do título deve falhar
        titulo2_id = criar_titulo(
            db_conn,
            tipo="DESPESA",
            natureza="DESPESA_FIXA_OPERACIONAL",
            descricao="Energia escritório",
            valor_original=Decimal("300.00"),
            data_vencimento=date(2026, 12, 5),
            origem_tipo="MANUAL",
            origem_id=None,
            usuario_id=admin["id"],
            ocorrido_em=t_baixa1,
        )
        with pytest.raises(RetroatividadeInvalidaError, match="anterior"):
            cancelar_titulo_sem_baixa(
                db_conn,
                titulo_id=titulo2_id,
                usuario_id=admin["id"],
                ocorrido_em=t_baixa1 - timedelta(seconds=1),
                motivo="Teste retroatividade",
            )

    def test_cancelar_titulo_com_baixa_existente_lanca_regra_negocio(self, db_conn):
        t0 = datetime(2026, 11, 25, 10, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 25, 12, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t1)
        admin = _inserir_usuario(db_conn, perfil="ADMIN")

        titulo_id = criar_titulo(
            db_conn,
            tipo="RECEITA",
            natureza="HONORARIO_SERVICO",
            descricao="Título já parcialmente pago",
            valor_original=Decimal("200.00"),
            data_vencimento=date(2026, 12, 1),
            origem_tipo="VENDA",
            origem_id=uuid4(),
            usuario_id=admin["id"],
            ocorrido_em=t0,
        )
        registrar_baixa(
            titulo_id=titulo_id,
            valor_pago=Decimal("50.00"),
            forma_pagamento="PIX",
            usuario_id=admin["id"],
            ocorrido_em=t1,
            conn=db_conn,
        )

        with pytest.raises(RegraNegocioError, match="baixa"):
            cancelar_titulo_sem_baixa(
                db_conn,
                titulo_id=titulo_id,
                usuario_id=admin["id"],
                ocorrido_em=t1,
                motivo="Tentativa indevida de cancelamento",
            )

        titulo = obter_titulo(titulo_id, conn=db_conn)
        assert titulo["situacao"] == SituacaoTitulo.ABERTO
        assert titulo["cancelado_em"] is None


    def test_baixa_de_ontem_em_titulo_criado_ontem_16h_usa_minimo_da_ui(self, db_conn):
        """Regressão: data de ontem a 12:00 era rejeitada em título criado ontem às 16:00."""
        t_criacao = datetime(2026, 11, 27, 16, 0, 0, tzinfo=TZ_RECIFE)
        t_agora = datetime(2026, 11, 28, 9, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t_agora)
        operador = _inserir_usuario(db_conn, perfil="OPERADOR")

        titulo_id = criar_titulo(
            db_conn,
            tipo="RECEITA",
            natureza="HONORARIO_SERVICO",
            descricao="Título criado ontem à tarde",
            valor_original=Decimal("100.00"),
            data_vencimento=date(2026, 11, 30),
            origem_tipo="VENDA",
            origem_id=uuid4(),
            usuario_id=operador["id"],
            ocorrido_em=t_criacao,
        )

        # Sem `minimo`: 12:00 de ontem é anterior à criação -> rejeitado (comportamento antigo).
        with pytest.raises(RetroatividadeInvalidaError, match="anterior"):
            registrar_baixa(
                titulo_id=titulo_id,
                valor_pago=Decimal("30.00"),
                forma_pagamento="PIX",
                usuario_id=operador["id"],
                ocorrido_em=combinar_data_ui(date(2026, 11, 27)),
                conn=db_conn,
            )

        # Com `minimo` = ocorrido_em do título: baixa "de ontem" é aceita.
        ocorrido_baixa1 = combinar_data_ui(date(2026, 11, 27), minimo=t_criacao)
        assert ocorrido_baixa1 == t_criacao
        registrar_baixa(
            titulo_id=titulo_id,
            valor_pago=Decimal("30.00"),
            forma_pagamento="PIX",
            usuario_id=operador["id"],
            ocorrido_em=ocorrido_baixa1,
            conn=db_conn,
        )

        # Segunda baixa no mesmo dia: o mínimo passa a ser a última baixa.
        ocorrido_baixa2 = combinar_data_ui(date(2026, 11, 27), minimo=ocorrido_baixa1)
        assert ocorrido_baixa2 == ocorrido_baixa1
        registrar_baixa(
            titulo_id=titulo_id,
            valor_pago=Decimal("70.00"),
            forma_pagamento="PIX",
            usuario_id=operador["id"],
            ocorrido_em=ocorrido_baixa2,
            conn=db_conn,
        )

        titulo = obter_titulo(titulo_id, conn=db_conn)
        assert titulo["situacao"] == SituacaoTitulo.PAGO
        assert titulo["saldo_aberto"] == Decimal("0.00")


class TestFinanceiroIdempotenciaRBACEConsultas:
    def test_idempotencia_por_origem_reativacao_e_multiplos_manuais(self, db_conn):
        t0 = datetime(2026, 11, 26, 9, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 26, 10, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t1)
        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        venda_id = uuid4()

        hon_id = criar_titulo(
            db_conn,
            tipo="RECEITA",
            natureza="HONORARIO_SERVICO",
            descricao="Honorários venda #1",
            valor_original=Decimal("250.00"),
            data_vencimento=date(2026, 12, 10),
            origem_tipo="VENDA",
            origem_id=venda_id,
            usuario_id=admin["id"],
            ocorrido_em=t0,
        )

        # Mesma origem pode ter outra natureza (ex.: DUA entrada)
        dua_id = criar_titulo(
            db_conn,
            tipo="RECEITA",
            natureza="REPASSE_DUA_ENTRADA",
            descricao="Taxas DUA venda #1",
            valor_original=Decimal("180.00"),
            data_vencimento=date(2026, 12, 10),
            origem_tipo="VENDA",
            origem_id=venda_id,
            usuario_id=admin["id"],
            ocorrido_em=t0,
        )
        assert hon_id != dua_id

        # Mesmo (origem_tipo, origem_id, natureza) ativo deve falhar (idempotência)
        with pytest.raises(RegraNegocioError, match="ativo"):
            criar_titulo(
                db_conn,
                tipo="RECEITA",
                natureza="HONORARIO_SERVICO",
                descricao="Duplicado",
                valor_original=Decimal("250.00"),
                data_vencimento=date(2026, 12, 10),
                origem_tipo="VENDA",
                origem_id=venda_id,
                usuario_id=admin["id"],
                ocorrido_em=t0,
            )

        # Múltiplos títulos MANUAL com mesma natureza são permitidos (origem_id IS NULL)
        m1 = criar_titulo(
            db_conn,
            tipo="DESPESA",
            natureza="DESPESA_FIXA_OPERACIONAL",
            descricao="Aluguel",
            valor_original=Decimal("1500.00"),
            data_vencimento=date(2026, 12, 5),
            origem_tipo="MANUAL",
            origem_id=None,
            usuario_id=admin["id"],
            ocorrido_em=t0,
        )
        m2 = criar_titulo(
            db_conn,
            tipo="DESPESA",
            natureza="DESPESA_FIXA_OPERACIONAL",
            descricao="Energia",
            valor_original=Decimal("400.00"),
            data_vencimento=date(2026, 12, 5),
            origem_tipo="MANUAL",
            origem_id=None,
            usuario_id=admin["id"],
            ocorrido_em=t0,
        )
        assert m1 != m2

        # Após cancelar sem baixa, nova emissão para mesma origem+natureza volta a ser permitida
        cancelar_titulo_sem_baixa(
            db_conn,
            titulo_id=hon_id,
            usuario_id=admin["id"],
            ocorrido_em=t1,
            motivo="Reemissão após ajuste",
        )
        novo_hon_id = criar_titulo(
            db_conn,
            tipo="RECEITA",
            natureza="HONORARIO_SERVICO",
            descricao="Honorários venda #1 reemitido",
            valor_original=Decimal("230.00"),
            data_vencimento=date(2026, 12, 10),
            origem_tipo="VENDA",
            origem_id=venda_id,
            usuario_id=admin["id"],
            ocorrido_em=t1,
        )
        assert novo_hon_id != hon_id

    def test_cancelamento_em_lote_por_origens_e_atomicidade(self, db_conn):
        t0 = datetime(2026, 11, 26, 9, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 26, 11, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t1)
        operador = _inserir_usuario(db_conn, perfil="OPERADOR")
        venda_id = uuid4()
        os_id = uuid4()

        id_hon = criar_titulo(
            db_conn,
            tipo="RECEITA",
            natureza="HONORARIO_SERVICO",
            descricao="Honorários OS",
            valor_original=Decimal("250.00"),
            data_vencimento=date(2026, 12, 5),
            origem_tipo="VENDA",
            origem_id=venda_id,
            usuario_id=operador["id"],
            ocorrido_em=t0,
        )
        id_dua = criar_titulo(
            db_conn,
            tipo="RECEITA",
            natureza="REPASSE_DUA_ENTRADA",
            descricao="DUA OS",
            valor_original=Decimal("180.00"),
            data_vencimento=date(2026, 12, 5),
            origem_tipo="VENDA",
            origem_id=venda_id,
            usuario_id=operador["id"],
            ocorrido_em=t0,
        )
        id_dua_saida = criar_titulo(
            db_conn,
            tipo="DESPESA",
            natureza="REPASSE_DUA_SAIDA",
            descricao="Guia DUA OS",
            valor_original=Decimal("180.00"),
            data_vencimento=date(2026, 12, 5),
            origem_tipo="ORDEM_SERVICO",
            origem_id=os_id,
            usuario_id=operador["id"],
            ocorrido_em=t0,
        )

        # Baixa em apenas um dos títulos deve impedir o cancelamento de TODOS os outros
        registrar_baixa(
            titulo_id=id_dua_saida,
            valor_pago=Decimal("180.00"),
            forma_pagamento="PIX",
            usuario_id=operador["id"],
            ocorrido_em=t1,
            conn=db_conn,
        )

        with pytest.raises(RegraNegocioError, match="baixa"):
            cancelar_titulos_por_origens_sem_baixa(
                db_conn,
                origens=[("VENDA", venda_id), ("ORDEM_SERVICO", os_id)],
                usuario_id=operador["id"],
                ocorrido_em=t1,
                motivo="Desistência cliente",
            )

        assert obter_titulo(id_hon, conn=db_conn)["situacao"] == SituacaoTitulo.ABERTO
        assert obter_titulo(id_dua, conn=db_conn)["situacao"] == SituacaoTitulo.ABERTO

        # Cancelando apenas a origem sem baixas (`VENDA`), ambos os títulos são cancelados
        cancelados = cancelar_titulos_por_origens_sem_baixa(
            db_conn,
            origens=[("VENDA", venda_id), ("VENDA", venda_id)],
            usuario_id=operador["id"],
            ocorrido_em=t1,
            motivo="Cancelamento venda sem pagamento",
        )
        assert set(cancelados) == {id_hon, id_dua}
        assert obter_titulo(id_hon, conn=db_conn)["situacao"] == SituacaoTitulo.CANCELADO
        assert obter_titulo(id_dua, conn=db_conn)["situacao"] == SituacaoTitulo.CANCELADO

        # Chamada repetida em origens já canceladas retorna lista vazia sem erro
        assert (
            cancelar_titulos_por_origens_sem_baixa(
                db_conn,
                origens=[("VENDA", venda_id)],
                usuario_id=operador["id"],
                ocorrido_em=t1,
                motivo="Idempotente",
            )
            == []
        )

    def test_validacoes_actor_inativo_entidade_ausente_e_trigger_direto(self, db_conn):
        t0 = datetime(2026, 11, 28, 10, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t0)
        admin = _inserir_usuario(db_conn, perfil="ADMIN", ativo=True)
        inativo = _inserir_usuario(db_conn, perfil="OPERADOR", ativo=False)

        with pytest.raises(PermissaoNegadaError):
            criar_titulo(
                db_conn,
                tipo="RECEITA",
                natureza="HONORARIO_SERVICO",
                descricao="Inativo não cria",
                valor_original=Decimal("50.00"),
                data_vencimento=date(2026, 12, 1),
                origem_tipo="MANUAL",
                origem_id=None,
                usuario_id=inativo["id"],
                ocorrido_em=t0,
            )

        titulo_id = criar_titulo(
            db_conn,
            tipo="RECEITA",
            natureza="HONORARIO_SERVICO",
            descricao="Título válido",
            valor_original=Decimal("100.00"),
            data_vencimento=date(2026, 12, 1),
            origem_tipo="MANUAL",
            origem_id=None,
            usuario_id=admin["id"],
            ocorrido_em=t0,
        )

        with pytest.raises(PermissaoNegadaError):
            registrar_baixa(
                titulo_id=titulo_id,
                valor_pago=Decimal("10.00"),
                forma_pagamento="PIX",
                usuario_id=inativo["id"],
                ocorrido_em=t0,
                conn=db_conn,
            )

        with pytest.raises(PermissaoNegadaError):
            cancelar_titulo_sem_baixa(
                db_conn,
                titulo_id=titulo_id,
                usuario_id=inativo["id"],
                ocorrido_em=t0,
                motivo="Inativo tentando cancelar",
            )

        with pytest.raises(EntidadeNaoEncontradaError):
            registrar_baixa(
                titulo_id=uuid4(),
                valor_pago=Decimal("10.00"),
                forma_pagamento="PIX",
                usuario_id=admin["id"],
                ocorrido_em=t0,
                conn=db_conn,
            )

        with pytest.raises(EntidadeNaoEncontradaError):
            cancelar_titulo_sem_baixa(
                db_conn,
                titulo_id=uuid4(),
                usuario_id=admin["id"],
                ocorrido_em=t0,
                motivo="Inexistente",
            )

        with pytest.raises(EntidadeNaoEncontradaError):
            obter_titulo(uuid4(), conn=db_conn)

        with pytest.raises(EntidadeNaoEncontradaError):
            listar_baixas_titulo(uuid4(), conn=db_conn)

        # Defesa em profundidade: trigger trg_valida_baixa traduzido quando acionado via SQL
        from src.db.financeiro_db import inserir_baixa

        with db_conn.transaction():
            with pytest.raises(RetroatividadeInvalidaError, match="anterior ao título"):
                with db_conn.transaction():
                    inserir_baixa(
                        db_conn,
                        titulo_id=titulo_id,
                        valor_pago=Decimal("10.00"),
                        forma_pagamento="PIX",
                        observacao=None,
                        usuario_id=admin["id"],
                        ocorrido_em=t0 - timedelta(minutes=5),
                    )
            with pytest.raises(RegraNegocioError, match="excede o saldo"):
                with db_conn.transaction():
                    inserir_baixa(
                        db_conn,
                        titulo_id=titulo_id,
                        valor_pago=Decimal("150.00"),
                        forma_pagamento="PIX",
                        observacao=None,
                        usuario_id=admin["id"],
                        ocorrido_em=t0,
                    )

    def test_listar_titulos_filtros_extrato_e_resumo_fluxo_caixa_completo(self, db_conn):
        hoje_db = _hoje_recife_banco(db_conn)
        ontem_db = hoje_db - timedelta(days=1)
        amanha_db = hoje_db + timedelta(days=1)
        futuro_distante = hoje_db + timedelta(days=30)
        t_ontem = datetime.combine(ontem_db, time(10, 0, 0), tzinfo=TZ_RECIFE)
        t_hoje = datetime.combine(hoje_db, time(11, 0, 0), tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t_hoje)

        # Período vazio deve devolver tudo zerado sem erro
        resumo_vazio = obter_resumo_fluxo_caixa(ontem_db, hoje_db, conn=db_conn)
        assert resumo_vazio["saldo_realizado"] == Decimal("0.00")
        assert resumo_vazio["saldo_projetado"] == Decimal("0.00")
        assert resumo_vazio["qtd_titulos_abertos_receber"] == 0

        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        venda_id = uuid4()

        # 1. Honorários R$ 250 (recebido R$ 100 hoje, R$ 150 em aberto vencido ontem)
        id_hon = criar_titulo(
            db_conn,
            tipo="RECEITA",
            natureza="HONORARIO_SERVICO",
            descricao="Honorários transferência",
            valor_original=Decimal("250.00"),
            data_vencimento=ontem_db,
            origem_tipo="VENDA",
            origem_id=venda_id,
            usuario_id=admin["id"],
            ocorrido_em=t_ontem,
        )
        b_hon_id = registrar_baixa(
            titulo_id=id_hon,
            valor_pago=Decimal("100.00"),
            forma_pagamento="PIX",
            usuario_id=admin["id"],
            ocorrido_em=t_hoje,
            conn=db_conn,
        )

        # 2. DUA entrada R$ 180 (recebido integralmente ontem)
        id_dua_in = criar_titulo(
            db_conn,
            tipo="RECEITA",
            natureza="REPASSE_DUA_ENTRADA",
            descricao="Taxas Detran estimadas",
            valor_original=Decimal("180.00"),
            data_vencimento=ontem_db,
            origem_tipo="VENDA",
            origem_id=venda_id,
            usuario_id=admin["id"],
            ocorrido_em=t_ontem,
        )
        b_dua_in_id = registrar_baixa(
            titulo_id=id_dua_in,
            valor_pago=Decimal("180.00"),
            forma_pagamento="CARTAO_DEBITO",
            usuario_id=admin["id"],
            ocorrido_em=t_ontem,
            conn=db_conn,
        )

        # 3. DUA saída R$ 190 (pago integralmente hoje — variação -10)
        id_dua_out = criar_titulo(
            db_conn,
            tipo="DESPESA",
            natureza="REPASSE_DUA_SAIDA",
            descricao="Guia DUA paga ao Detran-PE",
            valor_original=Decimal("190.00"),
            data_vencimento=hoje_db,
            origem_tipo="ORDEM_SERVICO",
            origem_id=uuid4(),
            usuario_id=admin["id"],
            ocorrido_em=t_hoje,
        )
        b_dua_out_id = registrar_baixa(
            titulo_id=id_dua_out,
            valor_pago=Decimal("190.00"),
            forma_pagamento="BOLETO",
            usuario_id=admin["id"],
            ocorrido_em=t_hoje,
            conn=db_conn,
        )

        # 4. Compra de insumos R$ 120 (pago R$ 50 hoje, R$ 70 em aberto vencendo amanhã)
        id_compra = criar_titulo(
            db_conn,
            tipo="DESPESA",
            natureza="COMPRA_INSUMO",
            descricao="Compra papel A4 e capas",
            valor_original=Decimal("120.00"),
            data_vencimento=amanha_db,
            origem_tipo="COMPRA",
            origem_id=uuid4(),
            usuario_id=admin["id"],
            ocorrido_em=t_hoje,
        )
        b_compra_id = registrar_baixa(
            titulo_id=id_compra,
            valor_pago=Decimal("50.00"),
            forma_pagamento="TRANSFERENCIA",
            usuario_id=admin["id"],
            ocorrido_em=t_hoje,
            conn=db_conn,
        )

        # 5. Despesa fixa R$ 80 (em aberto, vencida ontem)
        id_fixa = criar_titulo(
            db_conn,
            tipo="DESPESA",
            natureza="DESPESA_FIXA_OPERACIONAL",
            descricao="Internet escritório",
            valor_original=Decimal("80.00"),
            data_vencimento=ontem_db,
            origem_tipo="MANUAL",
            origem_id=None,
            usuario_id=admin["id"],
            ocorrido_em=t_ontem,
        )

        # 6. Estorno/reembolso R$ 60 (R$ 20 pago hoje, R$ 40 em aberto para futuro_distante)
        id_estorno = criar_titulo(
            db_conn,
            tipo="DESPESA",
            natureza="ESTORNO_REEMBOLSO",
            descricao="Reembolso parcial cliente",
            valor_original=Decimal("60.00"),
            data_vencimento=futuro_distante,
            origem_tipo="VENDA",
            origem_id=uuid4(),
            usuario_id=admin["id"],
            ocorrido_em=t_hoje,
        )
        b_estorno_id = registrar_baixa(
            titulo_id=id_estorno,
            valor_pago=Decimal("20.00"),
            forma_pagamento="PIX",
            usuario_id=admin["id"],
            ocorrido_em=t_hoje,
            conn=db_conn,
        )

        # 7. Título cancelado de R$ 500 não deve entrar em aberto/projetado
        id_canc = criar_titulo(
            db_conn,
            tipo="RECEITA",
            natureza="HONORARIO_SERVICO",
            descricao="Cancelado",
            valor_original=Decimal("500.00"),
            data_vencimento=hoje_db,
            origem_tipo="MANUAL",
            origem_id=None,
            usuario_id=admin["id"],
            ocorrido_em=t_ontem,
        )
        cancelar_titulo_sem_baixa(
            db_conn,
            titulo_id=id_canc,
            usuario_id=admin["id"],
            ocorrido_em=t_hoje,
            motivo="Orçamento desistido",
        )

        # Validação de listar_titulos (incluindo vencimento_inicio / vencimento_fim)
        assert [
            t["id"] for t in listar_titulos(tipo="RECEITA", situacao="ABERTO", conn=db_conn)
        ] == [id_hon]
        assert {t["id"] for t in listar_titulos(apenas_atrasados=True, conn=db_conn)} == {
            id_hon,
            id_fixa,
        }
        assert [t["id"] for t in listar_titulos(natureza="COMPRA_INSUMO", conn=db_conn)] == [
            id_compra
        ]
        assert {
            t["id"] for t in listar_titulos(origem_tipo="VENDA", origem_id=venda_id, conn=db_conn)
        } == {id_hon, id_dua_in}
        assert [
            t["id"]
            for t in listar_titulos(
                situacao="ABERTO",
                vencimento_inicio=amanha_db,
                vencimento_fim=amanha_db,
                conn=db_conn,
            )
        ] == [id_compra]

        # Validação de fluxo de caixa no período [ontem, hoje]
        resumo = obter_resumo_fluxo_caixa(ontem_db, hoje_db, conn=db_conn)
        assert resumo["honorarios_recebidos"] == Decimal("100.00")
        assert resumo["repasse_dua_entradas"] == Decimal("180.00")
        assert resumo["repasse_dua_saidas"] == Decimal("190.00")
        assert resumo["variacao_dua_realizada"] == Decimal("-10.00")
        assert resumo["compras_insumos_pagas"] == Decimal("50.00")
        assert resumo["despesas_fixas_pagas"] == Decimal("0.00")
        assert resumo["estornos_reembolsos_pagos"] == Decimal("20.00")
        assert resumo["total_receitas_realizadas"] == Decimal("280.00")
        assert resumo["total_despesas_realizadas"] == Decimal("260.00")
        assert resumo["saldo_realizado"] == Decimal("20.00")

        assert resumo["honorarios_a_receber"] == Decimal("150.00")
        assert resumo["repasse_dua_a_receber"] == Decimal("0.00")
        assert resumo["repasse_dua_a_pagar"] == Decimal("0.00")
        assert resumo["compras_insumos_a_pagar"] == Decimal("70.00")
        assert resumo["despesas_fixas_a_pagar"] == Decimal("80.00")
        assert resumo["estornos_reembolsos_a_pagar"] == Decimal("40.00")
        assert resumo["total_a_receber"] == Decimal("150.00")
        assert resumo["total_a_pagar"] == Decimal("190.00")
        assert resumo["saldo_projetado"] == Decimal("-20.00")

        # Vencimentos restritos ao período [ontem, hoje]: 150 a receber, 80 a pagar
        assert resumo["a_receber_vencimento_periodo"] == Decimal("150.00")
        assert resumo["a_pagar_vencimento_periodo"] == Decimal("80.00")
        assert resumo["saldo_projetado_periodo"] == Decimal("90.00")

        assert resumo["a_receber_em_atraso"] == Decimal("150.00")
        assert resumo["a_pagar_em_atraso"] == Decimal("80.00")
        assert resumo["qtd_titulos_abertos_receber"] == 1
        assert resumo["qtd_titulos_abertos_pagar"] == 3
        assert resumo["qtd_titulos_atrasados_receber"] == 1
        assert resumo["qtd_titulos_atrasados_pagar"] == 1

        # Extrato completo e filtrado (inclusive desempate por seq ASC quando ocorrido_em empata)
        extrato = listar_extrato_baixas(ontem_db, hoje_db, conn=db_conn)
        assert [b["id"] for b in extrato] == [
            b_dua_in_id,
            b_hon_id,
            b_dua_out_id,
            b_compra_id,
            b_estorno_id,
        ]
        assert [b["id"] for b in listar_extrato_baixas(tipo="RECEITA", conn=db_conn)] == [
            b_dua_in_id,
            b_hon_id,
        ]
        assert len(listar_extrato_baixas(data_inicio=hoje_db, conn=db_conn)) == 4
        assert len(listar_extrato_baixas(data_fim=ontem_db, conn=db_conn)) == 1
        assert len(listar_extrato_baixas(conn=db_conn)) == 5

    def test_controle_cache_ui_respeita_fronteira_transacional(self, db_conn):
        t0 = datetime(2026, 11, 28, 10, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t0)
        admin = _inserir_usuario(db_conn, perfil="ADMIN")

        @contextmanager
        def _fake_uow(conn=None):
            with db_conn.transaction():
                yield db_conn

        with patch("src.services.financeiro_service.st.cache_data.clear") as mock_clear:
            # Escritas que participam de transação externa (conn fornecido) NÃO limpam cache
            # prematuramente antes do commit do chamador.
            titulo_id = criar_titulo(
                db_conn,
                tipo="RECEITA",
                natureza="HONORARIO_SERVICO",
                descricao="Teste cache UoW externo",
                valor_original=Decimal("100.00"),
                data_vencimento=date(2026, 12, 1),
                origem_tipo="MANUAL",
                origem_id=None,
                usuario_id=admin["id"],
                ocorrido_em=t0,
            )
            registrar_baixa(
                titulo_id=titulo_id,
                valor_pago=Decimal("40.00"),
                forma_pagamento="PIX",
                usuario_id=admin["id"],
                ocorrido_em=t0,
                conn=db_conn,
            )
            titulo2_id = criar_titulo(
                db_conn,
                tipo="DESPESA",
                natureza="DESPESA_FIXA_OPERACIONAL",
                descricao="Teste cache cancelamento",
                valor_original=Decimal("50.00"),
                data_vencimento=date(2026, 12, 1),
                origem_tipo="MANUAL",
                origem_id=None,
                usuario_id=admin["id"],
                ocorrido_em=t0,
            )
            cancelar_titulo_sem_baixa(
                db_conn,
                titulo_id=titulo2_id,
                usuario_id=admin["id"],
                ocorrido_em=t0,
                motivo="Cancelamento teste",
            )
            assert mock_clear.call_count == 0

            # Chamada raiz (conn=None) limpa o cache após commit bem-sucedido, nunca em erro.
            with patch("src.services.financeiro_service.unit_of_work", _fake_uow):
                with pytest.raises(RegraNegocioError):
                    registrar_baixa(
                        titulo_id=titulo_id,
                        valor_pago=Decimal("150.00"),
                        forma_pagamento="PIX",
                        usuario_id=admin["id"],
                        ocorrido_em=t0,
                        conn=None,
                    )
                assert mock_clear.call_count == 0

                registrar_baixa(
                    titulo_id=titulo_id,
                    valor_pago=Decimal("60.00"),
                    forma_pagamento="PIX",
                    usuario_id=admin["id"],
                    ocorrido_em=t0,
                    conn=None,
                )
                assert mock_clear.call_count == 1

    def test_criar_e_cancelar_titulo_manual_e_bloqueio_origem_vinculada(self, db_conn):
        t0 = datetime(2026, 11, 28, 10, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 29, 11, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t1)
        admin = _inserir_usuario(db_conn, perfil="ADMIN")

        @contextmanager
        def _fake_uow(conn=None):
            with db_conn.transaction():
                yield db_conn

        with patch("src.services.financeiro_service.st.cache_data.clear") as mock_clear:
            # Com conn externo: não limpa cache prematuramente
            manual_id = criar_titulo_manual(
                tipo="DESPESA",
                natureza="DESPESA_FIXA_OPERACIONAL",
                descricao="Aluguel novembro",
                valor_original=Decimal("1200.00"),
                data_vencimento=date(2026, 12, 5),
                usuario_id=admin["id"],
                ocorrido_em=t0,
                conn=db_conn,
            )
            assert mock_clear.call_count == 0
            status_inicial = obter_titulo(manual_id, conn=db_conn)
            assert status_inicial["origem_tipo"] == OrigemTitulo.MANUAL
            assert status_inicial["origem_id"] is None
            assert status_inicial["situacao"] == SituacaoTitulo.ABERTO

            # Cancelamento de título MANUAL com conn externo funciona e não limpa cache
            cancelar_titulo_manual_sem_baixa(
                titulo_id=manual_id,
                usuario_id=admin["id"],
                ocorrido_em=t1,
                motivo="Lançamento duplicado",
                conn=db_conn,
            )
            assert mock_clear.call_count == 0
            status_canc = obter_titulo(manual_id, conn=db_conn)
            assert status_canc["situacao"] == SituacaoTitulo.CANCELADO
            assert status_canc["motivo_cancelamento"] == "Lançamento duplicado"

            # Título de origem vinculada (VENDA/COMPRA/OS) é bloqueado no cancelamento manual
            venda_titulo_id = criar_titulo(
                db_conn,
                tipo="RECEITA",
                natureza="HONORARIO_SERVICO",
                descricao="Honorário venda vinculada",
                valor_original=Decimal("200.00"),
                data_vencimento=date(2026, 12, 10),
                origem_tipo="VENDA",
                origem_id=uuid4(),
                usuario_id=admin["id"],
                ocorrido_em=t0,
            )
            with pytest.raises(RegraNegocioError, match="MANUAL"):
                cancelar_titulo_manual_sem_baixa(
                    titulo_id=venda_titulo_id,
                    usuario_id=admin["id"],
                    ocorrido_em=t1,
                    motivo="Tentativa direta na tela financeira",
                    conn=db_conn,
                )

            # Com conn=None (raiz): cria manual limpando cache e recusa cancelar se houver baixa
            with patch("src.services.financeiro_service.unit_of_work", _fake_uow):
                manual2_id = criar_titulo_manual(
                    tipo="DESPESA",
                    natureza="DESPESA_FIXA_OPERACIONAL",
                    descricao="Energia novembro",
                    valor_original=Decimal("350.00"),
                    data_vencimento=date(2026, 12, 8),
                    usuario_id=admin["id"],
                    ocorrido_em=t0,
                    conn=None,
                )
                assert mock_clear.call_count == 1

                registrar_baixa(
                    titulo_id=manual2_id,
                    valor_pago=Decimal("100.00"),
                    forma_pagamento="PIX",
                    usuario_id=admin["id"],
                    ocorrido_em=t1,
                    conn=db_conn,
                )
                with pytest.raises(RegraNegocioError, match="baixa"):
                    cancelar_titulo_manual_sem_baixa(
                        titulo_id=manual2_id,
                        usuario_id=admin["id"],
                        ocorrido_em=t1,
                        motivo="Título já com baixa",
                        conn=None,
                    )
                assert mock_clear.call_count == 1

                manual3_id = criar_titulo_manual(
                    tipo="DESPESA",
                    natureza="DESPESA_FIXA_OPERACIONAL",
                    descricao="Internet novembro",
                    valor_original=Decimal("120.00"),
                    data_vencimento=date(2026, 12, 8),
                    usuario_id=admin["id"],
                    ocorrido_em=t0,
                    conn=None,
                )
                cancelar_titulo_manual_sem_baixa(
                    titulo_id=manual3_id,
                    usuario_id=admin["id"],
                    ocorrido_em=t1,
                    motivo="Cancelado direto",
                    conn=None,
                )
                assert mock_clear.call_count == 3
                status_m3 = obter_titulo(manual3_id, conn=db_conn)
                assert status_m3["situacao"] == SituacaoTitulo.CANCELADO

    def test_fluxo_caixa_extrato_data_max_e_pool_real_sem_conn(self, db_conn, monkeypatch):
        hoje_db = _hoje_recife_banco(db_conn)
        t_agora = datetime.combine(hoje_db, time(10, 0, 0), tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t_agora)
        admin = _inserir_usuario(db_conn, perfil="ADMIN")

        titulo_id = criar_titulo_manual(
            tipo="RECEITA",
            natureza="HONORARIO_SERVICO",
            descricao="Teste limite superior data.max",
            valor_original=Decimal("90.00"),
            data_vencimento=hoje_db,
            usuario_id=admin["id"],
            ocorrido_em=t_agora,
            conn=db_conn,
        )
        baixa_id = registrar_baixa(
            titulo_id=titulo_id,
            valor_pago=Decimal("90.00"),
            forma_pagamento="PIX",
            usuario_id=admin["id"],
            ocorrido_em=t_agora,
            conn=db_conn,
        )

        resumo = obter_resumo_fluxo_caixa(hoje_db, date.max, conn=db_conn)
        assert resumo["honorarios_recebidos"] == Decimal("90.00")
        assert resumo["saldo_realizado"] == Decimal("90.00")

        extrato = listar_extrato_baixas(hoje_db, date.max, conn=db_conn)
        assert [b["id"] for b in extrato] == [baixa_id]

        # Exercita pool real (conn=None) com leituras e rollback seguro sem sujar o banco
        monkeypatch.setenv("DATABASE_URL", _obter_dsn_teste())
        get_pool.clear()
        pool = get_pool()
        try:
            assert isinstance(listar_titulos(conn=None), list)
            assert isinstance(listar_extrato_baixas(conn=None), list)
            assert "saldo_realizado" in obter_resumo_fluxo_caixa(hoje_db, hoje_db, conn=None)

            seed_admin = db_conn.execute(
                "SELECT id FROM usuarios WHERE email = %s AND ativo = TRUE",
                ("vitor.assantos@ufape.edu.br",),
            ).fetchone()
            ator_real_id = seed_admin["id"] if seed_admin is not None else uuid4()
            erro_esperado = (
                EntidadeNaoEncontradaError if seed_admin is not None else PermissaoNegadaError
            )

            with patch("src.services.financeiro_service.st.cache_data.clear") as mock_clear:
                with pytest.raises(erro_esperado):
                    registrar_baixa(
                        titulo_id=uuid4(),
                        valor_pago=Decimal("10.00"),
                        forma_pagamento="PIX",
                        usuario_id=ator_real_id,
                        ocorrido_em=t_agora,
                        conn=None,
                    )
                assert mock_clear.call_count == 0
        finally:
            pool.close()
            get_pool.clear()
