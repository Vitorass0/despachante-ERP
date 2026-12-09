from __future__ import annotations

import re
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
    VagaEsgotadaError,
)

_MENSAGENS_INTEGRIDADE: dict[str, str] = {
    "agenda_vagas_data_atendimento_turno_key": "Já existe vaga cadastrada para esta data e turno.",
    "agenda_vagas_capacidade_maxima_check": "A capacidade máxima da vaga deve ser maior que zero.",
    "chk_vagas_capacidade": "Não há vagas disponíveis suficientes para este turno.",
    "chk_venda_desconto": "O desconto não pode ultrapassar o valor dos honorários.",
    "chk_venda_ciclo_vida": "Estado ou timestamps do ciclo de vida da venda inválidos.",
    "ordens_servico_venda_id_key": "Já existe uma Ordem de Serviço vinculada a esta venda.",
    "chk_os_pendencia_motivo": (
        "Motivo de pendência deve estar preenchido exclusivamente em PENDENCIA_DETRAN."
    ),
    "chk_os_conclusao_data": (
        "Data de conclusão deve ser informada exclusivamente no status CONCLUIDO."
    ),
    "chk_os_dua": "Indicador de repasse DUA inconsistente com valor_dua_real.",
    "chk_os_protocolo": (
        "Número de protocolo Detran-PE é obrigatório para protocolar ou concluir a OS."
    ),
    "chk_hist_os_pendencia": (
        "Histórico com status PENDENCIA_DETRAN exige motivo_pendencia preenchido."
    ),
}

_COLUNAS_VAGA: tuple[str, ...] = (
    "id",
    "data_atendimento",
    "turno",
    "capacidade_maxima",
    "vagas_ocupadas",
    "criado_por",
    "registrado_em",
    "atualizado_por",
    "atualizado_em",
)

_COLUNAS_VENDA: tuple[str, ...] = (
    "id",
    "codigo_venda",
    "cliente_id",
    "papel_cliente",
    "veiculo_id",
    "servico_id",
    "agenda_vaga_id",
    "valor_honorarios",
    "valor_taxas_detran",
    "valor_desconto",
    "valor_total",
    "data_vencimento_recebimento",
    "status_venda",
    "motivo_cancelamento",
    "usuario_id",
    "ocorrido_em",
    "contratado_em",
    "cancelado_em",
    "cancelado_por",
    "registrado_em",
)

_COLUNAS_OS: tuple[str, ...] = (
    "id",
    "venda_id",
    "numero_protocolo_detran",
    "status_atual",
    "motivo_pendencia",
    "valor_dua_real",
    "data_prazo_sla",
    "data_conclusao",
    "insumos_baixados",
    "dua_repassada",
    "responsavel_id",
    "observacoes",
    "ocorrido_em",
    "registrado_em",
)


def _colunas_sql(colunas: tuple[str, ...], prefixo: str | None = None) -> sql.Composed:
    if prefixo is None:
        return sql.SQL(", ").join(sql.Identifier(col) for col in colunas)
    return sql.SQL(", ").join(sql.Identifier(prefixo, col) for col in colunas)


def _escapar_like(texto: str) -> str:
    escapado = texto.replace("!", "!!").replace("%", "!%").replace("_", "!_")
    return f"%{escapado}%"


def _padrao_alnum(busca: str) -> str:
    limpo = re.sub(r"[\s.\-/]", "", busca.strip())
    return _escapar_like(limpo) if limpo else _escapar_like(busca.strip())


