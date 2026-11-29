from __future__ import annotations

import os
from urllib.parse import urlparse

import psycopg
import pytest
from psycopg.rows import dict_row

DEFAULT_TEST_DATABASE_URL = "postgresql://postgres:postgres@localhost:5433/erp_test"
HOSTS_LOCAIS_PERMITIDOS = {"localhost", "127.0.0.1", "::1", "postgres", "postgres-test"}


def _obter_dsn_teste() -> str:
    dsn = os.getenv("TEST_DATABASE_URL") or os.getenv("DATABASE_URL") or DEFAULT_TEST_DATABASE_URL
    host = (urlparse(dsn).hostname or "").lower()
    if "supabase" in host or (
        host not in HOSTS_LOCAIS_PERMITIDOS and os.getenv("ALLOW_NONLOCAL_TEST_DB") != "1"
    ):
        raise RuntimeError(
            "Recusado rodar testes de integração fora do Postgres local (host: "
            f"{host!r}). Configure TEST_DATABASE_URL para o Postgres Docker local."
        )
    return dsn


@pytest.fixture
def db_conn():
    dsn = _obter_dsn_teste()
    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        conn.execute("SET TIME ZONE 'America/Recife'")
        conn.commit()
        with conn.transaction(force_rollback=True):
            yield conn
