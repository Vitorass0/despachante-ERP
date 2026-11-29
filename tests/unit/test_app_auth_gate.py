from __future__ import annotations

import tomllib
from datetime import datetime, timedelta
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

import app
from src.core.clock import TZ_RECIFE, reset_clock_provider, set_clock_provider
from src.core.exceptions import PermissaoNegadaError

SECRETS_GOOGLE_NOMEADO = {
    "auth": {
        "redirect_uri": "http://localhost:8501/oauth2callback",
        "cookie_secret": "segredo-cookie-teste",
        "google": {
            "client_id": "id",
            "client_secret": "sec",
            "server_metadata_url": "https://accounts.google.com/.well-known/openid-configuration",
        },
    }
}

SECRETS_GOOGLE_PADRAO = {
    "auth": {
        "redirect_uri": "http://localhost:8501/oauth2callback",
        "cookie_secret": "segredo-cookie-teste",
        "client_id": "id",
        "client_secret": "sec",
        "server_metadata_url": "https://accounts.google.com/.well-known/openid-configuration",
    }
}


class _StopExecution(Exception):
    pass


@pytest.fixture(autouse=True)
def _limpar_estado(monkeypatch):
    monkeypatch.setattr(app.st, "session_state", {})
    monkeypatch.setattr(app.st, "stop", MagicMock(side_effect=_StopExecution))
    monkeypatch.setattr(app.st, "error", MagicMock())
    monkeypatch.setattr(app.st, "warning", MagicMock())
    monkeypatch.setattr(app.st, "info", MagicMock())
    monkeypatch.setattr(app.st, "caption", MagicMock())
    monkeypatch.setattr(app.st, "title", MagicMock())
    monkeypatch.setattr(app.st, "divider", MagicMock())
    monkeypatch.setattr(app.st, "columns", MagicMock(return_value=(MagicMock(), MagicMock())))
    monkeypatch.setattr(app.st, "button", MagicMock(return_value=False))
    monkeypatch.setattr(app.st, "login", MagicMock())
    monkeypatch.setattr(app.st, "logout", MagicMock())
    yield
    reset_clock_provider()


class TestConfiguracaoProvedor:
    def test_detecta_auth_google_quando_secao_google_completa(self, monkeypatch):
        monkeypatch.setattr(app.st, "secrets", SECRETS_GOOGLE_NOMEADO)
        assert app._obter_provedor_google() == (True, "google")

    def test_detecta_auth_padrao_quando_chaves_no_bloco_auth(self, monkeypatch):
        monkeypatch.setattr(app.st, "secrets", SECRETS_GOOGLE_PADRAO)
        assert app._obter_provedor_google() == (True, None)

    def test_retorna_falso_quando_auth_ausente_ou_incompleto(self, monkeypatch):
        monkeypatch.setattr(app.st, "secrets", {})
        assert app._obter_provedor_google() == (False, None)

        monkeypatch.setattr(
            app.st,
            "secrets",
            {"auth": {"google": {"client_id": "id"}}},
        )
        assert app._obter_provedor_google() == (False, None)
        assert "redirect_uri" in app._diagnosticar_auth_nao_configurado()

    def test_diagnostico_identifica_ausencia_auth_e_chave_em_google(self, monkeypatch):
        monkeypatch.setattr(app.st, "secrets", {"DATABASE_URL": "x"})
        assert "Chaves de topo detectadas" in app._diagnosticar_auth_nao_configurado()

        monkeypatch.setattr(
            app.st,
            "secrets",
            {
                "auth": {
                    "redirect_uri": "https://app.streamlit.app/oauth2callback",
                    "cookie_secret": "segredo",
                    "google": {"client_id": "id"},
                }
            },
        )
        diag = app._diagnosticar_auth_nao_configurado()
        assert "[auth.google]" in diag
        assert "client_secret" in diag

    def test_diagnostico_toml_erro_mostra_apenas_linha_e_coluna(self, monkeypatch):
        class _BadSecrets:
            def keys(self):
                try:
                    tomllib.loads('redirect_uri "sem_igual"')
                except tomllib.TOMLDecodeError as exc:
                    raise RuntimeError("Error parsing secrets") from exc

        monkeypatch.setattr(app.st, "secrets", _BadSecrets())
        diag = app._diagnosticar_auth_nao_configurado()
        assert "linha 1" in diag
        assert "sem_igual" not in diag


