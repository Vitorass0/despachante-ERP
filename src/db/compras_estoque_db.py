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
    EstoqueInsuficienteError,
    RegraNegocioError,
)

_MENSAGENS_INTEGRIDADE: dict[str, str] = {
    "chk_compra_origem": (
        "Compra avulsa exige local preenchido e sem fornecedor; "
        "compra com fornecedor exige fornecedor válido e sem local avulso."
    ),
    "chk_compra_avista_forma": "Compra paga à vista exige informar a forma de pagamento.",
    "chk_compra_ciclo_vida": "Transição de estado ou timestamps da compra inválidos.",
    "itens_compra_compra_id_insumo_id_key": "Insumo duplicado nos itens da compra.",
    "itens_compra_quantidade_check": "A quantidade do item deve ser maior que zero.",
    "itens_compra_custo_unitario_check": "O custo unitário do item não pode ser negativo.",
    "movimentacoes_estoque_quantidade_check": "A quantidade movimentada deve ser maior que zero.",
    "movimentacoes_estoque_saldo_posterior_check": (
        "Saldo posterior do estoque não pode ser negativo."
    ),
    "chk_mov_aritmetica": "Consistência aritmética da movimentação de estoque violada.",
    "chk_mov_ajuste_motivo": "Motivo é obrigatório para ajustes de inventário.",
}

_COLUNAS_COMPRA: tuple[str, ...] = (
    "id",
    "fornecedor_id",
    "compra_avulsa",
    "local_compra_avulsa",
    "numero_documento",
    "pago_a_vista",
    "forma_pagamento",
    "data_vencimento",
    "valor_total",
    "status",
    "observacao",
    "usuario_id",
    "ocorrido_em",
    "confirmado_em",
    "cancelado_em",
    "cancelado_por",
    "registrado_em",
)


def _colunas_compra_sql(prefixo: str | None = None) -> sql.Composed:
    if prefixo is None:
        return sql.SQL(", ").join(sql.Identifier(col) for col in _COLUNAS_COMPRA)
    return sql.SQL(", ").join(sql.Identifier(prefixo, col) for col in _COLUNAS_COMPRA)


def _traduzir_erro_integridade(
    exc: psycopg.errors.Error,
) -> RegraNegocioError | EstoqueInsuficienteError:
    constraint = getattr(exc.diag, "constraint_name", None) or ""
    if isinstance(exc, psycopg.errors.UniqueViolation):
        mensagem = _MENSAGENS_INTEGRIDADE.get(
            constraint,
            "Registro duplicado em compras ou estoque.",
        )
        return RegraNegocioError(mensagem)
    if isinstance(exc, (psycopg.errors.CheckViolation, psycopg.errors.NotNullViolation)):
        if constraint in (
            "movimentacoes_estoque_saldo_posterior_check",
            "insumos_saldo_atual_check",
        ):
            return EstoqueInsuficienteError(
                "Saldo insuficiente para concluir a movimentação de estoque."
            )
        mensagem = _MENSAGENS_INTEGRIDADE.get(
            constraint,
            "Dados violam uma regra de integridade de compras ou estoque.",
        )
        return RegraNegocioError(mensagem)
    if isinstance(exc, psycopg.errors.ForeignKeyViolation):
        return RegraNegocioError("Referência inválida de fornecedor, insumo ou usuário.")
    if isinstance(exc, psycopg.errors.DataError):
        return RegraNegocioError("Valor informado excede o tamanho ou precisão permitida.")
    if isinstance(exc, psycopg.errors.RaiseException):
        mensagem = getattr(exc.diag, "message_primary", None) or str(exc)
        return RegraNegocioError(mensagem)
    return RegraNegocioError("Dados violam uma regra de integridade de compras ou estoque.")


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


def inserir_compra(
    conn: psycopg.Connection,
    *,
    fornecedor_id: UUID | None,
    compra_avulsa: bool,
    local_compra_avulsa: str | None,
    numero_documento: str | None,
    pago_a_vista: bool,
    forma_pagamento: str | None,
    data_vencimento: date,
    valor_total: Decimal,
    observacao: str | None,
    usuario_id: UUID,
    ocorrido_em: datetime,
) -> UUID:
    """Insere o cabeçalho de uma compra em status ABERTA e retorna seu UUID."""
    row = _executar_fetchone(
        conn,
        """
        INSERT INTO compras (
            fornecedor_id,
            compra_avulsa,
            local_compra_avulsa,
            numero_documento,
            pago_a_vista,
            forma_pagamento,
            data_vencimento,
            valor_total,
            status,
            observacao,
            usuario_id,
            ocorrido_em
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'ABERTA', %s, %s, %s)
        RETURNING id
        """,
        (
            fornecedor_id,
            compra_avulsa,
            local_compra_avulsa,
            numero_documento,
            pago_a_vista,
            forma_pagamento,
            data_vencimento,
            valor_total,
            observacao,
            usuario_id,
            ocorrido_em,
        ),
    )
    assert row is not None
    return row["id"]