def _traduzir_erro_integridade(
    exc: psycopg.errors.Error,
) -> RegraNegocioError | VagaEsgotadaError:
    constraint = getattr(exc.diag, "constraint_name", None) or ""
    if isinstance(exc, psycopg.errors.UniqueViolation):
        mensagem = _MENSAGENS_INTEGRIDADE.get(
            constraint,
            "Registro duplicado em vendas, agenda ou ordem de serviço.",
        )
        return RegraNegocioError(mensagem)
    if isinstance(exc, (psycopg.errors.CheckViolation, psycopg.errors.NotNullViolation)):
        if constraint == "chk_vagas_capacidade":
            return VagaEsgotadaError(_MENSAGENS_INTEGRIDADE[constraint])
        mensagem = _MENSAGENS_INTEGRIDADE.get(
            constraint,
            "Dados violam uma regra de integridade de vendas, agenda ou operacional.",
        )
        return RegraNegocioError(mensagem)
    if isinstance(exc, psycopg.errors.ForeignKeyViolation):
        return RegraNegocioError(
            "Referência inválida de cliente, veículo, serviço, vaga ou usuário."
        )
    if isinstance(exc, psycopg.errors.DataError):
        return RegraNegocioError("Valor informado excede o tamanho ou limite permitido.")
    if isinstance(exc, psycopg.errors.RaiseException):
        mensagem = getattr(exc.diag, "message_primary", None) or str(exc)
        return RegraNegocioError(mensagem)
    return RegraNegocioError("Dados violam uma regra de integridade operacional.")


def _executar_fetchone(
    conn: psycopg.Connection,
    query: sql.Composable | str,
    params: Sequence[Any] | dict[str, Any] = (),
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
    params: Sequence[Any] | dict[str, Any] = (),
) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(query, params).fetchall()
        return [dict(row) for row in rows]


# ---------------------------------------------------------------------------
# Agenda de Vagas
# ---------------------------------------------------------------------------


def buscar_vaga_por_data_turno(
    conn: psycopg.Connection,
    *,
    data_atendimento: date,
    turno: str,
    for_update: bool = False,
) -> dict[str, Any] | None:
    """Busca vaga por (data_atendimento, turno), opcionalmente adquirindo FOR UPDATE."""
    lock_sql = sql.SQL(" FOR UPDATE") if for_update else sql.SQL("")
    query = sql.SQL(
        """
        SELECT
            {cols},
            (capacidade_maxima - vagas_ocupadas) AS vagas_livres
        FROM agenda_vagas
        WHERE data_atendimento = %s AND turno = %s{lock}
        """
    ).format(cols=_colunas_sql(_COLUNAS_VAGA), lock=lock_sql)
    return _executar_fetchone(conn, query, (data_atendimento, turno))


def buscar_vaga_por_id(
    conn: psycopg.Connection,
    vaga_id: UUID,
    *,
    for_update: bool = False,
) -> dict[str, Any]:
    """Busca vaga da agenda por UUID, opcionalmente adquirindo FOR UPDATE."""
    lock_sql = sql.SQL(" FOR UPDATE") if for_update else sql.SQL("")
    query = sql.SQL(
        """
        SELECT
            {cols},
            (capacidade_maxima - vagas_ocupadas) AS vagas_livres
        FROM agenda_vagas
        WHERE id = %s{lock}
        """
    ).format(cols=_colunas_sql(_COLUNAS_VAGA), lock=lock_sql)
    row = _executar_fetchone(conn, query, (vaga_id,))
    if row is None:
        raise EntidadeNaoEncontradaError("Vaga de agenda não encontrada.")
    return row


def inserir_vaga_db(
    conn: psycopg.Connection,
    *,
    data_atendimento: date,
    turno: str,
    capacidade_maxima: int,
    criado_por: UUID,
) -> UUID | None:
    """Tenta inserir uma vaga na agenda, retornando o UUID ou None em conflito concorrente."""
    row = _executar_fetchone(
        conn,
        """
        INSERT INTO agenda_vagas (data_atendimento, turno, capacidade_maxima, criado_por)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (data_atendimento, turno) DO NOTHING
        RETURNING id
        """,
        (data_atendimento, turno, capacidade_maxima, criado_por),
    )
    return row["id"] if row is not None else None


def atualizar_capacidade_vaga_db(
    conn: psycopg.Connection,
    vaga_id: UUID,
    *,
    capacidade_maxima: int,
    atualizado_por: UUID,
    atualizado_em: datetime,
) -> UUID:
    """Atualiza a capacidade máxima de uma vaga já travada."""
    row = _executar_fetchone(
        conn,
        """
        UPDATE agenda_vagas
        SET capacidade_maxima = %s,
            atualizado_por = %s,
            atualizado_em = %s
        WHERE id = %s
        RETURNING id
        """,
        (capacidade_maxima, atualizado_por, atualizado_em, vaga_id),
    )
    if row is None:
        raise EntidadeNaoEncontradaError("Vaga de agenda não encontrada.")
    return row["id"]


