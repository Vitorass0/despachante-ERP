from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from src.core.exceptions import (
    EntidadeNaoEncontradaError,
    RegraNegocioError,
    RetroatividadeInvalidaError,
)

_MENSAGENS_INTEGRIDADE: dict[str, str] = {
    "uq_titulo_origem_ativo": "Já existe um título financeiro ativo para esta origem e natureza.",
    "chk_tipo_natureza": "Natureza incompatível com o tipo do título financeiro.",
    "chk_titulo_origem": (
        "Título com origem MANUAL não aceita origem_id; demais origens exigem origem_id."
    ),
    "chk_titulo_cancelamento": "Dados de cancelamento do título inválidos.",
    "titulos_financeiros_valor_original_check": (
        "O valor original do título deve ser maior que zero."
    ),
    "baixas_financeiras_valor_pago_check": "O valor da baixa deve ser maior que zero.",
    "baixas_financeiras_forma_pagamento_check": "Forma de pagamento inválida.",
}

_COLUNAS_TITULO: tuple[str, ...] = (
    "id",
    "tipo",
    "natureza",
    "descricao",
    "valor_original",
    "data_vencimento",
    "origem_tipo",
    "origem_id",
    "usuario_id",
    "ocorrido_em",
    "cancelado_em",
    "cancelado_por",
    "motivo_cancelamento",
    "registrado_em",
)


def _colunas_titulo_sql() -> sql.Composed:
    return sql.SQL(", ").join(sql.Identifier(col) for col in _COLUNAS_TITULO)


def _colunas_view_status_sql() -> sql.Composed:
    colunas = [sql.Identifier(col) for col in _COLUNAS_TITULO]
    colunas.extend(
        [
            sql.SQL("ROUND(total_pago, 2) AS total_pago"),
            sql.SQL("ROUND(saldo_aberto, 2) AS saldo_aberto"),
            sql.Identifier("situacao"),
            sql.Identifier("em_atraso"),
        ]
    )
    return sql.SQL(", ").join(colunas)


def _traduzir_erro_integridade(
    exc: psycopg.errors.Error,
) -> RegraNegocioError | RetroatividadeInvalidaError:
    constraint = getattr(exc.diag, "constraint_name", None) or ""
    if isinstance(exc, psycopg.errors.UniqueViolation):
        mensagem = _MENSAGENS_INTEGRIDADE.get(
            constraint,
            "Registro duplicado: já existe título financeiro ativo com esta chave.",
        )
        return RegraNegocioError(mensagem)
    if isinstance(exc, (psycopg.errors.CheckViolation, psycopg.errors.NotNullViolation)):
        mensagem = _MENSAGENS_INTEGRIDADE.get(
            constraint,
            "Dados financeiros violam uma regra de integridade do banco.",
        )
        return RegraNegocioError(mensagem)
    if isinstance(exc, psycopg.errors.ForeignKeyViolation):
        return RegraNegocioError("Referência financeira inválida ou inexistente.")
    if isinstance(exc, psycopg.errors.DataError):
        return RegraNegocioError("Valor financeiro informado excede o tamanho ou limite permitido.")
    if isinstance(exc, psycopg.errors.RaiseException):
        mensagem = getattr(exc.diag, "message_primary", None) or str(exc)
        if "anterior ao título" in mensagem.lower():
            return RetroatividadeInvalidaError(mensagem)
        return RegraNegocioError(mensagem)
    return RegraNegocioError("Dados violam uma regra de integridade financeira.")


def _executar_fetchone(
    conn: psycopg.Connection,
    query: sql.Composable | str,
    params: Sequence[Any] | dict[str, Any],
) -> dict[str, Any] | None:
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            row = cur.execute(query, params).fetchone()
            return dict(row) if row is not None else None
    except (
        psycopg.errors.UniqueViolation,
        psycopg.errors.CheckViolation,
        psycopg.errors.NotNullViolation,
        psycopg.errors.ForeignKeyViolation,
        psycopg.errors.DataError,
        psycopg.errors.RaiseException,
    ) as exc:
        raise _traduzir_erro_integridade(exc) from exc


def _executar_fetchall(
    conn: psycopg.Connection,
    query: sql.Composable | str,
    params: Sequence[Any] | dict[str, Any],
) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(query, params).fetchall()
        return [dict(row) for row in rows]


