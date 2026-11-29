from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from src.core.exceptions import EntidadeNaoEncontradaError, RegraNegocioError

_MENSAGENS_UNICIDADE: dict[str, str] = {
    "clientes_cpf_cnpj_key": "Já existe um cliente cadastrado com este CPF/CNPJ.",
    "veiculos_chassi_key": "Já existe um veículo cadastrado com este chassi.",
    "uq_veiculos_placa": "Já existe um veículo cadastrado com esta placa.",
    "uq_veiculos_renavam": "Já existe um veículo cadastrado com este Renavam.",
    "fornecedores_cnpj_cpf_key": "Já existe um fornecedor cadastrado com este CPF/CNPJ.",
    "insumos_nome_key": "Já existe um insumo cadastrado com este nome.",
    "catalogo_servicos_nome_key": "Já existe um serviço cadastrado com este nome.",
    "materiais_do_servico_servico_id_insumo_id_key": (
        "Insumo duplicado na composição do kit do serviço."
    ),
}

_COLUNAS_ENTIDADE: dict[str, tuple[str, ...]] = {
    "clientes": (
        "id",
        "tipo_pessoa",
        "cpf_cnpj",
        "nome_razao_social",
        "telefone",
        "email",
        "cnh",
        "ativo",
        "criado_por",
        "registrado_em",
        "atualizado_por",
        "atualizado_em",
    ),
    "veiculos": (
        "id",
        "chassi",
        "placa",
        "renavam",
        "marca_modelo",
        "ano_modelo",
        "cor",
        "ativo",
        "criado_por",
        "registrado_em",
        "atualizado_por",
        "atualizado_em",
    ),
    "fornecedores": (
        "id",
        "nome_fantasia",
        "cnpj_cpf",
        "telefone",
        "categoria",
        "ativo",
        "criado_por",
        "registrado_em",
        "atualizado_por",
        "atualizado_em",
    ),
    "insumos": (
        "id",
        "nome",
        "categoria",
        "unidade_medida",
        "localizacao",
        "saldo_atual",
        "estoque_minimo",
        "custo_medio_atual",
        "ativo",
        "criado_por",
        "registrado_em",
        "atualizado_por",
        "atualizado_em",
    ),
    "catalogo_servicos": (
        "id",
        "nome",
        "descricao",
        "valor_honorario_padrao",
        "valor_taxa_detran_estimada",
        "sla_dias_corridos",
        "exige_vistoria",
        "ativo",
        "criado_por",
        "registrado_em",
        "atualizado_por",
        "atualizado_em",
    ),
}

_ROTULOS_ENTIDADE: dict[str, str] = {
    "clientes": "Cliente",
    "veiculos": "Veículo",
    "fornecedores": "Fornecedor",
    "insumos": "Insumo",
    "catalogo_servicos": "Serviço",
}


def _colunas_sql(tabela: str) -> sql.Composed:
    return sql.SQL(", ").join(sql.Identifier(col) for col in _COLUNAS_ENTIDADE[tabela])


def _escapar_like(texto: str) -> str:
    escapado = texto.replace("!", "!!").replace("%", "!%").replace("_", "!_")
    return f"%{escapado}%"


def _padrao_busca_documento(busca: str) -> str:
    limpo = re.sub(r"[\s.\-/]", "", busca.strip())
    return _escapar_like(limpo) if limpo else _escapar_like(busca.strip())


def _traduzir_erro_integridade(exc: psycopg.errors.Error) -> RegraNegocioError:
    constraint = getattr(exc.diag, "constraint_name", None) or ""
    if isinstance(exc, psycopg.errors.UniqueViolation):
        mensagem = _MENSAGENS_UNICIDADE.get(
            constraint,
            "Registro duplicado: já existe cadastro com este identificador único.",
        )
        return RegraNegocioError(mensagem)
    if isinstance(exc, psycopg.errors.DataError):
        return RegraNegocioError("Valor informado excede o tamanho ou limite permitido.")
    return RegraNegocioError("Dados violam uma regra de integridade cadastral.")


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
        psycopg.errors.DataError,
    ) as exc:
        raise _traduzir_erro_integridade(exc) from exc