def atualizar_ocupacao_vaga_db(
    conn: psycopg.Connection,
    vaga_id: UUID,
    *,
    vagas_ocupadas: int,
    atualizado_por: UUID,
    atualizado_em: datetime,
) -> None:
    """Atualiza vagas_ocupadas de uma vaga já travada."""
    row = _executar_fetchone(
        conn,
        """
        UPDATE agenda_vagas
        SET vagas_ocupadas = %s,
            atualizado_por = %s,
            atualizado_em = %s
        WHERE id = %s
        RETURNING id
        """,
        (vagas_ocupadas, atualizado_por, atualizado_em, vaga_id),
    )
    if row is None:
        raise EntidadeNaoEncontradaError("Vaga de agenda não encontrada.")


def listar_vagas_db(
    conn: psycopg.Connection,
    *,
    data_inicio: date | None = None,
    data_fim: date | None = None,
    apenas_com_saldo: bool = False,
) -> list[dict[str, Any]]:
    """Lista vagas da agenda ordenadas por data e turno (MANHA antes de TARDE)."""
    condicoes: list[sql.SQL] = []
    params: list[Any] = []

    if data_inicio is not None:
        condicoes.append(sql.SQL("data_atendimento >= %s"))
        params.append(data_inicio)
    if data_fim is not None:
        condicoes.append(sql.SQL("data_atendimento <= %s"))
        params.append(data_fim)
    if apenas_com_saldo:
        condicoes.append(sql.SQL("vagas_ocupadas < capacidade_maxima"))

    where_sql = sql.SQL(" WHERE ") + sql.SQL(" AND ").join(condicoes) if condicoes else sql.SQL("")
    query = sql.SQL(
        """
        SELECT
            {cols},
            (capacidade_maxima - vagas_ocupadas) AS vagas_livres
        FROM agenda_vagas{where}
        ORDER BY data_atendimento ASC, CASE turno WHEN 'MANHA' THEN 0 ELSE 1 END ASC
        """
    ).format(cols=_colunas_sql(_COLUNAS_VAGA), where=where_sql)
    return _executar_fetchall(conn, query, params)


# ---------------------------------------------------------------------------
# Vendas / Contratos
# ---------------------------------------------------------------------------


def inserir_venda_orcamento_db(
    conn: psycopg.Connection,
    *,
    cliente_id: UUID,
    papel_cliente: str,
    veiculo_id: UUID,
    servico_id: UUID,
    agenda_vaga_id: UUID | None,
    valor_honorarios: Decimal,
    valor_taxas_detran: Decimal,
    valor_desconto: Decimal,
    data_vencimento_recebimento: date,
    usuario_id: UUID,
    ocorrido_em: datetime,
) -> UUID:
    """Insere um contrato em status ORCAMENTO e retorna seu UUID."""
    row = _executar_fetchone(
        conn,
        """
        INSERT INTO vendas_contratos (
            cliente_id,
            papel_cliente,
            veiculo_id,
            servico_id,
            agenda_vaga_id,
            valor_honorarios,
            valor_taxas_detran,
            valor_desconto,
            data_vencimento_recebimento,
            status_venda,
            usuario_id,
            ocorrido_em
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'ORCAMENTO', %s, %s)
        RETURNING id
        """,
        (
            cliente_id,
            papel_cliente,
            veiculo_id,
            servico_id,
            agenda_vaga_id,
            valor_honorarios,
            valor_taxas_detran,
            valor_desconto,
            data_vencimento_recebimento,
            usuario_id,
            ocorrido_em,
        ),
    )
    assert row is not None
    return row["id"]