def inserir_itens_compra(
    conn: psycopg.Connection,
    compra_id: UUID,
    itens: Sequence[tuple[UUID, Decimal, Decimal]],
) -> None:
    """Insere os itens da compra enquanto ela permanece com status ABERTA."""
    for insumo_id, quantidade, custo_unitario in itens:
        _executar_fetchone(
            conn,
            """
            INSERT INTO itens_compra (compra_id, insumo_id, quantidade, custo_unitario)
            VALUES (%s, %s, %s, %s)
            RETURNING id
            """,
            (compra_id, insumo_id, quantidade, custo_unitario),
        )


def buscar_compra_por_id(
    conn: psycopg.Connection,
    compra_id: UUID,
    *,
    for_update: bool = False,
) -> dict[str, Any]:
    """Busca o registro da compra, adquirindo lock FOR UPDATE quando solicitado."""
    clausula_lock = sql.SQL(" FOR UPDATE") if for_update else sql.SQL("")
    query = sql.SQL("SELECT {cols} FROM compras WHERE id = %s{lock}").format(
        cols=_colunas_compra_sql(),
        lock=clausula_lock,
    )
    row = _executar_fetchone(conn, query, (compra_id,))
    if row is None:
        raise EntidadeNaoEncontradaError("Compra não encontrada.")
    return row


def _consultar_compras_detalhadas_db(
    conn: psycopg.Connection,
    *,
    where_sql: sql.Composed | sql.SQL | None = None,
    params: Sequence[Any] = (),
) -> list[dict[str, Any]]:
    clausula_where = where_sql if where_sql is not None else sql.SQL("")
    query = sql.SQL(
        """
        SELECT
            {cols},
            f.nome_fantasia AS fornecedor_nome,
            u.nome AS usuario_nome,
            uc.nome AS cancelado_por_nome,
            tf.titulo_id,
            tf.titulo_situacao,
            tf.total_pago,
            tf.saldo_aberto
        FROM compras c
        LEFT JOIN fornecedores f ON f.id = c.fornecedor_id
        JOIN usuarios u ON u.id = c.usuario_id
        LEFT JOIN usuarios uc ON uc.id = c.cancelado_por
        LEFT JOIN LATERAL (
            SELECT
                t.id AS titulo_id,
                t.situacao AS titulo_situacao,
                ROUND(t.total_pago, 2) AS total_pago,
                ROUND(t.saldo_aberto, 2) AS saldo_aberto
            FROM vw_titulos_status t
            WHERE t.origem_tipo = 'COMPRA'
              AND t.origem_id = c.id
              AND t.natureza = 'COMPRA_INSUMO'
            ORDER BY t.ocorrido_em DESC
            LIMIT 1
        ) tf ON TRUE{where}
        ORDER BY c.ocorrido_em DESC, c.registrado_em DESC
        """
    ).format(cols=_colunas_compra_sql("c"), where=clausula_where)
    return _executar_fetchall(conn, query, params)


def buscar_compra_detalhada_db(
    conn: psycopg.Connection,
    compra_id: UUID,
) -> dict[str, Any]:
    """Busca compra enriquecida com fornecedor, usuário e situação do título vinculado."""
    rows = _consultar_compras_detalhadas_db(
        conn,
        where_sql=sql.SQL(" WHERE c.id = %s"),
        params=(compra_id,),
    )
    if not rows:
        raise EntidadeNaoEncontradaError("Compra não encontrada.")
    return rows[0]


def listar_itens_compra_db(
    conn: psycopg.Connection,
    compra_id: UUID,
) -> list[dict[str, Any]]:
    """Lista os itens de uma compra em ordem determinística de insumo_id."""
    return _executar_fetchall(
        conn,
        """
        SELECT
            ic.id,
            ic.compra_id,
            ic.insumo_id,
            i.nome AS insumo_nome,
            i.unidade_medida,
            i.localizacao,
            ic.quantidade,
            ic.custo_unitario,
            ic.subtotal
        FROM itens_compra ic
        JOIN insumos i ON i.id = ic.insumo_id
        WHERE ic.compra_id = %s
        ORDER BY ic.insumo_id ASC
        """,
        (compra_id,),
    )


