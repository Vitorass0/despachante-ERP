from __future__ import annotations

from datetime import datetime
from uuid import uuid4

import pytest

from src.core.auth import (
    resolver_usuario_logado,
    revalidar_usuario_sessao,
    validar_ator_transacao,
)
from src.core.clock import TZ_RECIFE, reset_clock_provider, set_clock_provider
from src.core.database import get_pool, unit_of_work
from src.core.exceptions import PermissaoNegadaError
from tests.conftest import _obter_dsn_teste


@pytest.fixture(autouse=True)
def _restaurar_relogio():
    yield
    reset_clock_provider()


def _inserir_usuario(
    conn,
    *,
    email: str,
    nome: str,
    perfil: str,
    ativo: bool = True,
    google_sub: str | None = None,
):
    row = conn.execute(
        """
        INSERT INTO usuarios (email, nome, perfil, ativo, google_sub)
        VALUES (%s, %s, %s, %s, %s)
        RETURNING id, email, nome, perfil, ativo, google_sub
        """,
        (email.lower(), nome, perfil, ativo, google_sub),
    ).fetchone()
    return row


class TestAuthIntegracao:
    def test_email_autorizado_grava_google_sub_e_retorna_perfil(self, db_conn):
        referencia = datetime(2026, 11, 28, 22, 30, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: referencia)
        _inserir_usuario(
            db_conn,
            email="operador.teste@ufape.edu.br",
            nome="Operador Teste",
            perfil="OPERADOR",
            ativo=True,
        )

        usuario = resolver_usuario_logado(
            email="Operador.Teste@UFAPE.edu.br",
            google_sub="google-sub-001",
            email_verified=True,
            conn=db_conn,
        )

        assert usuario["perfil"] == "OPERADOR"
        assert usuario["google_sub"] == "google-sub-001"
        assert usuario["ultimo_login_em"] == referencia

        gravado = db_conn.execute(
            "SELECT google_sub, ultimo_login_em FROM usuarios WHERE email = %s",
            ("operador.teste@ufape.edu.br",),
        ).fetchone()
        assert gravado["google_sub"] == "google-sub-001"
        assert gravado["ultimo_login_em"] == referencia

    def test_segundo_login_com_mesmo_sub_atualiza_ultimo_login(self, db_conn):
        primeiro_acesso = datetime(2026, 11, 28, 10, 0, 0, tzinfo=TZ_RECIFE)
        segundo_acesso = datetime(2026, 11, 28, 18, 45, 0, tzinfo=TZ_RECIFE)
        _inserir_usuario(
            db_conn,
            email="reacesso@ufape.edu.br",
            nome="Reacesso",
            perfil="ADMIN",
            google_sub="",
        )

        set_clock_provider(lambda: primeiro_acesso)
        u1 = resolver_usuario_logado(
            email="reacesso@ufape.edu.br",
            google_sub="sub-reacesso",
            email_verified=True,
            conn=db_conn,
        )
        assert u1["google_sub"] == "sub-reacesso"
        assert u1["ultimo_login_em"] == primeiro_acesso

        set_clock_provider(lambda: segundo_acesso)
        u2 = resolver_usuario_logado(
            email="reacesso@ufape.edu.br",
            google_sub="sub-reacesso",
            email_verified=True,
            conn=db_conn,
        )
        assert u2["google_sub"] == "sub-reacesso"
        assert u2["ultimo_login_em"] == segundo_acesso

    def test_segundo_login_com_sub_diferente_bloqueado(self, db_conn):
        _inserir_usuario(
            db_conn,
            email="admin.sub@ufape.edu.br",
            nome="Admin Sub",
            perfil="ADMIN",
            google_sub="sub-original",
        )

        with pytest.raises(PermissaoNegadaError):
            resolver_usuario_logado(
                email="admin.sub@ufape.edu.br",
                google_sub="sub-invadido",
                email_verified=True,
                conn=db_conn,
            )

    def test_email_fora_da_allowlist_lanca_erro_e_nao_insere(self, db_conn):
        email_estranho = f"intruso.{uuid4().hex[:8]}@gmail.com"

        with pytest.raises(PermissaoNegadaError):
            resolver_usuario_logado(
                email=email_estranho,
                google_sub="sub-intruso",
                email_verified=True,
                conn=db_conn,
            )

        existe = db_conn.execute(
            "SELECT 1 FROM usuarios WHERE email = %s",
            (email_estranho,),
        ).fetchone()
        assert existe is None

    def test_usuario_inativo_lanca_permissao_negada(self, db_conn):
        _inserir_usuario(
            db_conn,
            email="inativo@ufape.edu.br",
            nome="Inativo",
            perfil="OPERADOR",
            ativo=False,
        )

        with pytest.raises(PermissaoNegadaError):
            resolver_usuario_logado(
                email="inativo@ufape.edu.br",
                google_sub="sub-inativo",
                email_verified=True,
                conn=db_conn,
            )

    def test_email_nao_verificado_lanca_permissao_negada(self, db_conn):
        _inserir_usuario(
            db_conn,
            email="naoverificado@ufape.edu.br",
            nome="Nao Verificado",
            perfil="ADMIN",
            ativo=True,
        )

        with pytest.raises(PermissaoNegadaError):
            resolver_usuario_logado(
                email="naoverificado@ufape.edu.br",
                google_sub="sub-unverified",
                email_verified=False,
                conn=db_conn,
            )

        gravado = db_conn.execute(
            "SELECT google_sub FROM usuarios WHERE email = %s",
            ("naoverificado@ufape.edu.br",),
        ).fetchone()
        assert gravado["google_sub"] is None

    def test_email_verified_nao_booleano_e_google_sub_duplicado_bloqueados(self, db_conn):
        _inserir_usuario(
            db_conn,
            email="dono1@ufape.edu.br",
            nome="Dono 1",
            perfil="ADMIN",
            google_sub="sub-compartilhado",
        )
        _inserir_usuario(
            db_conn,
            email="dono2@ufape.edu.br",
            nome="Dono 2",
            perfil="OPERADOR",
            google_sub=None,
        )

        with pytest.raises(PermissaoNegadaError):
            resolver_usuario_logado(
                email="dono2@ufape.edu.br",
                google_sub="sub-compartilhado",
                email_verified="true",  # type: ignore[arg-type]
                conn=db_conn,
            )

        with pytest.raises(PermissaoNegadaError, match="já vinculado"):
            resolver_usuario_logado(
                email="  dono2@ufape.edu.br  ",
                google_sub="sub-compartilhado",
                email_verified=True,
                conn=db_conn,
            )

    def test_revalidar_usuario_sessao_reflete_desativacao_e_alteracao_perfil(self, db_conn):
        usuario = _inserir_usuario(
            db_conn,
            email="sessao.viva@ufape.edu.br",
            nome="Sessao Viva",
            perfil="ADMIN",
            ativo=True,
        )

        ativo = revalidar_usuario_sessao(usuario["id"], conn=db_conn)
        assert ativo["perfil"] == "ADMIN"

        db_conn.execute(
            "UPDATE usuarios SET perfil = 'OPERADOR' WHERE id = %s",
            (usuario["id"],),
        )
        rebaixado = revalidar_usuario_sessao(usuario["id"], conn=db_conn)
        assert rebaixado["perfil"] == "OPERADOR"

        db_conn.execute(
            "UPDATE usuarios SET ativo = FALSE WHERE id = %s",
            (usuario["id"],),
        )
        with pytest.raises(PermissaoNegadaError):
            revalidar_usuario_sessao(usuario["id"], conn=db_conn)

    def test_validar_ator_transacao_valida_ativo_e_admin(self, db_conn):
        operador = _inserir_usuario(
            db_conn,
            email="op.ator@ufape.edu.br",
            nome="Op Ator",
            perfil="OPERADOR",
            ativo=True,
        )
        admin = _inserir_usuario(
            db_conn,
            email="adm.ator@ufape.edu.br",
            nome="Adm Ator",
            perfil="ADMIN",
            ativo=True,
        )
        inativo = _inserir_usuario(
            db_conn,
            email="inat.ator@ufape.edu.br",
            nome="Inat Ator",
            perfil="ADMIN",
            ativo=False,
        )

        ator_op = validar_ator_transacao(db_conn, operador["id"], exigir_admin=False)
        assert ator_op["perfil"] == "OPERADOR"

        with pytest.raises(PermissaoNegadaError):
            validar_ator_transacao(db_conn, operador["id"], exigir_admin=True)

        ator_adm = validar_ator_transacao(db_conn, admin["id"], exigir_admin=True)
        assert ator_adm["perfil"] == "ADMIN"

        with pytest.raises(PermissaoNegadaError):
            validar_ator_transacao(db_conn, inativo["id"], exigir_admin=False)

        with pytest.raises(PermissaoNegadaError):
            validar_ator_transacao(db_conn, uuid4(), exigir_admin=False)