def buscar_venda_por_id(
    conn: psycopg.Connection,
    venda_id: UUID,
    *,
    for_update: bool = False,
) -> dict[str, Any]:
    """Busca registro de vendas_contratos, opcionalmente adquirindo FOR UPDATE."""
    lock_sql = sql.SQL(" FOR UPDATE") if for_update else sql.SQL("")
    query = sql.SQL("SELECT {cols} FROM vendas_contratos WHERE id = %s{lock}").format(
        cols=_colunas_sql(_COLUNAS_VENDA),
        lock=lock_sql,
    )
    row = _executar_fetchone(conn, query, (venda_id,))
    if row is None:
        raise EntidadeNaoEncontradaError("Venda / orçamento não encontrado.")
    return row


def atualizar_venda_contratada_db(
    conn: psycopg.Connection,
    venda_id: UUID,
    *,
    contratado_em: datetime,
) -> None:
    """Marca a venda como CONTRATADO gravando contratado_em."""
    row = _executar_fetchone(
        conn,
        """
        UPDATE vendas_contratos
        SET status_venda = 'CONTRATADO',
            contratado_em = %s
        WHERE id = %s
        RETURNING id
        """,
        (contratado_em, venda_id),
    )
    if row is None:
        raise EntidadeNaoEncontradaError("Venda / orçamento não encontrado.")


def atualizar_venda_cancelada_db(
    conn: psycopg.Connection,
    venda_id: UUID,
    *,
    motivo_cancelamento: str,
    cancelado_em: datetime,
    cancelado_por: UUID,
) -> None:
    """Marca a venda como CANCELADO com motivo e auditoria."""
    row = _executar_fetchone(
        conn,
        """
        UPDATE vendas_contratos
        SET status_venda = 'CANCELADO',
            motivo_cancelamento = %s,
            cancelado_em = %s,
            cancelado_por = %s
        WHERE id = %s
        RETURNING id
        """,
        (motivo_cancelamento, cancelado_em, cancelado_por, venda_id),
    )
    if row is None:
        raise EntidadeNaoEncontradaError("Venda / orçamento não encontrado.")


def _consultar_vendas_detalhadas_db(
    conn: psycopg.Connection,
    *,
    where_sql: sql.Composed | sql.SQL | None = None,
    params: Sequence[Any] = (),
) -> list[dict[str, Any]]:
    clausula_where = where_sql if where_sql is not None else sql.SQL("")
    query = sql.SQL(
        """
        SELECT
            {cols_venda},
            (v.valor_honorarios - v.valor_desconto) AS valor_honorarios_liquido,
            c.nome_razao_social AS cliente_nome,
            c.cpf_cnpj AS cliente_cpf_cnpj,
            c.telefone AS cliente_telefone,
            ve.marca_modelo AS veiculo_marca_modelo,
            ve.placa AS veiculo_placa,
            ve.chassi AS veiculo_chassi,
            ve.renavam AS veiculo_renavam,
            s.nome AS servico_nome,
            s.sla_dias_corridos AS servico_sla_dias,
            s.exige_vistoria AS servico_exige_vistoria,
            ag.data_atendimento AS agenda_data,
            ag.turno AS agenda_turno,
            os.id AS os_id,
            os.status_atual AS os_status_atual,
            os.data_prazo_sla AS os_data_prazo_sla,
            os.numero_protocolo_detran AS os_numero_protocolo_detran,
            os.dua_repassada AS os_dua_repassada,
            os.valor_dua_real AS os_valor_dua_real,
            u.nome AS usuario_nome,
            uc.nome AS cancelado_por_nome,
            fin.total_receita_pago,
            fin.total_baixas_vinculadas
        FROM vendas_contratos v
        JOIN clientes c ON c.id = v.cliente_id
        JOIN veiculos ve ON ve.id = v.veiculo_id
        JOIN catalogo_servicos s ON s.id = v.servico_id
        LEFT JOIN agenda_vagas ag ON ag.id = v.agenda_vaga_id
        LEFT JOIN ordens_servico os ON os.venda_id = v.id
        JOIN usuarios u ON u.id = v.usuario_id
        LEFT JOIN usuarios uc ON uc.id = v.cancelado_por
        LEFT JOIN LATERAL (
            SELECT
                ROUND(
                    COALESCE(SUM(t.total_pago) FILTER (WHERE t.origem_tipo = 'VENDA'), 0), 2
                ) AS total_receita_pago,
                ROUND(COALESCE(SUM(t.total_pago), 0), 2) AS total_baixas_vinculadas
            FROM vw_titulos_status t
            WHERE t.situacao <> 'CANCELADO'
              AND (
                  (t.origem_tipo = 'VENDA' AND t.origem_id = v.id)
                  OR (os.id IS NOT NULL AND t.origem_tipo = 'ORDEM_SERVICO' AND t.origem_id = os.id)
              )
        ) fin ON TRUE{where}
        ORDER BY v.ocorrido_em DESC, v.codigo_venda DESC
        """
    ).format(cols_venda=_colunas_sql(_COLUNAS_VENDA, "v"), where=clausula_where)
    return _executar_fetchall(conn, query, params)