def _listar_entidade(
    conn: psycopg.Connection,
    tabela: str,
    *,
    apenas_ativos: bool,
    clausula_busca: sql.SQL | None,
    params_busca: Sequence[Any],
    clausula_ordem: sql.SQL,
) -> list[dict[str, Any]]:
    condicoes: list[sql.SQL] = []
    params: list[Any] = []
    if apenas_ativos:
        condicoes.append(sql.SQL("ativo = TRUE"))
    if clausula_busca is not None:
        condicoes.append(clausula_busca)
        params.extend(params_busca)

    where_sql = (
        sql.SQL(" WHERE ") + sql.SQL(" AND ").join(condicoes) if condicoes else sql.SQL("")
    )
    query = sql.SQL("SELECT {cols} FROM {tab}{where} ORDER BY {ordem}").format(
        cols=_colunas_sql(tabela),
        tab=sql.Identifier(tabela),
        where=where_sql,
        ordem=clausula_ordem,
    )
    return _executar_fetchall(conn, query, params)


def _executar_fetchall(
    conn: psycopg.Connection,
    query: sql.Composable | str,
    params: Sequence[Any] | dict[str, Any],
) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(query, params).fetchall()
        return [dict(r) for r in rows]


def _buscar_por_id(
    conn: psycopg.Connection,
    tabela: str,
    registro_id: UUID,
    *,
    for_update: bool = False,
) -> dict[str, Any]:
    clausula_lock = sql.SQL(" FOR UPDATE") if for_update else sql.SQL("")
    query = sql.SQL("SELECT {cols} FROM {tab} WHERE id = %s{lock}").format(
        cols=_colunas_sql(tabela),
        tab=sql.Identifier(tabela),
        lock=clausula_lock,
    )
    row = _executar_fetchone(conn, query, (registro_id,))
    if row is None:
        raise EntidadeNaoEncontradaError(f"{_ROTULOS_ENTIDADE[tabela]} não encontrado.")
    return row


def _alterar_status_entidade(
    conn: psycopg.Connection,
    tabela: str,
    registro_id: UUID,
    *,
    ativo: bool,
    atualizado_por: UUID,
    atualizado_em: datetime,
) -> dict[str, Any]:
    query = sql.SQL(
        """
        UPDATE {tab}
        SET ativo = %s,
            atualizado_por = %s,
            atualizado_em = %s
        WHERE id = %s
        RETURNING {cols}
        """
    ).format(tab=sql.Identifier(tabela), cols=_colunas_sql(tabela))
    row = _executar_fetchone(conn, query, (ativo, atualizado_por, atualizado_em, registro_id))
    if row is None:
        raise EntidadeNaoEncontradaError(f"{_ROTULOS_ENTIDADE[tabela]} não encontrado.")
    return row


# ---------------------------------------------------------------------------
# Clientes
# ---------------------------------------------------------------------------