def atualizar_compra_confirmada_db(
    conn: psycopg.Connection,
    compra_id: UUID,
    *,
    confirmado_em: datetime,
    valor_total: Decimal,
) -> None:
    """Atualiza a compra para CONFIRMADA gravando confirmado_em e valor_total."""
    row = _executar_fetchone(
        conn,
        """
        UPDATE compras
        SET status = 'CONFIRMADA',
            confirmado_em = %s,
            valor_total = %s
        WHERE id = %s
        RETURNING id
        """,
        (confirmado_em, valor_total, compra_id),
    )
    if row is None:
        raise EntidadeNaoEncontradaError("Compra não encontrada.")


def atualizar_compra_cancelada_db(
    conn: psycopg.Connection,
    compra_id: UUID,
    *,
    cancelado_em: datetime,
    cancelado_por: UUID,
    observacao: str | None,
) -> None:
    """Atualiza a compra para CANCELADA gravando cancelado_em, cancelado_por e observação."""
    row = _executar_fetchone(
        conn,
        """
        UPDATE compras
        SET status = 'CANCELADA',
            cancelado_em = %s,
            cancelado_por = %s,
            observacao = %s
        WHERE id = %s
        RETURNING id
        """,
        (cancelado_em, cancelado_por, observacao, compra_id),
    )
    if row is None:
        raise EntidadeNaoEncontradaError("Compra não encontrada.")


def listar_compras_db(
    conn: psycopg.Connection,
    *,
    status: str | None = None,
    compra_avulsa: bool | None = None,
) -> list[dict[str, Any]]:
    """Lista compras com fornecedor, responsável e resumo do título financeiro."""
    condicoes: list[sql.SQL] = []
    params: list[Any] = []

    if status is not None:
        condicoes.append(sql.SQL("c.status = %s"))
        params.append(status)
    if compra_avulsa is not None:
        condicoes.append(sql.SQL("c.compra_avulsa = %s"))
        params.append(compra_avulsa)

    where_sql = (
        sql.SQL(" WHERE ") + sql.SQL(" AND ").join(condicoes) if condicoes else sql.SQL("")
    )
    return _consultar_compras_detalhadas_db(conn, where_sql=where_sql, params=params)


def buscar_insumos_por_ids(
    conn: psycopg.Connection,
    insumo_ids: Sequence[UUID],
    *,
    for_update: bool = False,
) -> dict[UUID, dict[str, Any]]:
    """Busca insumos por UUIDs, opcionalmente adquirindo lock FOR UPDATE em ordem id ASC."""
    ids_ordenados = sorted(set(insumo_ids))
    if not ids_ordenados:
        return {}
    clausula_lock = sql.SQL(" FOR UPDATE") if for_update else sql.SQL("")
    query = sql.SQL(
        """
        SELECT
            id,
            nome,
            categoria,
            unidade_medida,
            localizacao,
            saldo_atual,
            estoque_minimo,
            custo_medio_atual,
            ativo
        FROM insumos
        WHERE id = ANY(%s)
        ORDER BY id ASC{lock}
        """
    ).format(lock=clausula_lock)
    rows = _executar_fetchall(conn, query, (ids_ordenados,))
    return {row["id"]: row for row in rows}


def travar_insumos_por_ids(
    conn: psycopg.Connection,
    insumo_ids: Sequence[UUID],
) -> dict[UUID, dict[str, Any]]:
    """Adquire lock FOR UPDATE nos insumos em ordem determinística (id ASC)."""
    return buscar_insumos_por_ids(conn, insumo_ids, for_update=True)


def obter_ultimo_ocorrido_insumos_db(
    conn: psycopg.Connection,
    insumo_ids: Sequence[UUID],
) -> dict[UUID, datetime]:
    """Retorna o maior ocorrido_em registrado no ledger para cada insumo informado."""
    ids_ordenados = sorted(set(insumo_ids))
    if not ids_ordenados:
        return {}
    rows = _executar_fetchall(
        conn,
        """
        SELECT insumo_id, MAX(ocorrido_em) AS ultimo_ocorrido_em
        FROM movimentacoes_estoque
        WHERE insumo_id = ANY(%s)
        GROUP BY insumo_id
        """,
        (ids_ordenados,),
    )
    return {
        row["insumo_id"]: row["ultimo_ocorrido_em"]
        for row in rows
        if row["ultimo_ocorrido_em"] is not None
    }