def buscar_venda_detalhada_db(conn: psycopg.Connection, venda_id: UUID) -> dict[str, Any]:
    """Busca venda enriquecida com cliente, veículo, serviço, agenda, OS e financeiro."""
    rows = _consultar_vendas_detalhadas_db(
        conn,
        where_sql=sql.SQL(" WHERE v.id = %s"),
        params=(venda_id,),
    )
    if not rows:
        raise EntidadeNaoEncontradaError("Venda / orçamento não encontrado.")
    return rows[0]


def listar_vendas_db(
    conn: psycopg.Connection,
    *,
    status_venda: str | None = None,
    busca: str | None = None,
) -> list[dict[str, Any]]:
    """Lista orçamentos e contratos aplicando filtros opcionais de status e busca."""
    condicoes: list[sql.SQL] = []
    params: list[Any] = []

    if status_venda is not None:
        condicoes.append(sql.SQL("v.status_venda = %s"))
        params.append(status_venda)
    if busca and busca.strip():
        termo = _escapar_like(busca.strip())
        termo_alnum = _padrao_alnum(busca)
        condicoes.append(
            sql.SQL(
                "("
                "('#' || v.codigo_venda::text) ILIKE %s ESCAPE '!' "
                "OR c.nome_razao_social ILIKE %s ESCAPE '!' "
                "OR c.cpf_cnpj ILIKE %s ESCAPE '!' "
                "OR ve.chassi ILIKE %s ESCAPE '!' "
                "OR COALESCE(ve.placa, '') ILIKE %s ESCAPE '!' "
                "OR s.nome ILIKE %s ESCAPE '!'"
                ")"
            )
        )
        params.extend([termo, termo, termo_alnum, termo_alnum, termo_alnum, termo])

    where_sql = sql.SQL(" WHERE ") + sql.SQL(" AND ").join(condicoes) if condicoes else sql.SQL("")
    return _consultar_vendas_detalhadas_db(conn, where_sql=where_sql, params=params)


# ---------------------------------------------------------------------------
# Ordens de Serviço e Histórico
# ---------------------------------------------------------------------------


def inserir_ordem_servico_db(
    conn: psycopg.Connection,
    *,
    venda_id: UUID,
    status_atual: str,
    data_prazo_sla: date,
    responsavel_id: UUID,
    ocorrido_em: datetime,
) -> UUID:
    """Cria a Ordem de Serviço vinculada à venda contratada e retorna seu UUID."""
    row = _executar_fetchone(
        conn,
        """
        INSERT INTO ordens_servico (
            venda_id,
            status_atual,
            data_prazo_sla,
            insumos_baixados,
            dua_repassada,
            responsavel_id,
            ocorrido_em
        )
        VALUES (%s, %s, %s, FALSE, FALSE, %s, %s)
        RETURNING id
        """,
        (venda_id, status_atual, data_prazo_sla, responsavel_id, ocorrido_em),
    )
    assert row is not None
    return row["id"]


