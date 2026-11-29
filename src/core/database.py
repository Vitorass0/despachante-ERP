from __future__ import annotations

import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager

import psycopg
import streamlit as st
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool


def get_database_url() -> str:
    """Resolve a URL de conexão PostgreSQL via variável de ambiente ou st.secrets."""
    env_url = (os.getenv("DATABASE_URL") or "").strip()
    if env_url:
        return env_url

    try:
        top_url = str(st.secrets.get("DATABASE_URL") or "").strip()
        if top_url:
            return top_url
        db_section = st.secrets.get("database")
        if isinstance(db_section, Mapping):
            nested_url = str(db_section.get("url") or "").strip()
            if nested_url:
                return nested_url
    except Exception:
        pass

    raise RuntimeError(
        "DATABASE_URL não configurada. Defina a variável de ambiente DATABASE_URL "
        "ou configure DATABASE_URL em .streamlit/secrets.toml."
    )


def _configure_connection(conn: psycopg.Connection) -> None:
    """Garante fuso horário America/Recife em toda conexão aberta pelo pool."""
    conn.execute("SET TIME ZONE 'America/Recife'")
    conn.commit()


@st.cache_resource
def get_pool() -> ConnectionPool:
    """Retorna o pool de conexões PostgreSQL compartilhado entre sessões Streamlit."""
    return ConnectionPool(
        conninfo=get_database_url(),
        min_size=1,
        max_size=4,
        max_lifetime=1800,
        check=ConnectionPool.check_connection,
        configure=_configure_connection,
        kwargs={"row_factory": dict_row},
        open=True,
    )


@contextmanager
def unit_of_work(conn: psycopg.Connection | None = None) -> Iterator[psycopg.Connection]:
    """Executa operações dentro de transação ACID (produção) ou savepoint (testes).

    - Sem `conn`: obtém conexão do pool e abre transação principal.
    - Com `conn`: abre `conn.transaction()` (savepoint quando já há transação ativa).
    """
    if conn is not None:
        with conn.transaction():
            yield conn
        return

    pool = get_pool()
    with pool.connection() as pooled_conn:
        with pooled_conn.transaction():
            yield pooled_conn
