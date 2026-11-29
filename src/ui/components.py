from __future__ import annotations

import streamlit as st


def render_pagina_em_construcao(titulo: str, resumo: str) -> None:
    """Renderiza página inicial de módulo enquanto a funcionalidade ainda está em construção."""
    usuario = st.session_state.get("usuario_autenticado")
    st.title(titulo)
    st.info(f"Módulo em desenvolvimento: {resumo}")
    if usuario:
        st.caption(
            f"Autenticado como **{usuario['nome']}** (`{usuario['email']}`) — "
            f"Perfil: `{usuario['perfil']}`"
        )
