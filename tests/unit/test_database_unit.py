from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from src.core import auth, database


class TestGetDatabaseUrl:
    def test_prioriza_variavel_de_ambiente(self, monkeypatch):
        monkeypatch.setenv("DATABASE_URL", "  postgresql://user:pass@localhost:5433/erp_test  ")
        assert database.get_database_url() == "postgresql://user:pass@localhost:5433/erp_test"

    def test_le_de_st_secrets_quando_env_ausente(self, monkeypatch):
        monkeypatch.delenv("DATABASE_URL", raising=False)
        monkeypatch.setattr(database.st, "secrets", {"DATABASE_URL": "postgresql://cloud/db"})
        assert database.get_database_url() == "postgresql://cloud/db"

    def test_le_secao_database_url_de_st_secrets(self, monkeypatch):
        monkeypatch.delenv("DATABASE_URL", raising=False)
        monkeypatch.setattr(database.st, "secrets", {"database": {"url": "postgresql://sec/db"}})
        assert database.get_database_url() == "postgresql://sec/db"

    def test_erro_claro_quando_nao_configurado(self, monkeypatch):
        monkeypatch.delenv("DATABASE_URL", raising=False)
        monkeypatch.setattr(database.st, "secrets", {})
        with pytest.raises(RuntimeError, match="DATABASE_URL"):
            database.get_database_url()

    def test_rejeita_env_e_secrets_em_branco_ou_database_nao_mapping(self, monkeypatch):
        monkeypatch.setenv("DATABASE_URL", "   ")
        monkeypatch.setattr(
            database.st,
            "secrets",
            {"DATABASE_URL": "  ", "database": "postgresql://url-em-string"},
        )
        with pytest.raises(RuntimeError, match="DATABASE_URL"):
            database.get_database_url()


class TestConfigureAndUnitOfWork:
    def test_get_pool_configura_parametros_exatos(self, monkeypatch):
        capturado = {}
        check_original = database.ConnectionPool.check_connection

        class _FakePool:
            check_connection = check_original

            def __init__(self, conninfo, **kwargs):
                capturado["conninfo"] = conninfo
                capturado["kwargs"] = kwargs

        database.get_pool.clear()
        monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost:5433/erp_test")
        monkeypatch.setattr(database, "ConnectionPool", _FakePool)
        try:
            pool = database.get_pool()
        finally:
            database.get_pool.clear()

        assert isinstance(pool, _FakePool)
        assert capturado["conninfo"] == "postgresql://u:p@localhost:5433/erp_test"
        assert capturado["kwargs"]["min_size"] == 1
        assert capturado["kwargs"]["max_size"] == 4
        assert capturado["kwargs"]["max_lifetime"] == 1800
        assert capturado["kwargs"]["configure"] is database._configure_connection
        assert capturado["kwargs"]["check"] is check_original
    def test_configure_connection_define_timezone_e_faz_commit(self):
        fake_conn = MagicMock()

        database._configure_connection(fake_conn)

        fake_conn.execute.assert_called_once_with("SET TIME ZONE 'America/Recife'")
        fake_conn.commit.assert_called_once_with()

    def test_unit_of_work_sem_conn_usa_pool_e_transacao(self, monkeypatch):
        fake_conn = MagicMock()
        eventos: list[str] = []

        @contextmanager
        def fake_transaction():
            eventos.append("begin_tx")
            yield
            eventos.append("commit_tx")

        @contextmanager
        def fake_pool_connection():
            eventos.append("acquire_conn")
            yield fake_conn
            eventos.append("release_conn")

        fake_conn.transaction = fake_transaction
        fake_pool = MagicMock()
        fake_pool.connection = fake_pool_connection
        monkeypatch.setattr(database, "get_pool", lambda: fake_pool)

        with database.unit_of_work() as tx_conn:
            assert tx_conn is fake_conn
            eventos.append("inside")

        assert eventos == ["acquire_conn", "begin_tx", "inside", "commit_tx", "release_conn"]

    def test_unit_of_work_com_conn_abre_apenas_transaction(self):
        fake_conn = MagicMock()
        eventos: list[str] = []

        @contextmanager
        def fake_transaction():
            eventos.append("savepoint")
            yield
            eventos.append("release")

        fake_conn.transaction = fake_transaction

        with database.unit_of_work(fake_conn) as tx_conn:
            assert tx_conn is fake_conn
            eventos.append("work")

        assert eventos == ["savepoint", "work", "release"]


class TestRevalidarSessaoUnit:
    def test_revalidar_usuario_sessao_delega_para_uow_e_validar_ator(self, monkeypatch):
        fake_conn = MagicMock()
        uid = uuid4()
        esperado = {"id": uid, "perfil": "ADMIN", "ativo": True}

        @contextmanager
        def fake_uow(conn=None):
            assert conn is None
            yield fake_conn

        chamado = {}

        def fake_validar_ator(conn, usuario_id, exigir_admin=False):
            chamado["conn"] = conn
            chamado["usuario_id"] = usuario_id
            chamado["exigir_admin"] = exigir_admin
            return esperado

        monkeypatch.setattr(auth, "unit_of_work", fake_uow)
        monkeypatch.setattr(auth, "validar_ator_transacao", fake_validar_ator)

        res = auth.revalidar_usuario_sessao(uid)

        assert res == esperado
        assert chamado == {"conn": fake_conn, "usuario_id": uid, "exigir_admin": False}