class TestUnitOfWorkSavepoint:
    def test_erro_dentro_de_unit_of_work_faz_rollback_sem_rastros(self, db_conn):
        email_antes = f"antes.{uuid4().hex[:8]}@ufape.edu.br"
        email_falha = f"falha.{uuid4().hex[:8]}@ufape.edu.br"

        _inserir_usuario(db_conn, email=email_antes, nome="Antes", perfil="ADMIN")

        with pytest.raises(RuntimeError, match="erro simulado"):
            with unit_of_work(db_conn) as tx:
                tx.execute(
                    "INSERT INTO usuarios (email, nome, perfil) VALUES (%s, %s, %s)",
                    (email_falha, "Falha", "OPERADOR"),
                )
                raise RuntimeError("erro simulado")

        row_antes = db_conn.execute(
            "SELECT email FROM usuarios WHERE email = %s",
            (email_antes,),
        ).fetchone()
        row_falha = db_conn.execute(
            "SELECT email FROM usuarios WHERE email = %s",
            (email_falha,),
        ).fetchone()

        assert row_antes is not None
        assert row_falha is None

    def test_sessao_postgres_usa_timezone_america_recife(self, db_conn):
        tz = db_conn.execute("SHOW TIME ZONE").fetchone()
        assert tz["TimeZone"] == "America/Recife"

    def test_unit_of_work_sem_conn_usa_pool_configurado_em_recife(self, monkeypatch):
        monkeypatch.setenv("DATABASE_URL", _obter_dsn_teste())
        get_pool.clear()
        pool = get_pool()
        try:
            with unit_of_work() as pooled_conn:
                row = pooled_conn.execute(
                    "SELECT current_setting('TIMEZONE') AS tz"
                ).fetchone()
                assert row["tz"] == "America/Recife"
        finally:
            pool.close()
            get_pool.clear()