def atualizar_saldo_e_custo_insumo_db(
    conn: psycopg.Connection,
    insumo_id: UUID,
    *,
    saldo_atual: Decimal,
    custo_medio_atual: Decimal | None = None,
    atualizado_por: UUID,
    atualizado_em: datetime,
) -> None:
    """Atualiza saldo_atual (e opcionalmente custo_medio_atual) do insumo travado."""
    if custo_medio_atual is not None:
        row = _executar_fetchone(
            conn,
            """
            UPDATE insumos
            SET saldo_atual = %s,
                custo_medio_atual = %s,
                atualizado_por = %s,
                atualizado_em = %s
            WHERE id = %s
            RETURNING id
            """,
            (saldo_atual, custo_medio_atual, atualizado_por, atualizado_em, insumo_id),
        )
    else:
        row = _executar_fetchone(
            conn,
            """
            UPDATE insumos
            SET saldo_atual = %s,
                atualizado_por = %s,
                atualizado_em = %s
            WHERE id = %s
            RETURNING id
            """,
            (saldo_atual, atualizado_por, atualizado_em, insumo_id),
        )
    if row is None:
        raise EntidadeNaoEncontradaError("Insumo não encontrado.")


def inserir_movimentacao_estoque_db(
    conn: psycopg.Connection,
    *,
    insumo_id: UUID,
    tipo: str,
    quantidade: Decimal,
    custo_unitario_momento: Decimal,
    saldo_anterior: Decimal,
    saldo_posterior: Decimal,
    origem_tipo: str,
    origem_id: UUID | None,
    motivo: str | None,
    usuario_id: UUID,
    ocorrido_em: datetime,
) -> UUID:
    """Insere um registro imutável no ledger movimentacoes_estoque e retorna seu UUID."""
    row = _executar_fetchone(
        conn,
        """
        INSERT INTO movimentacoes_estoque (
            insumo_id,
            tipo,
            quantidade,
            custo_unitario_momento,
            saldo_anterior,
            saldo_posterior,
            origem_tipo,
            origem_id,
            motivo,
            usuario_id,
            ocorrido_em
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (
            insumo_id,
            tipo,
            quantidade,
            custo_unitario_momento,
            saldo_anterior,
            saldo_posterior,
            origem_tipo,
            origem_id,
            motivo,
            usuario_id,
            ocorrido_em,
        ),
    )
    assert row is not None
    return row["id"]


def listar_posicao_estoque_db(
    conn: psycopg.Connection,
    *,
    apenas_criticos: bool = False,
    apenas_ativos: bool = True,
) -> list[dict[str, Any]]:
    """Lista posição atual de estoque dos insumos com indicador de criticidade."""
    condicoes: list[sql.SQL] = []
    if apenas_ativos:
        condicoes.append(sql.SQL("ativo = TRUE"))
    if apenas_criticos:
        condicoes.append(sql.SQL("saldo_atual <= estoque_minimo"))

    where_sql = (
        sql.SQL(" WHERE ") + sql.SQL(" AND ").join(condicoes) if condicoes else sql.SQL("")
    )
    query = sql.SQL(
        """
        SELECT
            id,
            nome,
            categoria,
            unidade_medida,
            localizacao,
            saldo_atual,
            estoque_minimo,
            custo_medio_atual,
            ativo,
            (saldo_atual <= estoque_minimo) AS estoque_critico,
            ROUND(saldo_atual * custo_medio_atual, 2) AS valor_estoque,
            atualizado_em
        FROM insumos{where}
        ORDER BY (saldo_atual <= estoque_minimo) DESC, nome ASC
        """
    ).format(where=where_sql)
    return _executar_fetchall(conn, query, ())


def listar_extrato_estoque_db(
    conn: psycopg.Connection,
    *,
    insumo_id: UUID | None = None,
) -> list[dict[str, Any]]:
    """Lista extrato cronológico (ocorrido_em, seq) do ledger de movimentações."""
    condicoes: list[sql.SQL] = []
    params: list[Any] = []
    if insumo_id is not None:
        condicoes.append(sql.SQL("m.insumo_id = %s"))
        params.append(insumo_id)

    where_sql = (
        sql.SQL(" WHERE ") + sql.SQL(" AND ").join(condicoes) if condicoes else sql.SQL("")
    )
    query = sql.SQL(
        """
        SELECT
            m.id,
            m.seq,
            m.insumo_id,
            i.nome AS insumo_nome,
            i.unidade_medida,
            i.localizacao,
            m.tipo,
            m.quantidade,
            m.custo_unitario_momento,
            m.saldo_anterior,
            m.saldo_posterior,
            m.origem_tipo,
            m.origem_id,
            m.motivo,
            m.usuario_id,
            u.nome AS usuario_nome,
            m.ocorrido_em,
            m.registrado_em
        FROM movimentacoes_estoque m
        JOIN insumos i ON i.id = m.insumo_id
        JOIN usuarios u ON u.id = m.usuario_id{where}
        ORDER BY m.ocorrido_em ASC, m.seq ASC
        """
    ).format(where=where_sql)
    return _executar_fetchall(conn, query, params)