def inserir_historico_os_db(
    conn: psycopg.Connection,
    *,
    ordem_servico_id: UUID,
    status_anterior: str | None,
    status_novo: str,
    motivo_pendencia: str | None,
    observacao: str | None,
    usuario_id: UUID,
    ocorrido_em: datetime,
) -> UUID:
    """Insere um evento imutável no ledger historico_status_os."""
    row = _executar_fetchone(
        conn,
        """
        INSERT INTO historico_status_os (
            ordem_servico_id,
            status_anterior,
            status_novo,
            motivo_pendencia,
            observacao,
            usuario_id,
            ocorrido_em
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (
            ordem_servico_id,
            status_anterior,
            status_novo,
            motivo_pendencia,
            observacao,
            usuario_id,
            ocorrido_em,
        ),
    )
    assert row is not None
    return row["id"]


def obter_venda_id_por_os_id(conn: psycopg.Connection, os_id: UUID) -> UUID:
    """Lê o venda_id de uma OS sem adquirir lock, permitindo travar a venda primeiro."""
    row = _executar_fetchone(
        conn,
        "SELECT venda_id FROM ordens_servico WHERE id = %s",
        (os_id,),
    )
    if row is None:
        raise EntidadeNaoEncontradaError("Ordem de serviço não encontrada.")
    return row["venda_id"]


def buscar_os_por_id(
    conn: psycopg.Connection,
    os_id: UUID,
    *,
    for_update: bool = False,
) -> dict[str, Any]:
    """Busca Ordem de Serviço por UUID, opcionalmente adquirindo FOR UPDATE."""
    lock_sql = sql.SQL(" FOR UPDATE") if for_update else sql.SQL("")
    query = sql.SQL("SELECT {cols} FROM ordens_servico WHERE id = %s{lock}").format(
        cols=_colunas_sql(_COLUNAS_OS),
        lock=lock_sql,
    )
    row = _executar_fetchone(conn, query, (os_id,))
    if row is None:
        raise EntidadeNaoEncontradaError("Ordem de serviço não encontrada.")
    return row


def buscar_os_por_venda_id(
    conn: psycopg.Connection,
    venda_id: UUID,
    *,
    for_update: bool = False,
) -> dict[str, Any]:
    """Busca Ordem de Serviço por venda_id, opcionalmente adquirindo FOR UPDATE."""
    lock_sql = sql.SQL(" FOR UPDATE") if for_update else sql.SQL("")
    query = sql.SQL("SELECT {cols} FROM ordens_servico WHERE venda_id = %s{lock}").format(
        cols=_colunas_sql(_COLUNAS_OS),
        lock=lock_sql,
    )
    row = _executar_fetchone(conn, query, (venda_id,))
    if row is None:
        raise EntidadeNaoEncontradaError("Ordem de serviço vinculada à venda não encontrada.")
    return row


def obter_ultimo_ocorrido_os_db(conn: psycopg.Connection, os_id: UUID) -> datetime | None:
    """Retorna o maior ocorrido_em do histórico da OS para validação de monotonicidade."""
    row = _executar_fetchone(
        conn,
        """
        SELECT MAX(ocorrido_em) AS ultimo_ocorrido_em
        FROM historico_status_os
        WHERE ordem_servico_id = %s
        """,
        (os_id,),
    )
    return row["ultimo_ocorrido_em"] if row is not None else None


# Vistoria válida: existe passagem por EM_VISTORIA sem uma reprovação posterior. Equivale a
# "o último EM_VISTORIA (ocorrido_em, seq) é posterior à última PENDENCIA_DETRAN com motivo
# REPROVACAO_VISTORIA, ou não há reprovação". `{os_ref}` é a expressão do id da OS.
_SQL_VISTORIA_VALIDA = """
EXISTS (
    SELECT 1
    FROM historico_status_os hv
    WHERE hv.ordem_servico_id = {os_ref}
      AND hv.status_novo = 'EM_VISTORIA'
      AND NOT EXISTS (
          SELECT 1
          FROM historico_status_os hr
          WHERE hr.ordem_servico_id = hv.ordem_servico_id
            AND hr.status_novo = 'PENDENCIA_DETRAN'
            AND hr.motivo_pendencia = 'REPROVACAO_VISTORIA'
            AND (hr.ocorrido_em, hr.seq) > (hv.ocorrido_em, hv.seq)
      )
)
"""


def verificar_passagem_vistoria_db(conn: psycopg.Connection, os_id: UUID) -> bool:
    """Verifica no histórico imutável se a OS possui vistoria válida (não reprovada depois)."""
    row = _executar_fetchone(
        conn,
        "SELECT " + _SQL_VISTORIA_VALIDA.format(os_ref="%s") + " AS passou",
        (os_id,),
    )
    return bool(row and row["passou"])


def registrar_repasse_dua_os_db(
    conn: psycopg.Connection,
    os_id: UUID,
    *,
    valor_dua_real: Decimal,
) -> None:
    """Grava valor_dua_real e marca dua_repassada = TRUE na OS travada."""
    row = _executar_fetchone(
        conn,
        """
        UPDATE ordens_servico
        SET valor_dua_real = %s,
            dua_repassada = TRUE
        WHERE id = %s
        RETURNING id
        """,
        (valor_dua_real, os_id),
    )
    if row is None:
        raise EntidadeNaoEncontradaError("Ordem de serviço não encontrada.")


def atualizar_status_os_db(
    conn: psycopg.Connection,
    os_id: UUID,
    *,
    status_atual: str,
    motivo_pendencia: str | None,
    numero_protocolo_detran: str | None,
    data_conclusao: datetime | None,
    insumos_baixados: bool,
) -> None:
    """Atualiza estado consolidado da OS após transição validada."""
    row = _executar_fetchone(
        conn,
        """
        UPDATE ordens_servico
        SET status_atual = %s,
            motivo_pendencia = %s,
            numero_protocolo_detran = %s,
            data_conclusao = %s,
            insumos_baixados = %s
        WHERE id = %s
        RETURNING id
        """,
        (
            status_atual,
            motivo_pendencia,
            numero_protocolo_detran,
            data_conclusao,
            insumos_baixados,
            os_id,
        ),
    )
    if row is None:
        raise EntidadeNaoEncontradaError("Ordem de serviço não encontrada.")


def listar_historico_os_db(conn: psycopg.Connection, os_id: UUID) -> list[dict[str, Any]]:
    """Lista a linha do tempo imutável da OS em ordem canônica (ocorrido_em, seq)."""
    return _executar_fetchall(
        conn,
        """
        SELECT
            h.id,
            h.seq,
            h.ordem_servico_id,
            h.status_anterior,
            h.status_novo,
            h.motivo_pendencia,
            h.observacao,
            h.usuario_id,
            u.nome AS usuario_nome,
            h.ocorrido_em,
            h.registrado_em
        FROM historico_status_os h
        JOIN usuarios u ON u.id = h.usuario_id
        WHERE h.ordem_servico_id = %s
        ORDER BY h.ocorrido_em ASC, h.seq ASC
        """,
        (os_id,),
    )


def _consultar_os_detalhadas_db(
    conn: psycopg.Connection,
    *,
    data_referencia: date,
    where_sql: sql.Composed | sql.SQL | None = None,
    params: Sequence[Any] = (),
) -> list[dict[str, Any]]:
    clausula_where = where_sql if where_sql is not None else sql.SQL("")
    query = sql.SQL(
        """
        SELECT
            {cols_os},
            v.codigo_venda,
            v.papel_cliente,
            v.valor_honorarios,
            v.valor_taxas_detran,
            v.valor_desconto,
            v.valor_total,
            v.status_venda,
            c.id AS cliente_id,
            c.nome_razao_social AS cliente_nome,
            c.cpf_cnpj AS cliente_cpf_cnpj,
            c.telefone AS cliente_telefone,
            ve.id AS veiculo_id,
            ve.marca_modelo AS veiculo_marca_modelo,
            ve.placa AS veiculo_placa,
            ve.chassi AS veiculo_chassi,
            ve.renavam AS veiculo_renavam,
            s.id AS servico_id,
            s.nome AS servico_nome,
            s.sla_dias_corridos AS servico_sla_dias,
            s.exige_vistoria AS servico_exige_vistoria,
            ag.data_atendimento AS agenda_data,
            ag.turno AS agenda_turno,
            u.nome AS responsavel_nome,
            (
                os.status_atual NOT IN ('CONCLUIDO', 'CANCELADO')
                AND os.data_prazo_sla < %s::date
            ) AS sla_atrasado,
            {vistoria_valida} AS ja_passou_por_vistoria
        FROM ordens_servico os
        JOIN vendas_contratos v ON v.id = os.venda_id
        JOIN clientes c ON c.id = v.cliente_id
        JOIN veiculos ve ON ve.id = v.veiculo_id
        JOIN catalogo_servicos s ON s.id = v.servico_id
        LEFT JOIN agenda_vagas ag ON ag.id = v.agenda_vaga_id
        JOIN usuarios u ON u.id = os.responsavel_id{where}
        ORDER BY
            (
                os.status_atual NOT IN ('CONCLUIDO', 'CANCELADO')
                AND os.data_prazo_sla < %s::date
            ) DESC,
            os.data_prazo_sla ASC,
            os.ocorrido_em DESC
        """
    ).format(
        cols_os=_colunas_sql(_COLUNAS_OS, "os"),
        vistoria_valida=sql.SQL(_SQL_VISTORIA_VALIDA.format(os_ref="os.id")),
        where=clausula_where,
    )
    return _executar_fetchall(conn, query, [data_referencia, *params, data_referencia])


def buscar_os_detalhada_db(
    conn: psycopg.Connection,
    os_id: UUID,
    *,
    data_referencia: date,
) -> dict[str, Any]:
    """Busca Ordem de Serviço enriquecida com venda, cliente, veículo, serviço e flags."""
    rows = _consultar_os_detalhadas_db(
        conn,
        data_referencia=data_referencia,
        where_sql=sql.SQL(" WHERE os.id = %s"),
        params=(os_id,),
    )
    if not rows:
        raise EntidadeNaoEncontradaError("Ordem de serviço não encontrada.")
    return rows[0]


def listar_ordens_servico_db(
    conn: psycopg.Connection,
    *,
    data_referencia: date,
    status_atual: str | None = None,
    placa_busca: str | None = None,
    cliente_busca: str | None = None,
    apenas_sla_atrasado: bool = False,
) -> list[dict[str, Any]]:
    """Lista Ordens de Serviço aplicando filtros operacionais."""
    condicoes: list[sql.SQL] = []
    params: list[Any] = []

    if status_atual is not None:
        condicoes.append(sql.SQL("os.status_atual = %s"))
        params.append(status_atual)
    if placa_busca and placa_busca.strip():
        termo_alnum = _padrao_alnum(placa_busca)
        termo_raw = _escapar_like(placa_busca.strip())
        condicoes.append(
            sql.SQL(
                "("
                "COALESCE(ve.placa, '') ILIKE %s ESCAPE '!' "
                "OR ve.chassi ILIKE %s ESCAPE '!' "
                "OR COALESCE(os.numero_protocolo_detran, '') ILIKE %s ESCAPE '!'"
                ")"
            )
        )
        params.extend([termo_alnum, termo_alnum, termo_raw])
    if cliente_busca and cliente_busca.strip():
        termo = _escapar_like(cliente_busca.strip())
        termo_doc = _padrao_alnum(cliente_busca)
        condicoes.append(
            sql.SQL("(c.nome_razao_social ILIKE %s ESCAPE '!' OR c.cpf_cnpj ILIKE %s ESCAPE '!')")
        )
        params.extend([termo, termo_doc])
    if apenas_sla_atrasado:
        condicoes.append(
            sql.SQL(
                "os.status_atual NOT IN ('CONCLUIDO', 'CANCELADO') AND os.data_prazo_sla < %s::date"
            )
        )
        params.append(data_referencia)

    where_sql = sql.SQL(" WHERE ") + sql.SQL(" AND ").join(condicoes) if condicoes else sql.SQL("")
    return _consultar_os_detalhadas_db(
        conn,
        data_referencia=data_referencia,
        where_sql=where_sql,
        params=params,
    )
