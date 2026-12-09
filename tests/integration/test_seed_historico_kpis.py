from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from src.core.clock import reset_clock_provider

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
SANITY_SQL_PATH = ROOT_DIR / "tests" / "sql" / "sanity_kpis_2va.sql"


@pytest.fixture(autouse=True)
def _restaurar_relogio():
    yield
    reset_clock_provider()


def _hoje_recife_banco(conn) -> date:
    row = conn.execute("SELECT (NOW() AT TIME ZONE 'America/Recife')::date AS hoje").fetchone()
    return row["hoje"]


def test_seed_historico_e_10_kpis_sanidade_ponta_a_ponta(db_conn):
    from scripts.seed_historico import (
        carregar_consultas_sanidade_kpis,
        executar_seed_historico,
    )

    hoje_db = _hoje_recife_banco(db_conn)
    resumo = executar_seed_historico(db_conn, data_referencia=hoje_db)

    # 1. Ator e janela temporal (60 a 90 dias até ontem)
    seed_user = db_conn.execute(
        "SELECT id, perfil, ativo FROM usuarios WHERE email = 'seed@sistema.local'"
    ).fetchone()
    assert seed_user is not None
    assert seed_user["perfil"] == "ADMIN"
    assert seed_user["ativo"] is True
    assert resumo.usuario_id == seed_user["id"]

    dias_janela = (resumo.data_fim - resumo.data_inicio).days + 1
    assert 60 <= dias_janela <= 90
    assert resumo.data_fim == hoje_db.fromordinal(hoje_db.toordinal() - 1)

    # 2. Volume e diversidade de Compras (12–15 compras)
    stats_compras = db_conn.execute(
        """
        SELECT
            COUNT(*) AS total,
            COUNT(*) FILTER (WHERE compra_avulsa = TRUE) AS avulsas,
            COUNT(*) FILTER (WHERE compra_avulsa = FALSE) AS fornecedor,
            COUNT(*) FILTER (WHERE pago_a_vista = TRUE) AS a_vista,
            COUNT(*) FILTER (WHERE pago_a_vista = FALSE) AS a_prazo,
            COUNT(*) FILTER (WHERE status = 'CANCELADA') AS canceladas
        FROM compras
        """
    ).fetchone()
    assert 12 <= stats_compras["total"] <= 15
    assert stats_compras["avulsas"] >= 3
    assert stats_compras["fornecedor"] >= 5
    assert stats_compras["a_vista"] >= 3
    assert stats_compras["a_prazo"] >= 5
    assert stats_compras["canceladas"] >= 1

    # 3. Volume e diversidade de Vendas e OS (35–45 vendas/OS entre todos os 6 serviços)
    stats_vendas = db_conn.execute(
        """
        SELECT
            COUNT(*) AS total_vendas,
            COUNT(DISTINCT servico_id) AS servicos_distintos,
            COUNT(*) FILTER (WHERE valor_desconto > 0) AS com_desconto,
            COUNT(*) FILTER (WHERE status_venda = 'CANCELADO') AS vendas_canceladas
        FROM vendas_contratos
        """
    ).fetchone()
    assert 35 <= stats_vendas["total_vendas"] <= 45
    assert stats_vendas["servicos_distintos"] == 6
    assert stats_vendas["com_desconto"] >= 8
    assert 2 <= stats_vendas["vendas_canceladas"] <= 3

    stats_os = db_conn.execute(
        """
        SELECT
            COUNT(*) AS total_os,
            COUNT(*) FILTER (WHERE status_atual = 'CONCLUIDO') AS concluidas,
            COUNT(*) FILTER (WHERE status_atual = 'CANCELADO') AS canceladas,
            COUNT(*) FILTER (
                WHERE status_atual NOT IN ('CONCLUIDO', 'CANCELADO')
            ) AS em_andamento
        FROM ordens_servico
        """
    ).fetchone()
    assert 35 <= stats_os["total_os"] <= 45
    assert stats_os["concluidas"] >= 25
    assert 2 <= stats_os["canceladas"] <= 3
    assert stats_os["em_andamento"] >= 4

    # Veículos usados (com placa) e 0 km em 1º Emplacamento (sem placa e sem Renavam)
    veiculos_emplacamento_zero = db_conn.execute(
        """
        SELECT COUNT(*) AS qtd
        FROM vendas_contratos vc
        JOIN catalogo_servicos cs ON cs.id = vc.servico_id
        JOIN veiculos v ON v.id = vc.veiculo_id
        WHERE cs.nome = '1º Emplacamento / Registro'
          AND v.placa IS NULL
          AND v.renavam IS NULL
        """
    ).fetchone()["qtd"]
    assert veiculos_emplacamento_zero >= 4

    # Motivos variados de pendência no histórico
    motivos_pendencia = db_conn.execute(
        """
        SELECT COUNT(DISTINCT motivo_pendencia) AS qtd
        FROM historico_status_os
        WHERE status_novo = 'PENDENCIA_DETRAN'
        """
    ).fetchone()["qtd"]
    assert motivos_pendencia >= 4

    # 4. Integridade de Estoque (sem saldo negativo e reconciliação exata com o ledger)
    divergencias_estoque = db_conn.execute(
        """
        WITH ultimo_ledger AS (
            SELECT DISTINCT ON (insumo_id)
                insumo_id,
                saldo_posterior
            FROM movimentacoes_estoque
            ORDER BY insumo_id, ocorrido_em DESC, seq DESC
        )
        SELECT COUNT(*) AS qtd
        FROM insumos i
        LEFT JOIN ultimo_ledger ul ON ul.insumo_id = i.id
        WHERE i.saldo_atual < 0
           OR COALESCE(ul.saldo_posterior, 0) != i.saldo_atual
        """
    ).fetchone()["qtd"]
    assert divergencias_estoque == 0

    # Monotonicidade estrita nos 3 ledgers
    violacoes_monotonicidade = db_conn.execute(
        """
        WITH mov AS (
            SELECT ocorrido_em < LAG(ocorrido_em) OVER (
                PARTITION BY insumo_id ORDER BY seq
            ) AS violou
            FROM movimentacoes_estoque
        ),
        hist AS (
            SELECT ocorrido_em < LAG(ocorrido_em) OVER (
                PARTITION BY ordem_servico_id ORDER BY seq
            ) AS violou
            FROM historico_status_os
        ),
        bx AS (
            SELECT ocorrido_em < LAG(ocorrido_em) OVER (
                PARTITION BY titulo_id ORDER BY seq
            ) AS violou
            FROM baixas_financeiras
        )
        SELECT
            COALESCE((SELECT COUNT(*) FROM mov WHERE violou), 0)
            + COALESCE((SELECT COUNT(*) FROM hist WHERE violou), 0)
            + COALESCE((SELECT COUNT(*) FROM bx WHERE violou), 0) AS total_violacoes
        """
    ).fetchone()["total_violacoes"]
    assert violacoes_monotonicidade == 0

    # 5. Integridade Financeira (baixas parciais, totais, inadimplência e zero divergência)
    inconsistencias_fin = db_conn.execute(
        """
        SELECT COUNT(*) AS qtd
        FROM vw_titulos_status
        WHERE total_pago > valor_original
           OR saldo_aberto < 0
           OR (situacao = 'CANCELADO' AND total_pago > 0)
        """
    ).fetchone()["qtd"]
    assert inconsistencias_fin == 0

    inadimplentes = db_conn.execute(
        """
        SELECT COUNT(*) AS qtd, COALESCE(SUM(saldo_aberto), 0) AS valor
        FROM vw_titulos_status
        WHERE tipo = 'RECEITA' AND em_atraso = TRUE
        """
    ).fetchone()
    assert inadimplentes["qtd"] >= 3
    assert inadimplentes["valor"] > Decimal("0.00")

    titulos_com_baixa_parcial_aberta = db_conn.execute(
        """
        SELECT COUNT(*) AS qtd
        FROM vw_titulos_status
        WHERE situacao = 'ABERTO' AND total_pago > 0 AND saldo_aberto > 0
        """
    ).fetchone()["qtd"]
    assert titulos_com_baixa_parcial_aberta >= 2

    # 6. Execução e validação semântica das 10 consultas de sanidade dos KPIs
    consultas = carregar_consultas_sanidade_kpis(SANITY_SQL_PATH)
    assert len(consultas) == 10

    resultados_kpis: list[list[dict]] = []
    for idx, (titulo, sql) in enumerate(consultas, start=1):
        linhas = db_conn.execute(sql).fetchall()
        assert len(linhas) > 0, f"KPI {idx} ({titulo}) retornou vazio"
        resultados_kpis.append(linhas)

    # KPI 1: Receita de honorários por mês (competência x caixa)
    kpi_01 = resultados_kpis[0]
    assert len(kpi_01) >= 2
    assert sum(Decimal(str(r["receita_competencia"])) for r in kpi_01) > 0
    assert sum(Decimal(str(r["receita_caixa"])) for r in kpi_01) > 0

    # KPI 2: Repasses DUA por mês (entradas x saídas e variação real x estimado)
    kpi_02 = resultados_kpis[1]
    assert sum(Decimal(str(r["dua_real_paga"])) for r in kpi_02) > 0
    assert any(Decimal(str(r["variacao_absorvida_escritorio"])) != 0 for r in kpi_02)

    # KPI 3: Margem líquida do escritório por mês
    kpi_03 = resultados_kpis[2]
    assert len(kpi_03) >= 2
    assert any(r["margem_liquida_competencia_pct"] is not None for r in kpi_03)

    # KPI 4: Custo médio de insumos por OS e por tipo de serviço
    kpi_04 = resultados_kpis[3]
    assert len(kpi_04) == 6
    assert all(Decimal(str(r["custo_medio_insumos_por_os"])) > 0 for r in kpi_04)

    # KPI 5: Ticket médio e rentabilidade por tipo de serviço
    kpi_05 = resultados_kpis[4]
    assert len(kpi_05) == 6
    assert all(Decimal(str(r["ticket_medio_honorario_liquido"])) > 0 for r in kpi_05)

    # KPI 6: Lead time médio por serviço (sem lead time negativo!)
    kpi_06 = resultados_kpis[5]
    assert len(kpi_06) == 6
    assert all(Decimal(str(r["lead_time_min_dias"])) >= 0 for r in kpi_06)
    assert all(Decimal(str(r["lead_time_medio_dias"])) > 0 for r in kpi_06)

    # KPI 7: Tempo médio por etapa no Detran-PE via LEAD(ocorrido_em) (sem duração negativa!)
    kpi_07 = resultados_kpis[6]
    assert len(kpi_07) == 5  # As 5 etapas não-terminais da esteira
    assert all(Decimal(str(r["tempo_min_horas"])) >= 0 for r in kpi_07)
    assert all(Decimal(str(r["tempo_medio_horas"])) > 0 for r in kpi_07)

    # KPI 8: Taxa de cumprimento de SLA
    kpi_08 = resultados_kpis[7]
    total_dentro = sum(int(r["qtd_dentro_sla"]) for r in kpi_08)
    total_fora = sum(int(r["qtd_fora_sla"]) for r in kpi_08)
    assert total_dentro > 0
    assert total_fora > 0

    # KPI 9: Taxa de ocupação da agenda por dia da semana e turno (5 dias úteis x 2 turnos = 10)
    kpi_09 = resultados_kpis[8]
    assert len(kpi_09) == 10
    assert all(
        Decimal("0") < Decimal(str(r["taxa_ocupacao_pct"])) <= Decimal("100") for r in kpi_09
    )

    # KPI 10: Inadimplência atual e ranking de motivos de pendência e cancelamento
    kpi_10 = resultados_kpis[9]
    categorias_kpi10 = {r["categoria_indicador"] for r in kpi_10}
    assert "INADIMPLENCIA_ATUAL" in categorias_kpi10
    assert "MOTIVO_PENDENCIA_DETRAN" in categorias_kpi10
    assert "MOTIVO_CANCELAMENTO_VENDA" in categorias_kpi10
