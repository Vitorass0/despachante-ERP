from __future__ import annotations

import logging
import re
import tomllib
from collections.abc import Mapping
from typing import TYPE_CHECKING

import streamlit as st

from src.core.auth import resolver_usuario_logado, revalidar_usuario_sessao
from src.core.clock import agora
from src.core.exceptions import PermissaoNegadaError
from src.ui.components import esc, render_pill_html
from src.ui.styles import aplicar_tema_enterprise

if TYPE_CHECKING:
    from streamlit.navigation.page import StreamlitPage

_LOGGER = logging.getLogger(__name__)


_OIDC_CHAVES_COMPARTILHADAS = ("redirect_uri", "cookie_secret")
_OIDC_CHAVES_PROVEDOR = ("client_id", "client_secret", "server_metadata_url")


def _tem_chaves_preenchidas(cfg: object, chaves: tuple[str, ...]) -> bool:
    if not isinstance(cfg, Mapping):
        return False
    return all(bool(str(cfg.get(k) or "").strip()) for k in chaves)


def _obter_provedor_google() -> tuple[bool, str | None]:
    """Detecta configuração OIDC completa em st.secrets ([auth.google] ou [auth] padrão)."""
    try:
        auth_cfg = st.secrets.get("auth")
    except Exception:
        return False, None

    if not _tem_chaves_preenchidas(auth_cfg, _OIDC_CHAVES_COMPARTILHADAS):
        return False, None

    assert isinstance(auth_cfg, Mapping)
    if _tem_chaves_preenchidas(auth_cfg.get("google"), _OIDC_CHAVES_PROVEDOR):
        return True, "google"

    if _tem_chaves_preenchidas(auth_cfg, _OIDC_CHAVES_PROVEDOR):
        return True, None

    return False, None


def _chaves_faltantes(cfg: Mapping[str, object], chaves: tuple[str, ...]) -> list[str]:
    return [k for k in chaves if not str(cfg.get(k) or "").strip()]


def _diagnosticar_auth_nao_configurado() -> str:
    """Retorna diagnóstico seguro (apenas nomes de chaves/erro TOML, nunca valores)."""
    try:
        chaves_topo = list(st.secrets.keys())
    except Exception as exc:
        causa = exc.__cause__
        if isinstance(causa, tomllib.TOMLDecodeError):
            pos = re.search(r"\(at line (\d+), column (\d+)\)", str(causa))
            if pos:
                return (
                    "Erro de sintaxe TOML nos Secrets "
                    f"(linha {pos.group(1)}, coluna {pos.group(2)})."
                )
            return "Erro de sintaxe TOML nos Secrets."
        return "Arquivo ou painel de Secrets não configurado ou ilegível."

    if "auth" not in st.secrets:
        return (
            "Seção `[auth]` não encontrada em `st.secrets`. "
            f"Chaves de topo detectadas: `{chaves_topo}`."
        )

    auth_cfg = st.secrets.get("auth")
    if not isinstance(auth_cfg, Mapping):
        return "A entrada `auth` em `st.secrets` precisa ser uma tabela `[auth]`."

    faltantes_auth = _chaves_faltantes(auth_cfg, _OIDC_CHAVES_COMPARTILHADAS)
    if faltantes_auth:
        return f"Chave(s) ausente(s) ou vazia(s) em `[auth]`: `{faltantes_auth}`."

    google_cfg = auth_cfg.get("google")
    if isinstance(google_cfg, Mapping):
        faltantes_google = _chaves_faltantes(google_cfg, _OIDC_CHAVES_PROVEDOR)
        if faltantes_google:
            return f"Chave(s) ausente(s) ou vazia(s) em `[auth.google]`: `{faltantes_google}`."

    faltantes_padrao = _chaves_faltantes(auth_cfg, _OIDC_CHAVES_PROVEDOR)
    return (
        "Seção `[auth.google]` ausente (ou não é tabela) e chave(s) faltante(s) em `[auth]`: "
        f"`{faltantes_padrao}`."
    )


def _disparar_login_google(provider: str | None) -> None:
    if provider is None:
        st.login()
    else:
        st.login(provider)


def _token_expirado() -> bool:
    exp = st.user.get("exp")
    if isinstance(exp, (int, float)) and not isinstance(exp, bool):
        return agora().timestamp() >= float(exp)
    return False


def _renderizar_tela_login(auth_configurado: bool, provider: str | None) -> None:
    aplicar_tema_enterprise()
    st.markdown(
        '<div class="erp-eyebrow-row">'
        '<span class="erp-eyebrow">DETRAN-PE · PLATAFORMA INTERNA</span>'
        f'<div class="erp-pills-inline">'
        f'{render_pill_html("Acesso Restrito SSO", "brand")}'
        f'{render_pill_html("America/Recife", "neutral")}'
        f"</div></div>",
        unsafe_allow_html=True,
    )
    st.title("ERP Despachante Detran-PE")
    st.caption(
        "Plataforma corporativa de atendimento documental, esteira Detran-PE, "
        "controle de estoque e conciliação financeira."
    )
    st.divider()

    if not auth_configurado:
        st.warning(
            "Autenticação Google OIDC ainda não configurada. "
            "Configure `[auth]` e `[auth.google]` em `.streamlit/secrets.toml` "
            "(veja `.streamlit/secrets.toml.example`)."
        )
        st.caption(f"Diagnóstico: {_diagnosticar_auth_nao_configurado()}")
        st.stop()

    col_info, col_esc = st.columns([1.2, 1])
    with col_info:
        st.info("Faça login com sua conta Google autorizada para acessar o sistema.")
        if st.button("Entrar com Google", type="primary", icon=":material/login:"):
            _disparar_login_google(provider)
    with col_esc:
        st.markdown(
            '<div class="erp-auth-panel">'
            '<div class="erp-eyebrow">GOVERNANÇA OPERACIONAL</div>'
            '<ul class="erp-auth-list">'
            "<li>Controle de SLA e protocolo na esteira Detran-PE</li>"
            "<li>Separação estrita entre Honorários e Repasses DUA</li>"
            "<li>Ledger auditável de estoque e baixas financeiras</li>"
            "</ul>"
            "</div>",
            unsafe_allow_html=True,
        )
    st.stop()