class TestAuthGate:
    def test_sem_login_renderiza_botao_e_chama_st_login_ao_clicar(self, monkeypatch):
        monkeypatch.setattr(app.st, "secrets", SECRETS_GOOGLE_NOMEADO)
        monkeypatch.setattr(app.st, "user", {"is_logged_in": False})
        monkeypatch.setattr(app.st, "button", MagicMock(return_value=True))

        with pytest.raises(_StopExecution):
            app._autenticar_sessao()

        app.st.login.assert_called_once_with("google")

    def test_conta_fora_da_allowlist_exibe_acesso_negado(self, monkeypatch):
        monkeypatch.setattr(app.st, "secrets", SECRETS_GOOGLE_NOMEADO)
        monkeypatch.setattr(
            app.st,
            "user",
            {
                "is_logged_in": True,
                "email": "externo@gmail.com",
                "sub": "sub-999",
                "email_verified": True,
            },
        )
        monkeypatch.setattr(
            app,
            "resolver_usuario_logado",
            MagicMock(side_effect=PermissaoNegadaError("Acesso negado: fora da allowlist.")),
        )

        with pytest.raises(_StopExecution):
            app._autenticar_sessao()

        app.st.error.assert_called_once_with("Acesso negado: fora da allowlist.")

    def test_usuario_autorizado_resolve_e_revalida_sessao(self, monkeypatch):
        uid = uuid4()
        usuario_db = {
            "id": uid,
            "email": "vitor.assantos@ufape.edu.br",
            "nome": "Vítor Silvestre",
            "google_sub": "sub-123",
            "perfil": "ADMIN",
            "ativo": True,
        }
        monkeypatch.setattr(app.st, "secrets", SECRETS_GOOGLE_NOMEADO)
        monkeypatch.setattr(
            app.st,
            "user",
            {
                "is_logged_in": True,
                "email": "Vitor.Assantos@ufape.edu.br",
                "sub": "sub-123",
                "email_verified": True,
            },
        )
        mock_resolver = MagicMock(return_value=usuario_db)
        mock_revalidar = MagicMock(return_value=usuario_db)
        monkeypatch.setattr(app, "resolver_usuario_logado", mock_resolver)
        monkeypatch.setattr(app, "revalidar_usuario_sessao", mock_revalidar)

        primeiro = app._autenticar_sessao()
        assert primeiro == usuario_db
        mock_resolver.assert_called_once_with(
            email="vitor.assantos@ufape.edu.br",
            google_sub="sub-123",
            email_verified=True,
        )
        mock_revalidar.assert_not_called()

        segundo = app._autenticar_sessao()
        assert segundo == usuario_db
        mock_revalidar.assert_called_once_with(uid)

    def test_token_expirado_forca_logout(self, monkeypatch):
        referencia = datetime(2026, 11, 28, 22, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: referencia)
        exp_passado = (referencia - timedelta(minutes=5)).timestamp()

        monkeypatch.setattr(app.st, "secrets", SECRETS_GOOGLE_NOMEADO)
        monkeypatch.setattr(
            app.st,
            "user",
            {
                "is_logged_in": True,
                "email": "vitor.assantos@ufape.edu.br",
                "sub": "sub-123",
                "email_verified": True,
                "exp": exp_passado,
            },
        )

        with pytest.raises(_StopExecution):
            app._autenticar_sessao()

        app.st.logout.assert_called_once_with()

    def test_token_exp_booleano_nao_dispara_logout(self, monkeypatch):
        monkeypatch.setattr(app.st, "user", {"exp": True})
        assert app._token_expirado() is False

    def test_construir_navegacao_registra_7_paginas_e_sair_executa_logout(self, monkeypatch):
        uid = uuid4()
        usuario_db = {
            "id": uid,
            "email": "vitor.assantos@ufape.edu.br",
            "nome": "Vítor Silvestre",
            "google_sub": "sub-123",
            "perfil": "ADMIN",
            "ativo": True,
        }
        monkeypatch.setattr(app, "_autenticar_sessao", MagicMock(return_value=usuario_db))
        monkeypatch.setattr(app.st, "set_page_config", MagicMock())
        monkeypatch.setattr(app.st, "markdown", MagicMock())
        monkeypatch.setattr(app.st, "write", MagicMock())
        monkeypatch.setattr(app.st, "button", MagicMock(return_value=True))
        monkeypatch.setattr(app.st, "navigation", MagicMock())

        with pytest.raises(_StopExecution):
            app.main()

        app.st.logout.assert_called_once_with()
        app.st.navigation.assert_not_called()

        monkeypatch.setattr(app.st, "button", MagicMock(return_value=False))
        fake_page = MagicMock()
        paginas_registradas = {}

        def fake_nav(paginas):
            paginas_registradas.update(paginas)
            return fake_page

        monkeypatch.setattr(app.st, "navigation", fake_nav)
        app.main()

        total_paginas = sum(len(grupo) for grupo in paginas_registradas.values())
        assert total_paginas == 7
        fake_page.run.assert_called_once_with()

    def test_is_logged_in_nao_booleano_bloqueia_acesso(self, monkeypatch):
        monkeypatch.setattr(app.st, "secrets", SECRETS_GOOGLE_NOMEADO)
        monkeypatch.setattr(app.st, "user", {"is_logged_in": "true"})

        with pytest.raises(_StopExecution):
            app._autenticar_sessao()

        app.st.login.assert_not_called()

    def test_email_verified_falso_em_sessao_existente_bloqueia_e_limpa(self, monkeypatch):
        uid = uuid4()
        monkeypatch.setattr(app.st, "secrets", SECRETS_GOOGLE_NOMEADO)
        monkeypatch.setattr(
            app.st,
            "session_state",
            {
                "usuario_autenticado": {
                    "id": uid,
                    "email": "vitor.assantos@ufape.edu.br",
                    "google_sub": "sub-123",
                }
            },
        )
        monkeypatch.setattr(
            app.st,
            "user",
            {
                "is_logged_in": True,
                "email": "vitor.assantos@ufape.edu.br",
                "sub": "sub-123",
                "email_verified": False,
            },
        )

        with pytest.raises(_StopExecution):
            app._autenticar_sessao()

        assert "usuario_autenticado" not in app.st.session_state
        app.st.error.assert_called_once()

    def test_erro_banco_nao_vaza_detalhe_bruto_na_ui(self, monkeypatch):
        monkeypatch.setattr(app.st, "secrets", SECRETS_GOOGLE_NOMEADO)
        monkeypatch.setattr(
            app.st,
            "user",
            {
                "is_logged_in": True,
                "email": "vitor.assantos@ufape.edu.br",
                "sub": "sub-123",
                "email_verified": True,
            },
        )
        monkeypatch.setattr(
            app,
            "resolver_usuario_logado",
            MagicMock(side_effect=RuntimeError("password=segredo host=db.interno")),
        )

        with pytest.raises(_StopExecution):
            app._autenticar_sessao()

        app.st.error.assert_called_once()
        caption_chamada = app.st.caption.call_args.args[0]
        assert "db.interno" not in caption_chamada
        assert "segredo" not in caption_chamada