def inserir_cliente(
    conn: psycopg.Connection,
    *,
    tipo_pessoa: str,
    cpf_cnpj: str,
    nome_razao_social: str,
    telefone: str,
    email: str | None,
    cnh: str | None,
    criado_por: UUID,
) -> UUID:
    row = _executar_fetchone(
        conn,
        """
        INSERT INTO clientes (
            tipo_pessoa, cpf_cnpj, nome_razao_social, telefone, email, cnh, criado_por
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (tipo_pessoa, cpf_cnpj, nome_razao_social, telefone, email, cnh, criado_por),
    )
    assert row is not None
    return row["id"]


def buscar_cliente_por_id(
    conn: psycopg.Connection,
    cliente_id: UUID,
    *,
    for_update: bool = False,
) -> dict[str, Any]:
    return _buscar_por_id(conn, "clientes", cliente_id, for_update=for_update)


def atualizar_cliente_db(
    conn: psycopg.Connection,
    cliente_id: UUID,
    *,
    tipo_pessoa: str,
    cpf_cnpj: str,
    nome_razao_social: str,
    telefone: str,
    email: str | None,
    cnh: str | None,
    atualizado_por: UUID,
    atualizado_em: datetime,
) -> dict[str, Any]:
    row = _executar_fetchone(
        conn,
        sql.SQL(
            """
            UPDATE clientes
            SET tipo_pessoa = %s,
                cpf_cnpj = %s,
                nome_razao_social = %s,
                telefone = %s,
                email = %s,
                cnh = %s,
                atualizado_por = %s,
                atualizado_em = %s
            WHERE id = %s
            RETURNING {cols}
            """
        ).format(cols=_colunas_sql("clientes")),
        (
            tipo_pessoa,
            cpf_cnpj,
            nome_razao_social,
            telefone,
            email,
            cnh,
            atualizado_por,
            atualizado_em,
            cliente_id,
        ),
    )
    if row is None:
        raise EntidadeNaoEncontradaError("Cliente não encontrado.")
    return row


def alterar_status_cliente_db(
    conn: psycopg.Connection,
    cliente_id: UUID,
    *,
    ativo: bool,
    atualizado_por: UUID,
    atualizado_em: datetime,
) -> dict[str, Any]:
    return _alterar_status_entidade(
        conn,
        "clientes",
        cliente_id,
        ativo=ativo,
        atualizado_por=atualizado_por,
        atualizado_em=atualizado_em,
    )


def listar_clientes_db(
    conn: psycopg.Connection,
    *,
    apenas_ativos: bool = True,
    busca: str | None = None,
) -> list[dict[str, Any]]:
    clausula_busca: sql.SQL | None = None
    params_busca: list[Any] = []
    if busca and busca.strip():
        termo = _escapar_like(busca.strip())
        termo_doc = _padrao_busca_documento(busca)
        clausula_busca = sql.SQL(
            "("
            "nome_razao_social ILIKE %s ESCAPE '!' "
            "OR cpf_cnpj ILIKE %s ESCAPE '!' "
            "OR telefone ILIKE %s ESCAPE '!' "
            "OR COALESCE(email, '') ILIKE %s ESCAPE '!' "
            "OR COALESCE(cnh, '') ILIKE %s ESCAPE '!'"
            ")"
        )
        params_busca = [termo, termo_doc, termo, termo, termo]

    return _listar_entidade(
        conn,
        "clientes",
        apenas_ativos=apenas_ativos,
        clausula_busca=clausula_busca,
        params_busca=params_busca,
        clausula_ordem=sql.SQL("nome_razao_social ASC, registrado_em DESC"),
    )


# ---------------------------------------------------------------------------
# Veículos
# ---------------------------------------------------------------------------


def inserir_veiculo(
    conn: psycopg.Connection,
    *,
    chassi: str,
    placa: str | None,
    renavam: str | None,
    marca_modelo: str,
    ano_modelo: int | None,
    cor: str | None,
    criado_por: UUID,
) -> UUID:
    row = _executar_fetchone(
        conn,
        """
        INSERT INTO veiculos (
            chassi, placa, renavam, marca_modelo, ano_modelo, cor, criado_por
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (chassi, placa, renavam, marca_modelo, ano_modelo, cor, criado_por),
    )
    assert row is not None
    return row["id"]


def buscar_veiculo_por_id(
    conn: psycopg.Connection,
    veiculo_id: UUID,
    *,
    for_update: bool = False,
) -> dict[str, Any]:
    return _buscar_por_id(conn, "veiculos", veiculo_id, for_update=for_update)


def atualizar_veiculo_db(
    conn: psycopg.Connection,
    veiculo_id: UUID,
    *,
    chassi: str,
    placa: str | None,
    renavam: str | None,
    marca_modelo: str,
    ano_modelo: int | None,
    cor: str | None,
    atualizado_por: UUID,
    atualizado_em: datetime,
) -> dict[str, Any]:
    row = _executar_fetchone(
        conn,
        sql.SQL(
            """
            UPDATE veiculos
            SET chassi = %s,
                placa = %s,
                renavam = %s,
                marca_modelo = %s,
                ano_modelo = %s,
                cor = %s,
                atualizado_por = %s,
                atualizado_em = %s
            WHERE id = %s
            RETURNING {cols}
            """
        ).format(cols=_colunas_sql("veiculos")),
        (
            chassi,
            placa,
            renavam,
            marca_modelo,
            ano_modelo,
            cor,
            atualizado_por,
            atualizado_em,
            veiculo_id,
        ),
    )
    if row is None:
        raise EntidadeNaoEncontradaError("Veículo não encontrado.")
    return row


def alterar_status_veiculo_db(
    conn: psycopg.Connection,
    veiculo_id: UUID,
    *,
    ativo: bool,
    atualizado_por: UUID,
    atualizado_em: datetime,
) -> dict[str, Any]:
    return _alterar_status_entidade(
        conn,
        "veiculos",
        veiculo_id,
        ativo=ativo,
        atualizado_por=atualizado_por,
        atualizado_em=atualizado_em,
    )


def listar_veiculos_db(
    conn: psycopg.Connection,
    *,
    apenas_ativos: bool = True,
    busca: str | None = None,
) -> list[dict[str, Any]]:
    clausula_busca: sql.SQL | None = None
    params_busca: list[Any] = []
    if busca and busca.strip():
        termo = _escapar_like(busca.strip())
        termo_alnum = _padrao_busca_documento(busca)
        clausula_busca = sql.SQL(
            "("
            "marca_modelo ILIKE %s ESCAPE '!' "
            "OR chassi ILIKE %s ESCAPE '!' "
            "OR COALESCE(placa, '') ILIKE %s ESCAPE '!' "
            "OR COALESCE(renavam, '') ILIKE %s ESCAPE '!' "
            "OR COALESCE(cor, '') ILIKE %s ESCAPE '!'"
            ")"
        )
        params_busca = [termo, termo_alnum, termo_alnum, termo_alnum, termo]

    return _listar_entidade(
        conn,
        "veiculos",
        apenas_ativos=apenas_ativos,
        clausula_busca=clausula_busca,
        params_busca=params_busca,
        clausula_ordem=sql.SQL("marca_modelo ASC, placa ASC NULLS LAST, chassi ASC"),
    )


# ---------------------------------------------------------------------------
# Fornecedores
# ---------------------------------------------------------------------------


def inserir_fornecedor(
    conn: psycopg.Connection,
    *,
    nome_fantasia: str,
    cnpj_cpf: str | None,
    telefone: str | None,
    categoria: str | None,
    criado_por: UUID,
) -> UUID:
    row = _executar_fetchone(
        conn,
        """
        INSERT INTO fornecedores (nome_fantasia, cnpj_cpf, telefone, categoria, criado_por)
        VALUES (%s, %s, %s, %s, %s)
        RETURNING id
        """,
        (nome_fantasia, cnpj_cpf, telefone, categoria, criado_por),
    )
    assert row is not None
    return row["id"]


def buscar_fornecedor_por_id(
    conn: psycopg.Connection,
    fornecedor_id: UUID,
    *,
    for_update: bool = False,
) -> dict[str, Any]:
    return _buscar_por_id(conn, "fornecedores", fornecedor_id, for_update=for_update)


def atualizar_fornecedor_db(
    conn: psycopg.Connection,
    fornecedor_id: UUID,
    *,
    nome_fantasia: str,
    cnpj_cpf: str | None,
    telefone: str | None,
    categoria: str | None,
    atualizado_por: UUID,
    atualizado_em: datetime,
) -> dict[str, Any]:
    row = _executar_fetchone(
        conn,
        sql.SQL(
            """
            UPDATE fornecedores
            SET nome_fantasia = %s,
                cnpj_cpf = %s,
                telefone = %s,
                categoria = %s,
                atualizado_por = %s,
                atualizado_em = %s
            WHERE id = %s
            RETURNING {cols}
            """
        ).format(cols=_colunas_sql("fornecedores")),
        (
            nome_fantasia,
            cnpj_cpf,
            telefone,
            categoria,
            atualizado_por,
            atualizado_em,
            fornecedor_id,
        ),
    )
    if row is None:
        raise EntidadeNaoEncontradaError("Fornecedor não encontrado.")
    return row


def alterar_status_fornecedor_db(
    conn: psycopg.Connection,
    fornecedor_id: UUID,
    *,
    ativo: bool,
    atualizado_por: UUID,
    atualizado_em: datetime,
) -> dict[str, Any]:
    return _alterar_status_entidade(
        conn,
        "fornecedores",
        fornecedor_id,
        ativo=ativo,
        atualizado_por=atualizado_por,
        atualizado_em=atualizado_em,
    )


def listar_fornecedores_db(
    conn: psycopg.Connection,
    *,
    apenas_ativos: bool = True,
    busca: str | None = None,
) -> list[dict[str, Any]]:
    clausula_busca: sql.SQL | None = None
    params_busca: list[Any] = []
    if busca and busca.strip():
        termo = _escapar_like(busca.strip())
        termo_doc = _padrao_busca_documento(busca)
        clausula_busca = sql.SQL(
            "("
            "nome_fantasia ILIKE %s ESCAPE '!' "
            "OR COALESCE(cnpj_cpf, '') ILIKE %s ESCAPE '!' "
            "OR COALESCE(telefone, '') ILIKE %s ESCAPE '!' "
            "OR COALESCE(categoria, '') ILIKE %s ESCAPE '!'"
            ")"
        )
        params_busca = [termo, termo_doc, termo, termo]

    return _listar_entidade(
        conn,
        "fornecedores",
        apenas_ativos=apenas_ativos,
        clausula_busca=clausula_busca,
        params_busca=params_busca,
        clausula_ordem=sql.SQL("nome_fantasia ASC, registrado_em DESC"),
    )


# ---------------------------------------------------------------------------
# Insumos
# ---------------------------------------------------------------------------


def inserir_insumo(
    conn: psycopg.Connection,
    *,
    nome: str,
    categoria: str,
    unidade_medida: str,
    localizacao: str,
    estoque_minimo: Decimal,
    criado_por: UUID,
) -> UUID:
    row = _executar_fetchone(
        conn,
        """
        INSERT INTO insumos (
            nome, categoria, unidade_medida, localizacao, estoque_minimo, criado_por
        )
        VALUES (%s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (nome, categoria, unidade_medida, localizacao, estoque_minimo, criado_por),
    )
    assert row is not None
    return row["id"]


def buscar_insumo_por_id(
    conn: psycopg.Connection,
    insumo_id: UUID,
    *,
    for_update: bool = False,
) -> dict[str, Any]:
    return _buscar_por_id(conn, "insumos", insumo_id, for_update=for_update)


def buscar_insumos_por_ids_para_update(
    conn: psycopg.Connection,
    insumo_ids: Sequence[UUID],
) -> dict[UUID, dict[str, Any]]:
    ids_ordenados = sorted(set(insumo_ids))
    if not ids_ordenados:
        return {}
    rows = _executar_fetchall(
        conn,
        """
        SELECT id, nome, unidade_medida, ativo
        FROM insumos
        WHERE id = ANY(%s)
        ORDER BY id ASC
        FOR UPDATE
        """,
        (ids_ordenados,),
    )
    return {r["id"]: r for r in rows}


def atualizar_insumo_db(
    conn: psycopg.Connection,
    insumo_id: UUID,
    *,
    nome: str,
    categoria: str,
    unidade_medida: str,
    localizacao: str,
    estoque_minimo: Decimal,
    atualizado_por: UUID,
    atualizado_em: datetime,
) -> dict[str, Any]:
    row = _executar_fetchone(
        conn,
        sql.SQL(
            """
            UPDATE insumos
            SET nome = %s,
                categoria = %s,
                unidade_medida = %s,
                localizacao = %s,
                estoque_minimo = %s,
                atualizado_por = %s,
                atualizado_em = %s
            WHERE id = %s
            RETURNING {cols}
            """
        ).format(cols=_colunas_sql("insumos")),
        (
            nome,
            categoria,
            unidade_medida,
            localizacao,
            estoque_minimo,
            atualizado_por,
            atualizado_em,
            insumo_id,
        ),
    )
    if row is None:
        raise EntidadeNaoEncontradaError("Insumo não encontrado.")
    return row


def alterar_status_insumo_db(
    conn: psycopg.Connection,
    insumo_id: UUID,
    *,
    ativo: bool,
    atualizado_por: UUID,
    atualizado_em: datetime,
) -> dict[str, Any]:
    return _alterar_status_entidade(
        conn,
        "insumos",
        insumo_id,
        ativo=ativo,
        atualizado_por=atualizado_por,
        atualizado_em=atualizado_em,
    )


def listar_insumos_db(
    conn: psycopg.Connection,
    *,
    apenas_ativos: bool = True,
    busca: str | None = None,
) -> list[dict[str, Any]]:
    clausula_busca: sql.SQL | None = None
    params_busca: list[Any] = []
    if busca and busca.strip():
        termo = _escapar_like(busca.strip())
        clausula_busca = sql.SQL(
            "("
            "nome ILIKE %s ESCAPE '!' "
            "OR categoria ILIKE %s ESCAPE '!' "
            "OR localizacao ILIKE %s ESCAPE '!'"
            ")"
        )
        params_busca = [termo, termo, termo]

    return _listar_entidade(
        conn,
        "insumos",
        apenas_ativos=apenas_ativos,
        clausula_busca=clausula_busca,
        params_busca=params_busca,
        clausula_ordem=sql.SQL("nome ASC"),
    )


# ---------------------------------------------------------------------------
# Catálogo de Serviços e Kit de Materiais
# ---------------------------------------------------------------------------


def inserir_servico(
    conn: psycopg.Connection,
    *,
    nome: str,
    descricao: str | None,
    valor_honorario_padrao: Decimal,
    valor_taxa_detran_estimada: Decimal,
    sla_dias_corridos: int,
    exige_vistoria: bool,
    criado_por: UUID,
) -> UUID:
    row = _executar_fetchone(
        conn,
        """
        INSERT INTO catalogo_servicos (
            nome, descricao, valor_honorario_padrao, valor_taxa_detran_estimada,
            sla_dias_corridos, exige_vistoria, criado_por
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (
            nome,
            descricao,
            valor_honorario_padrao,
            valor_taxa_detran_estimada,
            sla_dias_corridos,
            exige_vistoria,
            criado_por,
        ),
    )
    assert row is not None
    return row["id"]


def buscar_servico_por_id(
    conn: psycopg.Connection,
    servico_id: UUID,
    *,
    for_update: bool = False,
) -> dict[str, Any]:
    return _buscar_por_id(conn, "catalogo_servicos", servico_id, for_update=for_update)


def atualizar_servico_db(
    conn: psycopg.Connection,
    servico_id: UUID,
    *,
    nome: str,
    descricao: str | None,
    valor_honorario_padrao: Decimal,
    valor_taxa_detran_estimada: Decimal,
    sla_dias_corridos: int,
    exige_vistoria: bool,
    atualizado_por: UUID,
    atualizado_em: datetime,
) -> dict[str, Any]:
    row = _executar_fetchone(
        conn,
        sql.SQL(
            """
            UPDATE catalogo_servicos
            SET nome = %s,
                descricao = %s,
                valor_honorario_padrao = %s,
                valor_taxa_detran_estimada = %s,
                sla_dias_corridos = %s,
                exige_vistoria = %s,
                atualizado_por = %s,
                atualizado_em = %s
            WHERE id = %s
            RETURNING {cols}
            """
        ).format(cols=_colunas_sql("catalogo_servicos")),
        (
            nome,
            descricao,
            valor_honorario_padrao,
            valor_taxa_detran_estimada,
            sla_dias_corridos,
            exige_vistoria,
            atualizado_por,
            atualizado_em,
            servico_id,
        ),
    )
    if row is None:
        raise EntidadeNaoEncontradaError("Serviço não encontrado.")
    return row


def alterar_status_servico_db(
    conn: psycopg.Connection,
    servico_id: UUID,
    *,
    ativo: bool,
    atualizado_por: UUID,
    atualizado_em: datetime,
) -> dict[str, Any]:
    return _alterar_status_entidade(
        conn,
        "catalogo_servicos",
        servico_id,
        ativo=ativo,
        atualizado_por=atualizado_por,
        atualizado_em=atualizado_em,
    )


def listar_servicos_db(
    conn: psycopg.Connection,
    *,
    apenas_ativos: bool = True,
    busca: str | None = None,
) -> list[dict[str, Any]]:
    condicoes: list[sql.SQL] = []
    params: list[Any] = []
    if apenas_ativos:
        condicoes.append(sql.SQL("s.ativo = TRUE"))
    if busca and busca.strip():
        termo = _escapar_like(busca.strip())
        condicoes.append(
            sql.SQL(
                "(s.nome ILIKE %s ESCAPE '!' OR COALESCE(s.descricao, '') ILIKE %s ESCAPE '!')"
            )
        )
        params.extend([termo, termo])

    where_sql = (
        sql.SQL(" WHERE ") + sql.SQL(" AND ").join(condicoes) if condicoes else sql.SQL("")
    )
    query = sql.SQL(
        """
        SELECT s.id,
               s.nome,
               s.descricao,
               s.valor_honorario_padrao,
               s.valor_taxa_detran_estimada,
               s.sla_dias_corridos,
               s.exige_vistoria,
               s.ativo,
               s.criado_por,
               s.registrado_em,
               s.atualizado_por,
               s.atualizado_em,
               COALESCE(m.total_materiais, 0)::int AS total_materiais
        FROM catalogo_servicos s
        LEFT JOIN (
            SELECT servico_id, COUNT(*) AS total_materiais
            FROM materiais_do_servico
            GROUP BY servico_id
        ) m ON m.servico_id = s.id
        {where}
        ORDER BY s.nome ASC
        """
    ).format(where=where_sql)
    return _executar_fetchall(conn, query, params)


def listar_materiais_servico_db(
    conn: psycopg.Connection,
    servico_id: UUID,
) -> list[dict[str, Any]]:
    return _executar_fetchall(
        conn,
        """
        SELECT ms.id,
               ms.servico_id,
               ms.insumo_id,
               i.nome AS insumo_nome,
               i.unidade_medida,
               i.ativo AS insumo_ativo,
               ms.quantidade_padrao
        FROM materiais_do_servico ms
        JOIN insumos i ON i.id = ms.insumo_id
        WHERE ms.servico_id = %s
        ORDER BY i.nome ASC
        """,
        (servico_id,),
    )


def substituir_materiais_servico_db(
    conn: psycopg.Connection,
    servico_id: UUID,
    materiais: Sequence[tuple[UUID, Decimal]],
    *,
    atualizado_por: UUID,
    atualizado_em: datetime,
) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute("DELETE FROM materiais_do_servico WHERE servico_id = %s", (servico_id,))
        for insumo_id, quantidade in materiais:
            try:
                cur.execute(
                    """
                    INSERT INTO materiais_do_servico (servico_id, insumo_id, quantidade_padrao)
                    VALUES (%s, %s, %s)
                    """,
                    (servico_id, insumo_id, quantidade),
                )
            except (
                psycopg.errors.UniqueViolation,
                psycopg.errors.CheckViolation,
                psycopg.errors.DataError,
            ) as exc:
                raise _traduzir_erro_integridade(exc) from exc

        cur.execute(
            """
            UPDATE catalogo_servicos
            SET atualizado_por = %s,
                atualizado_em = %s
            WHERE id = %s
            """,
            (atualizado_por, atualizado_em, servico_id),
        )

    return listar_materiais_servico_db(conn, servico_id)