def _renderizar_acesso_negado(email: str, motivo: str) -> None:
    aplicar_tema_enterprise()
    st.title("Acesso negado")
    st.error(motivo)
    if email:
        st.caption(f"Conta autenticada no Google: `{email}`")
    st.info(
        "Se você precisa de acesso ao ERP, solicite ao administrador o cadastro "
        "do seu e-mail na tabela `usuarios`."
    )
    if st.button("Sair / Trocar conta", type="primary", icon=":material/logout:"):
        st.session_state.pop("usuario_autenticado", None)
        st.logout()
    st.stop()


def _autenticar_sessao() -> dict:
    auth_configurado, provider = _obter_provedor_google()

    if not auth_configurado:
        st.session_state.pop("usuario_autenticado", None)
        _renderizar_tela_login(auth_configurado, provider)

    if st.user.get("is_logged_in") is not True:
        st.session_state.pop("usuario_autenticado", None)
        _renderizar_tela_login(auth_configurado, provider)

    if _token_expirado():
        st.session_state.pop("usuario_autenticado", None)
        st.logout()
        st.stop()

    email = str(st.user.get("email") or "").strip().lower()
    google_sub = str(st.user.get("sub") or "").strip()
    email_verified = st.user.get("email_verified") is True

    sessao_atual = st.session_state.get("usuario_autenticado")

    try:
        if not email_verified:
            raise PermissaoNegadaError("Acesso negado: e-mail Google não verificado.")

        if (
            not isinstance(sessao_atual, Mapping)
            or not sessao_atual.get("id")
            or sessao_atual.get("email") != email
            or sessao_atual.get("google_sub") != google_sub
        ):
            usuario = resolver_usuario_logado(
                email=email,
                google_sub=google_sub,
                email_verified=email_verified,
            )
        else:
            usuario = revalidar_usuario_sessao(sessao_atual["id"])
            if usuario.get("email") != email or usuario.get("google_sub") != google_sub:
                usuario = resolver_usuario_logado(
                    email=email,
                    google_sub=google_sub,
                    email_verified=email_verified,
                )
    except PermissaoNegadaError as exc:
        st.session_state.pop("usuario_autenticado", None)
        _renderizar_acesso_negado(email, str(exc))
    except Exception:
        _LOGGER.exception("Falha ao validar credenciais do usuário no banco de dados.")
        st.error("Não foi possível validar suas credenciais no banco de dados.")
        st.caption("Verifique a conexão com o banco ou tente novamente em instantes.")
        if st.button("Sair"):
            st.session_state.pop("usuario_autenticado", None)
            st.logout()
            st.stop()
        st.stop()

    st.session_state["usuario_autenticado"] = usuario
    return usuario


def _construir_navegacao() -> StreamlitPage:
    paginas = {
        "Principal": [
            st.Page(
                "src/ui/pages/01_visao_geral.py",
                title="Visão Geral",
                icon=":material/dashboard:",
                default=True,
            ),
        ],
        "Operação e Cadastros": [
            st.Page(
                "src/ui/pages/02_cadastros.py",
                title="Cadastros",
                icon=":material/badge:",
            ),
            st.Page(
                "src/ui/pages/03_compras.py",
                title="Compras",
                icon=":material/shopping_cart:",
            ),
            st.Page(
                "src/ui/pages/04_estoque.py",
                title="Estoque",
                icon=":material/inventory_2:",
            ),
            st.Page(
                "src/ui/pages/05_vendas_agenda.py",
                title="Vendas e Agenda",
                icon=":material/calendar_month:",
            ),
            st.Page(
                "src/ui/pages/06_operacional_detran.py",
                title="Operacional Detran-PE",
                icon=":material/account_balance:",
            ),
        ],
        "Gestão": [
            st.Page(
                "src/ui/pages/07_financeiro.py",
                title="Financeiro",
                icon=":material/account_balance_wallet:",
            ),
        ],
    }
    return st.navigation(paginas)


def main() -> None:
    st.set_page_config(
        page_title="ERP Despachante Detran-PE",
        page_icon=":material/directions_car:",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    aplicar_tema_enterprise()
    usuario = _autenticar_sessao()

    with st.sidebar:
        perfil = str(usuario.get("perfil") or "")
        var_perfil = "brand" if perfil == "ADMIN" else "neutral"
        st.markdown(
            '<div class="erp-brand-box">'
            '<div class="erp-brand-kicker">DETRAN-PE · RECIFE</div>'
            '<div class="erp-brand-title">ERP Despachante</div>'
            "</div>"
            '<div class="erp-user-box">'
            '<div class="erp-user-top">'
            f'<span class="erp-user-name">{esc(usuario.get("nome"))}</span>'
            f"{render_pill_html(perfil, var_perfil)}"
            "</div>"
            f'<div class="erp-user-email">{esc(usuario.get("email"))}</div>'
            "</div>",
            unsafe_allow_html=True,
        )
        if st.button("Sair", icon=":material/logout:", width="stretch"):
            st.session_state.pop("usuario_autenticado", None)
            st.logout()
            st.stop()

    pagina = _construir_navegacao()
    pagina.run()


if __name__ == "__main__":
    main()