def inserir_titulo(
    conn: psycopg.Connection,
    *,
    tipo: str,
    natureza: str,
    descricao: str,
    valor_original: Decimal,
    data_vencimento: date,
    origem_tipo: str,
    origem_id: UUID | None,
    usuario_id: UUID,
    ocorrido_em: datetime,
) -> UUID:
    """Insere um novo título financeiro (obrigação a receber ou pagar) e retorna seu UUID."""
    row = _executar_fetchone(
        conn,
        """
        INSERT INTO titulos_financeiros (
            tipo,
            natureza,
            descricao,
            valor_original,
            data_vencimento,
            origem_tipo,
            origem_id,
            usuario_id,
            ocorrido_em
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (
            tipo,
            natureza,
            descricao,
            valor_original,
            data_vencimento,
            origem_tipo,
            origem_id,
            usuario_id,
            ocorrido_em,
        ),
    )
    assert row is not None
    return row["id"]


def buscar_titulo_por_id(
    conn: psycopg.Connection,
    titulo_id: UUID,
    *,
    for_update: bool = False,
) -> dict[str, Any]:
    """Busca um título em titulos_financeiros, opcionalmente adquirindo lock FOR UPDATE."""
    clausula_lock = sql.SQL(" FOR UPDATE") if for_update else sql.SQL("")
    query = sql.SQL("SELECT {cols} FROM titulos_financeiros WHERE id = %s{lock}").format(
        cols=_colunas_titulo_sql(),
        lock=clausula_lock,
    )
    row = _executar_fetchone(conn, query, (titulo_id,))
    if row is None:
        raise EntidadeNaoEncontradaError("Título financeiro não encontrado.")
    return row


def travar_titulos_ativos_por_origens(
    conn: psycopg.Connection,
    origens: Sequence[tuple[str, UUID]],
) -> list[dict[str, Any]]:
    """Trava em ordem determinística (id ASC FOR UPDATE) os títulos ativos das origens."""
    if not origens:
        return []

    pares_sql = sql.SQL(", ").join(sql.SQL("(%s, %s::uuid)") for _ in origens)
    params: list[Any] = []
    for origem_tipo, origem_id in origens:
        params.extend((origem_tipo, origem_id))

    query = sql.SQL(
        """
        SELECT {cols}
        FROM titulos_financeiros
        WHERE cancelado_em IS NULL
          AND (origem_tipo, origem_id) IN ({pares})
        ORDER BY id ASC
        FOR UPDATE
        """
    ).format(cols=_colunas_titulo_sql(), pares=pares_sql)
    return _executar_fetchall(conn, query, params)


def obter_resumo_baixas_titulo(
    conn: psycopg.Connection,
    titulo_id: UUID,
) -> dict[str, Any]:
    """Retorna total pago, maior ocorrido_em e quantidade de baixas de um título."""
    row = _executar_fetchone(
        conn,
        """
        SELECT
            ROUND(COALESCE(SUM(valor_pago), 0), 2) AS total_pago,
            MAX(ocorrido_em) AS ultimo_ocorrido_em,
            COUNT(*)::int AS quantidade_baixas
        FROM baixas_financeiras
        WHERE titulo_id = %s
        """,
        (titulo_id,),
    )
    assert row is not None
    return row


def obter_resumo_baixas_por_titulos(
    conn: psycopg.Connection,
    titulo_ids: Sequence[UUID],
) -> dict[UUID, dict[str, Any]]:
    """Retorna total pago e quantidade de baixas agrupados por título."""
    if not titulo_ids:
        return {}

    rows = _executar_fetchall(
        conn,
        """
        SELECT
            titulo_id,
            ROUND(COALESCE(SUM(valor_pago), 0), 2) AS total_pago,
            COUNT(*)::int AS quantidade_baixas
        FROM baixas_financeiras
        WHERE titulo_id = ANY(%s)
        GROUP BY titulo_id
        """,
        (list(titulo_ids),),
    )
    return {row["titulo_id"]: row for row in rows}


def inserir_baixa(
    conn: psycopg.Connection,
    *,
    titulo_id: UUID,
    valor_pago: Decimal,
    forma_pagamento: str,
    observacao: str | None,
    usuario_id: UUID,
    ocorrido_em: datetime,
) -> UUID:
    """Insere uma baixa no ledger append-only baixas_financeiras e retorna seu UUID."""
    row = _executar_fetchone(
        conn,
        """
        INSERT INTO baixas_financeiras (
            titulo_id,
            valor_pago,
            forma_pagamento,
            observacao,
            usuario_id,
            ocorrido_em
        )
        VALUES (%s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (
            titulo_id,
            valor_pago,
            forma_pagamento,
            observacao,
            usuario_id,
            ocorrido_em,
        ),
    )
    assert row is not None
    return row["id"]


def cancelar_titulo_db(
    conn: psycopg.Connection,
    titulo_id: UUID,
    *,
    cancelado_por: UUID,
    cancelado_em: datetime,
    motivo_cancelamento: str,
) -> None:
    """Marca um título financeiro como cancelado."""
    row = _executar_fetchone(
        conn,
        """
        UPDATE titulos_financeiros
        SET cancelado_em = %s,
            cancelado_por = %s,
            motivo_cancelamento = %s
        WHERE id = %s
        RETURNING id
        """,
        (cancelado_em, cancelado_por, motivo_cancelamento, titulo_id),
    )
    if row is None:
        raise EntidadeNaoEncontradaError("Título financeiro não encontrado.")


def buscar_titulo_status_por_id(
    conn: psycopg.Connection,
    titulo_id: UUID,
) -> dict[str, Any]:
    """Consulta a view vw_titulos_status para um título específico."""
    query = sql.SQL("SELECT {cols} FROM vw_titulos_status WHERE id = %s").format(
        cols=_colunas_view_status_sql()
    )
    row = _executar_fetchone(conn, query, (titulo_id,))
    if row is None:
        raise EntidadeNaoEncontradaError("Título financeiro não encontrado.")
    return row


def listar_titulos_status_db(
    conn: psycopg.Connection,
    *,
    tipo: str | None = None,
    situacao: str | None = None,
    apenas_atrasados: bool = False,
    natureza: str | None = None,
    origem_tipo: str | None = None,
    origem_id: UUID | None = None,
    vencimento_inicio: date | None = None,
    vencimento_fim: date | None = None,
) -> list[dict[str, Any]]:
    """Lista títulos da view vw_titulos_status aplicando filtros opcionais."""
    condicoes: list[sql.SQL] = []
    params: list[Any] = []

    if tipo is not None:
        condicoes.append(sql.SQL("tipo = %s"))
        params.append(tipo)
    if situacao is not None:
        condicoes.append(sql.SQL("situacao = %s"))
        params.append(situacao)
    if apenas_atrasados:
        condicoes.append(sql.SQL("em_atraso = TRUE"))
    if natureza is not None:
        condicoes.append(sql.SQL("natureza = %s"))
        params.append(natureza)
    if origem_tipo is not None:
        condicoes.append(sql.SQL("origem_tipo = %s"))
        params.append(origem_tipo)
    if origem_id is not None:
        condicoes.append(sql.SQL("origem_id = %s"))
        params.append(origem_id)
    if vencimento_inicio is not None:
        condicoes.append(sql.SQL("data_vencimento >= %s"))
        params.append(vencimento_inicio)
    if vencimento_fim is not None:
        condicoes.append(sql.SQL("data_vencimento <= %s"))
        params.append(vencimento_fim)

    where_sql = (
        sql.SQL(" WHERE ") + sql.SQL(" AND ").join(condicoes) if condicoes else sql.SQL("")
    )
    query = sql.SQL(
        """
        SELECT {cols}
        FROM vw_titulos_status{where}
        ORDER BY
            CASE situacao WHEN 'ABERTO' THEN 0 WHEN 'PAGO' THEN 1 ELSE 2 END,
            em_atraso DESC,
            data_vencimento ASC,
            ocorrido_em DESC,
            id ASC
        """
    ).format(cols=_colunas_view_status_sql(), where=where_sql)
    return _executar_fetchall(conn, query, params)


def listar_baixas_titulo_db(
    conn: psycopg.Connection,
    titulo_id: UUID,
) -> list[dict[str, Any]]:
    """Lista em ordem cronológica (ocorrido_em, seq) as baixas de um título."""
    return _executar_fetchall(
        conn,
        """
        SELECT
            b.id,
            b.seq,
            b.titulo_id,
            b.valor_pago,
            b.forma_pagamento,
            b.observacao,
            b.usuario_id,
            u.nome AS usuario_nome,
            b.ocorrido_em,
            b.registrado_em
        FROM baixas_financeiras b
        JOIN usuarios u ON u.id = b.usuario_id
        WHERE b.titulo_id = %s
        ORDER BY b.ocorrido_em ASC, b.seq ASC
        """,
        (titulo_id,),
    )


def listar_extrato_baixas_db(
    conn: psycopg.Connection,
    *,
    inicio_ts: datetime | None = None,
    fim_exclusivo_ts: datetime | None = None,
    tipo: str | None = None,
) -> list[dict[str, Any]]:
    """Lista extrato cronológico de baixas financeiras usando intervalo sargable."""
    condicoes: list[sql.SQL] = []
    params: list[Any] = []

    if inicio_ts is not None:
        condicoes.append(sql.SQL("b.ocorrido_em >= %s"))
        params.append(inicio_ts)
    if fim_exclusivo_ts is not None:
        condicoes.append(sql.SQL("b.ocorrido_em < %s"))
        params.append(fim_exclusivo_ts)
    if tipo is not None:
        condicoes.append(sql.SQL("t.tipo = %s"))
        params.append(tipo)

    where_sql = (
        sql.SQL(" WHERE ") + sql.SQL(" AND ").join(condicoes) if condicoes else sql.SQL("")
    )
    query = sql.SQL(
        """
        SELECT
            b.id,
            b.seq,
            b.titulo_id,
            t.tipo,
            t.natureza,
            t.descricao AS titulo_descricao,
            t.origem_tipo,
            t.origem_id,
            b.valor_pago,
            b.forma_pagamento,
            b.observacao,
            b.usuario_id,
            u.nome AS usuario_nome,
            b.ocorrido_em,
            b.registrado_em
        FROM baixas_financeiras b
        JOIN titulos_financeiros t ON t.id = b.titulo_id
        JOIN usuarios u ON u.id = b.usuario_id{where}
        ORDER BY b.ocorrido_em ASC, b.seq ASC
        """
    ).format(where=where_sql)
    return _executar_fetchall(conn, query, params)


def obter_resumo_fluxo_caixa_db(
    conn: psycopg.Connection,
    *,
    data_inicio: date,
    data_fim: date,
    inicio_ts: datetime,
    fim_exclusivo_ts: datetime | None,
) -> dict[str, Any]:
    """Agrega caixa realizado no período e carteira em aberto em snapshot único (CTEs)."""
    filtro_fim_sql = (
        sql.SQL(" AND b.ocorrido_em < %s") if fim_exclusivo_ts is not None else sql.SQL("")
    )
    params: list[Any] = [inicio_ts]
    if fim_exclusivo_ts is not None:
        params.append(fim_exclusivo_ts)
    params.extend((data_inicio, data_fim, data_inicio, data_fim))

    query = sql.SQL(
        """
        WITH realizado AS (
            SELECT
                ROUND(COALESCE(SUM(CASE WHEN t.natureza = 'HONORARIO_SERVICO'
                    THEN b.valor_pago ELSE 0 END), 0), 2) AS honorarios_recebidos,
                ROUND(COALESCE(SUM(CASE WHEN t.natureza = 'REPASSE_DUA_ENTRADA'
                    THEN b.valor_pago ELSE 0 END), 0), 2) AS repasse_dua_entradas,
                ROUND(COALESCE(SUM(CASE WHEN t.natureza = 'REPASSE_DUA_SAIDA'
                    THEN b.valor_pago ELSE 0 END), 0), 2) AS repasse_dua_saidas,
                ROUND(COALESCE(SUM(CASE WHEN t.natureza = 'COMPRA_INSUMO'
                    THEN b.valor_pago ELSE 0 END), 0), 2) AS compras_insumos_pagas,
                ROUND(COALESCE(SUM(CASE WHEN t.natureza = 'DESPESA_FIXA_OPERACIONAL'
                    THEN b.valor_pago ELSE 0 END), 0), 2) AS despesas_fixas_pagas,
                ROUND(COALESCE(SUM(CASE WHEN t.natureza = 'ESTORNO_REEMBOLSO'
                    THEN b.valor_pago ELSE 0 END), 0), 2) AS estornos_reembolsos_pagos,
                ROUND(COALESCE(SUM(CASE WHEN t.tipo = 'RECEITA'
                    THEN b.valor_pago ELSE 0 END), 0), 2) AS total_receitas_realizadas,
                ROUND(COALESCE(SUM(CASE WHEN t.tipo = 'DESPESA'
                    THEN b.valor_pago ELSE 0 END), 0), 2) AS total_despesas_realizadas
            FROM baixas_financeiras b
            JOIN titulos_financeiros t ON t.id = b.titulo_id
            WHERE b.ocorrido_em >= %s{filtro_fim}
        ),
        aberto AS (
            SELECT
                ROUND(COALESCE(SUM(CASE WHEN natureza = 'HONORARIO_SERVICO'
                    THEN saldo_aberto ELSE 0 END), 0), 2) AS honorarios_a_receber,
                ROUND(COALESCE(SUM(CASE WHEN natureza = 'REPASSE_DUA_ENTRADA'
                    THEN saldo_aberto ELSE 0 END), 0), 2) AS repasse_dua_a_receber,
                ROUND(COALESCE(SUM(CASE WHEN natureza = 'REPASSE_DUA_SAIDA'
                    THEN saldo_aberto ELSE 0 END), 0), 2) AS repasse_dua_a_pagar,
                ROUND(COALESCE(SUM(CASE WHEN natureza = 'COMPRA_INSUMO'
                    THEN saldo_aberto ELSE 0 END), 0), 2) AS compras_insumos_a_pagar,
                ROUND(COALESCE(SUM(CASE WHEN natureza = 'DESPESA_FIXA_OPERACIONAL'
                    THEN saldo_aberto ELSE 0 END), 0), 2) AS despesas_fixas_a_pagar,
                ROUND(COALESCE(SUM(CASE WHEN natureza = 'ESTORNO_REEMBOLSO'
                    THEN saldo_aberto ELSE 0 END), 0), 2) AS estornos_reembolsos_a_pagar,
                ROUND(COALESCE(SUM(CASE WHEN tipo = 'RECEITA'
                    THEN saldo_aberto ELSE 0 END), 0), 2) AS total_a_receber,
                ROUND(COALESCE(SUM(CASE WHEN tipo = 'DESPESA'
                    THEN saldo_aberto ELSE 0 END), 0), 2) AS total_a_pagar,
                ROUND(COALESCE(SUM(CASE WHEN tipo = 'RECEITA'
                    AND data_vencimento BETWEEN %s AND %s
                    THEN saldo_aberto ELSE 0 END), 0), 2) AS a_receber_vencimento_periodo,
                ROUND(COALESCE(SUM(CASE WHEN tipo = 'DESPESA'
                    AND data_vencimento BETWEEN %s AND %s
                    THEN saldo_aberto ELSE 0 END), 0), 2) AS a_pagar_vencimento_periodo,
                ROUND(COALESCE(SUM(CASE WHEN tipo = 'RECEITA' AND em_atraso
                    THEN saldo_aberto ELSE 0 END), 0), 2) AS a_receber_em_atraso,
                ROUND(COALESCE(SUM(CASE WHEN tipo = 'DESPESA' AND em_atraso
                    THEN saldo_aberto ELSE 0 END), 0), 2) AS a_pagar_em_atraso,
                COUNT(*) FILTER (WHERE tipo = 'RECEITA')::int AS qtd_titulos_abertos_receber,
                COUNT(*) FILTER (WHERE tipo = 'DESPESA')::int AS qtd_titulos_abertos_pagar,
                COUNT(*) FILTER (WHERE tipo = 'RECEITA' AND em_atraso)::int
                    AS qtd_titulos_atrasados_receber,
                COUNT(*) FILTER (WHERE tipo = 'DESPESA' AND em_atraso)::int
                    AS qtd_titulos_atrasados_pagar
            FROM vw_titulos_status
            WHERE situacao = 'ABERTO'
        )
        SELECT
            realizado.honorarios_recebidos,
            realizado.repasse_dua_entradas,
            realizado.repasse_dua_saidas,
            realizado.compras_insumos_pagas,
            realizado.despesas_fixas_pagas,
            realizado.estornos_reembolsos_pagos,
            realizado.total_receitas_realizadas,
            realizado.total_despesas_realizadas,
            aberto.honorarios_a_receber,
            aberto.repasse_dua_a_receber,
            aberto.repasse_dua_a_pagar,
            aberto.compras_insumos_a_pagar,
            aberto.despesas_fixas_a_pagar,
            aberto.estornos_reembolsos_a_pagar,
            aberto.total_a_receber,
            aberto.total_a_pagar,
            aberto.a_receber_vencimento_periodo,
            aberto.a_pagar_vencimento_periodo,
            aberto.a_receber_em_atraso,
            aberto.a_pagar_em_atraso,
            aberto.qtd_titulos_abertos_receber,
            aberto.qtd_titulos_abertos_pagar,
            aberto.qtd_titulos_atrasados_receber,
            aberto.qtd_titulos_atrasados_pagar
        FROM realizado
        CROSS JOIN aberto
        """
    ).format(filtro_fim=filtro_fim_sql)
    row = _executar_fetchone(conn, query, params)
    assert row is not None
    return row
