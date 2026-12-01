from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import Any

import streamlit as st

from src.domain.enums import PerfilUsuario, TipoPessoa
from src.services import cadastros_service
from src.ui.components import (
    estilizar_tabela_status,
    exibir_erro_dominio,
    exibir_flash_sucesso,
    formatar_brl,
    formatar_cpf_cnpj,
    formatar_data_hora_recife,
    formatar_placa,
    obter_usuario_sessao,
    registrar_flash_sucesso,
    render_cabecalho_pagina,
    render_cabecalho_secao,
    render_pill_html,
)


@st.cache_data(ttl=30)
def _carregar_clientes(apenas_ativos: bool, busca: str) -> list[dict[str, Any]]:
    return cadastros_service.listar_clientes(
        apenas_ativos=apenas_ativos, busca=busca or None
    )


@st.cache_data(ttl=30)
def _carregar_veiculos(apenas_ativos: bool, busca: str) -> list[dict[str, Any]]:
    return cadastros_service.listar_veiculos(
        apenas_ativos=apenas_ativos, busca=busca or None
    )


@st.cache_data(ttl=30)
def _carregar_insumos(apenas_ativos: bool, busca: str) -> list[dict[str, Any]]:
    return cadastros_service.listar_insumos(
        apenas_ativos=apenas_ativos, busca=busca or None
    )


@st.cache_data(ttl=30)
def _carregar_fornecedores(apenas_ativos: bool, busca: str) -> list[dict[str, Any]]:
    return cadastros_service.listar_fornecedores(
        apenas_ativos=apenas_ativos, busca=busca or None
    )


@st.cache_data(ttl=30)
def _carregar_servicos(apenas_ativos: bool, busca: str) -> list[dict[str, Any]]:
    return cadastros_service.listar_servicos(
        apenas_ativos=apenas_ativos, busca=busca or None
    )


@st.cache_data(ttl=30)
def _carregar_materiais_servico(servico_id: str) -> list[dict[str, Any]]:
    return cadastros_service.listar_materiais_servico(servico_id)


def _executar_escrita(
    flash_chave: str,
    mensagem_sucesso: str,
    acao: Callable[[], Any],
    *,
    ao_sucesso: Callable[[], None] | None = None,
) -> None:
    try:
        acao()
    except Exception as exc:
        exibir_erro_dominio(exc)
        return
    if ao_sucesso is not None:
        ao_sucesso()
    st.cache_data.clear()
    registrar_flash_sucesso(flash_chave, mensagem_sucesso)
    st.rerun()


def _extrair_linhas_editor(editado: Any) -> list[dict[str, Any]]:
    if hasattr(editado, "to_dict"):
        return list(editado.to_dict("records"))
    return [dict(row) for row in editado]


def _cabecalho_listagem(
    chave: str,
    placeholder_busca: str,
    carregador: Callable[[bool, str], list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    exibir_flash_sucesso(chave)
    col_busca, col_ativos = st.columns([3.5, 1.2])
    busca = col_busca.text_input(
        "Busca rápida",
        placeholder=placeholder_busca,
        key=f"busca_{chave}",
    )
    exibir_inativos = col_ativos.checkbox(
        "Exibir inativos",
        value=False,
        key=f"inativos_{chave}",
    )
    registros = carregador(not exibir_inativos, busca.strip())
    qtd_ativos = sum(1 for r in registros if r.get("ativo", True))
    qtd_inativos = len(registros) - qtd_ativos
    pills = [render_pill_html(f"{len(registros)} exibido(s)", "brand")]
    if exibir_inativos and qtd_inativos > 0:
        pills.append(render_pill_html(f"{qtd_inativos} inativo(s)", "neutral"))
    st.markdown(
        f'<div class="erp-pills-inline" style="margin:0.15rem 0 0.55rem 0;">'
        f'{"".join(pills)}</div>',
        unsafe_allow_html=True,
    )
    return registros


def _render_status_e_botao(
    registro: dict[str, Any],
    *,
    chave_botao: str,
    flash_chave: str,
    rotulo_entidade: str,
    acao_status: Callable[..., Any],
    usuario_id: Any,
) -> None:
    ativo_atual = bool(registro["ativo"])
    proximo_status = not ativo_atual
    rotulo_acao = f"Inativar {rotulo_entidade}" if ativo_atual else f"Reativar {rotulo_entidade}"
    tipo_botao = "secondary" if ativo_atual else "primary"
    icone_acao = ":material/block:" if ativo_atual else ":material/check_circle:"
    c_info, c_acao = st.columns([3, 1.4])
    with c_info:
        st.caption(
            f"Status atual: **{'Ativo' if ativo_atual else 'Inativo'}** · "
            "Registros inativos preservam histórico, mas não aparecem em novos lançamentos."
        )
    clicou_status = c_acao.button(
        rotulo_acao,
        key=chave_botao,
        type=tipo_botao,
        icon=icone_acao,
        width="stretch",
    )
    if clicou_status:
        msg = (
            f"{rotulo_entidade} reativado com sucesso."
            if proximo_status
            else f"{rotulo_entidade} inativado com sucesso."
        )
        _executar_escrita(
            flash_chave,
            msg,
            lambda: acao_status(registro["id"], ativo=proximo_status, usuario_id=usuario_id),
        )


# ---------------------------------------------------------------------------
# Aba Clientes
# ---------------------------------------------------------------------------


def _render_aba_clientes(usuario: dict[str, Any]) -> None:
    registros = _cabecalho_listagem(
        "clientes",
        "Nome/Razão Social, CPF/CNPJ, telefone ou e-mail...",
        _carregar_clientes,
    )
    if registros:
        linhas = [
            {
                "Tipo": r["tipo_pessoa"],
                "CPF/CNPJ": formatar_cpf_cnpj(r["cpf_cnpj"]),
                "Nome / Razão Social": r["nome_razao_social"],
                "Telefone": r["telefone"],
                "E-mail": r["email"] or "—",
                "CNH": r["cnh"] or "—",
                "Status": "Ativo" if r["ativo"] else "Inativo",
                "Atualizado em": formatar_data_hora_recife(r["atualizado_em"]),
            }
            for r in registros
        ]
        st.dataframe(
            estilizar_tabela_status(linhas, ("Status",)),
            width="stretch",
            hide_index=True,
        )
    else:
        st.info("Nenhum cliente encontrado para o filtro informado.", icon=":material/search_off:")

    with st.expander("Novo Cliente", expanded=False, icon=":material/person_add:"):
        with st.form("form_criar_cliente"):
            c1, c2, c3 = st.columns([1, 2, 3])
            tipo_pessoa = c1.selectbox(
                "Tipo", options=[TipoPessoa.PF.value, TipoPessoa.PJ.value]
            )
            cpf_cnpj = c2.text_input("CPF ou CNPJ *", placeholder="Somente números ou com máscara")
            nome = c3.text_input("Nome / Razão Social *")

            c4, c5, c6 = st.columns(3)
            telefone = c4.text_input("Telefone *", placeholder="(81) 99999-0000")
            email = c5.text_input("E-mail", placeholder="cliente@exemplo.com")
            cnh = c6.text_input("CNH", placeholder="Opcional (PF)")

            if st.form_submit_button(
                "Cadastrar Cliente", type="primary", icon=":material/check:"
            ):
                _executar_escrita(
                    "clientes",
                    "Cliente cadastrado com sucesso.",
                    lambda: cadastros_service.criar_cliente(
                        tipo_pessoa=tipo_pessoa,
                        cpf_cnpj=cpf_cnpj,
                        nome_razao_social=nome,
                        telefone=telefone,
                        email=email or None,
                        cnh=cnh or None,
                        usuario_id=usuario["id"],
                    ),
                )

    if registros:
        with st.expander(
            "Editar ou Ativar/Inativar Cliente", expanded=False, icon=":material/edit:"
        ):
            opcoes = {str(r["id"]): r for r in registros}
            sel_id = st.selectbox(
                "Selecione o cliente",
                options=list(opcoes.keys()),
                format_func=lambda cid: (
                    f"{opcoes[cid]['nome_razao_social']} — "
                    f"{formatar_cpf_cnpj(opcoes[cid]['cpf_cnpj'])} "
                    f"[{'Ativo' if opcoes[cid]['ativo'] else 'Inativo'}]"
                ),
                key="sel_edit_cliente",
            )
            atual = opcoes[sel_id]
            with st.form(f"form_edit_cliente_{sel_id}"):
                c1, c2, c3 = st.columns([1, 2, 3])
                tipos = [TipoPessoa.PF.value, TipoPessoa.PJ.value]
                tipo_edit = c1.selectbox(
                    "Tipo", options=tipos, index=tipos.index(atual["tipo_pessoa"])
                )
                doc_edit = c2.text_input("CPF ou CNPJ *", value=atual["cpf_cnpj"])
                nome_edit = c3.text_input(
                    "Nome / Razão Social *", value=atual["nome_razao_social"]
                )

                c4, c5, c6 = st.columns(3)
                tel_edit = c4.text_input("Telefone *", value=atual["telefone"])
                email_edit = c5.text_input("E-mail", value=atual["email"] or "")
                cnh_edit = c6.text_input("CNH", value=atual["cnh"] or "")

                if st.form_submit_button(
                    "Salvar Alterações do Cliente", icon=":material/save:"
                ):
                    _executar_escrita(
                        "clientes",
                        "Cliente atualizado com sucesso.",
                        lambda: cadastros_service.atualizar_cliente(
                            atual["id"],
                            tipo_pessoa=tipo_edit,
                            cpf_cnpj=doc_edit,
                            nome_razao_social=nome_edit,
                            telefone=tel_edit,
                            email=email_edit or None,
                            cnh=cnh_edit or None,
                            usuario_id=usuario["id"],
                        ),
                    )

            _render_status_e_botao(
                atual,
                chave_botao=f"btn_status_cliente_{sel_id}",
                flash_chave="clientes",
                rotulo_entidade="Cliente",
                acao_status=cadastros_service.alterar_status_cliente,
                usuario_id=usuario["id"],
            )


# ---------------------------------------------------------------------------
# Aba Veículos
# ---------------------------------------------------------------------------


def _render_aba_veiculos(usuario: dict[str, Any]) -> None:
    registros = _cabecalho_listagem(
        "veiculos",
        "Placa, chassi, Renavam, marca/modelo ou cor...",
        _carregar_veiculos,
    )
    if registros:
        linhas = [
            {
                "Placa": formatar_placa(r["placa"]),
                "Chassi": r["chassi"],
                "Renavam": r["renavam"] or "— (0 km)",
                "Marca / Modelo": r["marca_modelo"],
                "Ano": str(r["ano_modelo"]) if r["ano_modelo"] is not None else "—",
                "Cor": r["cor"] or "—",
                "Status": "Ativo" if r["ativo"] else "Inativo",
                "Atualizado em": formatar_data_hora_recife(r["atualizado_em"]),
            }
            for r in registros
        ]
        st.dataframe(
            estilizar_tabela_status(linhas, ("Status",)),
            width="stretch",
            hide_index=True,
        )
    else:
        st.info("Nenhum veículo encontrado para o filtro informado.", icon=":material/search_off:")

    with st.expander(
        "Novo Veículo (inclusive 1º Emplacamento 0 km)",
        expanded=False,
        icon=":material/directions_car:",
    ):
        with st.form("form_criar_veiculo"):
            c1, c2, c3 = st.columns(3)
            chassi = c1.text_input("Chassi *", placeholder="Ex.: 9BWZZZ377VT004251")
            placa = c2.text_input(
                "Placa",
                placeholder="ABC-1234 ou ABC1D23 (vazio se 0 km)",
            )
            renavam = c3.text_input(
                "Renavam", placeholder="9 a 11 dígitos (vazio se 0 km)"
            )

            c4, c5, c6 = st.columns([3, 1, 1])
            marca_modelo = c4.text_input(
                "Marca / Modelo *", placeholder="Ex.: VW Polo Track 1.0"
            )
            ano_modelo = c5.number_input(
                "Ano/Modelo",
                min_value=1950,
                max_value=2100,
                value=None,
                step=1,
                placeholder="2026",
            )
            cor = c6.text_input("Cor", placeholder="Ex.: Branco")

            if st.form_submit_button(
                "Cadastrar Veículo", type="primary", icon=":material/check:"
            ):
                _executar_escrita(
                    "veiculos",
                    "Veículo cadastrado com sucesso.",
                    lambda: cadastros_service.criar_veiculo(
                        chassi=chassi,
                        marca_modelo=marca_modelo,
                        placa=placa or None,
                        renavam=renavam or None,
                        ano_modelo=int(ano_modelo) if ano_modelo is not None else None,
                        cor=cor or None,
                        usuario_id=usuario["id"],
                    ),
                )

    if registros:
        with st.expander(
            "Editar ou Ativar/Inativar Veículo", expanded=False, icon=":material/edit:"
        ):
            opcoes = {str(r["id"]): r for r in registros}
            sel_id = st.selectbox(
                "Selecione o veículo",
                options=list(opcoes.keys()),
                format_func=lambda vid: (
                    f"{formatar_placa(opcoes[vid]['placa'])} · "
                    f"{opcoes[vid]['marca_modelo']} · {opcoes[vid]['chassi']} "
                    f"[{'Ativo' if opcoes[vid]['ativo'] else 'Inativo'}]"
                ),
                key="sel_edit_veiculo",
            )
            atual = opcoes[sel_id]
            with st.form(f"form_edit_veiculo_{sel_id}"):
                c1, c2, c3 = st.columns(3)
                chassi_edit = c1.text_input("Chassi *", value=atual["chassi"])
                placa_edit = c2.text_input("Placa", value=atual["placa"] or "")
                renavam_edit = c3.text_input("Renavam", value=atual["renavam"] or "")

                c4, c5, c6 = st.columns([3, 1, 1])
                marca_edit = c4.text_input(
                    "Marca / Modelo *", value=atual["marca_modelo"]
                )
                ano_edit = c5.number_input(
                    "Ano/Modelo",
                    min_value=1950,
                    max_value=2100,
                    value=atual["ano_modelo"],
                    step=1,
                )
                limpar_ano = c5.checkbox("Limpar ano/modelo", value=False)
                cor_edit = c6.text_input("Cor", value=atual["cor"] or "")

                if st.form_submit_button(
                    "Salvar Alterações do Veículo", icon=":material/save:"
                ):
                    _executar_escrita(
                        "veiculos",
                        "Veículo atualizado com sucesso.",
                        lambda: cadastros_service.atualizar_veiculo(
                            atual["id"],
                            chassi=chassi_edit,
                            marca_modelo=marca_edit,
                            placa=placa_edit or None,
                            renavam=renavam_edit or None,
                            ano_modelo=None
                            if (limpar_ano or ano_edit is None)
                            else int(ano_edit),
                            cor=cor_edit or None,
                            usuario_id=usuario["id"],
                        ),
                    )

            _render_status_e_botao(
                atual,
                chave_botao=f"btn_status_veiculo_{sel_id}",
                flash_chave="veiculos",
                rotulo_entidade="Veículo",
                acao_status=cadastros_service.alterar_status_veiculo,
                usuario_id=usuario["id"],
            )


# ---------------------------------------------------------------------------
# Aba Insumos
# ---------------------------------------------------------------------------


def _render_aba_insumos(usuario: dict[str, Any]) -> None:
    registros = _cabecalho_listagem(
        "insumos",
        "Nome, categoria ou localização...",
        _carregar_insumos,
    )
    if registros:
        linhas = [
            {
                "Nome": r["nome"],
                "Categoria": r["categoria"],
                "Unidade": r["unidade_medida"],
                "Localização": r["localizacao"],
                "Saldo Atual": f"{r['saldo_atual']:.2f}",
                "Estoque Mínimo": f"{r['estoque_minimo']:.2f}",
                "Custo Médio": formatar_brl(r["custo_medio_atual"]),
                "Status": "Ativo" if r["ativo"] else "Inativo",
            }
            for r in registros
        ]
        st.dataframe(
            estilizar_tabela_status(linhas, ("Status",)),
            width="stretch",
            hide_index=True,
        )
        st.caption(
            "Saldo atual e custo médio são atualizados exclusivamente por Compras, Estoque e OS."
        )
    else:
        st.info("Nenhum insumo encontrado para o filtro informado.", icon=":material/search_off:")

    with st.expander("Novo Insumo", expanded=False, icon=":material/add_box:"):
        with st.form("form_criar_insumo"):
            c1, c2, c3 = st.columns([2, 1, 1])
            nome = c1.text_input("Nome *", placeholder="Ex.: Envelope pardo A4")
            categoria = c2.text_input("Categoria *", placeholder="Ex.: Papelaria")
            unidade = c3.text_input("Unidade *", placeholder="un, folha, cx...")

            c4, c5 = st.columns([2, 1])
            localizacao = c4.text_input(
                "Localização física *", placeholder="Ex.: Armário 1 - Prateleira A"
            )
            minimo = c5.number_input(
                "Estoque mínimo", min_value=0.0, value=0.0, step=1.0, format="%.2f"
            )

            if st.form_submit_button(
                "Cadastrar Insumo", type="primary", icon=":material/check:"
            ):
                _executar_escrita(
                    "insumos",
                    "Insumo cadastrado com sucesso.",
                    lambda: cadastros_service.criar_insumo(
                        nome=nome,
                        categoria=categoria,
                        unidade_medida=unidade,
                        localizacao=localizacao,
                        estoque_minimo=minimo,
                        usuario_id=usuario["id"],
                    ),
                )

    if registros:
        with st.expander(
            "Editar ou Ativar/Inativar Insumo", expanded=False, icon=":material/edit:"
        ):
            opcoes = {str(r["id"]): r for r in registros}
            sel_id = st.selectbox(
                "Selecione o insumo",
                options=list(opcoes.keys()),
                format_func=lambda iid: (
                    f"{opcoes[iid]['nome']} ({opcoes[iid]['unidade_medida']}) "
                    f"[{'Ativo' if opcoes[iid]['ativo'] else 'Inativo'}]"
                ),
                key="sel_edit_insumo",
            )
            atual = opcoes[sel_id]
            with st.form(f"form_edit_insumo_{sel_id}"):
                c1, c2, c3 = st.columns([2, 1, 1])
                nome_edit = c1.text_input("Nome *", value=atual["nome"])
                cat_edit = c2.text_input("Categoria *", value=atual["categoria"])
                un_edit = c3.text_input("Unidade *", value=atual["unidade_medida"])

                c4, c5 = st.columns([2, 1])
                loc_edit = c4.text_input("Localização física *", value=atual["localizacao"])
                min_edit = c5.number_input(
                    "Estoque mínimo",
                    min_value=0.0,
                    value=float(atual["estoque_minimo"]),
                    step=1.0,
                    format="%.2f",
                )

                if st.form_submit_button(
                    "Salvar Alterações do Insumo", icon=":material/save:"
                ):
                    _executar_escrita(
                        "insumos",
                        "Insumo atualizado com sucesso.",
                        lambda: cadastros_service.atualizar_insumo(
                            atual["id"],
                            nome=nome_edit,
                            categoria=cat_edit,
                            unidade_medida=un_edit,
                            localizacao=loc_edit,
                            estoque_minimo=min_edit,
                            usuario_id=usuario["id"],
                        ),
                    )

            _render_status_e_botao(
                atual,
                chave_botao=f"btn_status_insumo_{sel_id}",
                flash_chave="insumos",
                rotulo_entidade="Insumo",
                acao_status=cadastros_service.alterar_status_insumo,
                usuario_id=usuario["id"],
            )


# ---------------------------------------------------------------------------
# Aba Fornecedores
# ---------------------------------------------------------------------------


def _render_aba_fornecedores(usuario: dict[str, Any]) -> None:
    registros = _cabecalho_listagem(
        "fornecedores",
        "Nome fantasia, CPF/CNPJ, telefone ou categoria...",
        _carregar_fornecedores,
    )
    if registros:
        linhas = [
            {
                "Nome Fantasia": r["nome_fantasia"],
                "CPF/CNPJ": formatar_cpf_cnpj(r["cnpj_cpf"]),
                "Telefone": r["telefone"] or "—",
                "Categoria": r["categoria"] or "—",
                "Status": "Ativo" if r["ativo"] else "Inativo",
                "Atualizado em": formatar_data_hora_recife(r["atualizado_em"]),
            }
            for r in registros
        ]
        st.dataframe(
            estilizar_tabela_status(linhas, ("Status",)),
            width="stretch",
            hide_index=True,
        )
    else:
        st.info(
            "Nenhum fornecedor encontrado para o filtro informado.",
            icon=":material/search_off:",
        )

    with st.expander("Novo Fornecedor", expanded=False, icon=":material/storefront:"):
        with st.form("form_criar_fornecedor"):
            c1, c2 = st.columns([2, 1])
            nome_fantasia = c1.text_input("Nome Fantasia *")
            cnpj_cpf = c2.text_input("CPF ou CNPJ", placeholder="Opcional")

            c3, c4 = st.columns(2)
            telefone = c3.text_input("Telefone", placeholder="(81) 3000-0000")
            categoria = c4.text_input("Categoria", placeholder="Ex.: Papelaria, Informática")

            if st.form_submit_button(
                "Cadastrar Fornecedor", type="primary", icon=":material/check:"
            ):
                _executar_escrita(
                    "fornecedores",
                    "Fornecedor cadastrado com sucesso.",
                    lambda: cadastros_service.criar_fornecedor(
                        nome_fantasia=nome_fantasia,
                        cnpj_cpf=cnpj_cpf or None,
                        telefone=telefone or None,
                        categoria=categoria or None,
                        usuario_id=usuario["id"],
                    ),
                )

    if registros:
        with st.expander(
            "Editar ou Ativar/Inativar Fornecedor", expanded=False, icon=":material/edit:"
        ):
            opcoes = {str(r["id"]): r for r in registros}
            sel_id = st.selectbox(
                "Selecione o fornecedor",
                options=list(opcoes.keys()),
                format_func=lambda fid: (
                    f"{opcoes[fid]['nome_fantasia']} — "
                    f"{formatar_cpf_cnpj(opcoes[fid]['cnpj_cpf'])} "
                    f"[{'Ativo' if opcoes[fid]['ativo'] else 'Inativo'}]"
                ),
                key="sel_edit_fornecedor",
            )
            atual = opcoes[sel_id]
            with st.form(f"form_edit_fornecedor_{sel_id}"):
                c1, c2 = st.columns([2, 1])
                nome_edit = c1.text_input("Nome Fantasia *", value=atual["nome_fantasia"])
                doc_edit = c2.text_input("CPF ou CNPJ", value=atual["cnpj_cpf"] or "")

                c3, c4 = st.columns(2)
                tel_edit = c3.text_input("Telefone", value=atual["telefone"] or "")
                cat_edit = c4.text_input("Categoria", value=atual["categoria"] or "")

                if st.form_submit_button(
                    "Salvar Alterações do Fornecedor", icon=":material/save:"
                ):
                    _executar_escrita(
                        "fornecedores",
                        "Fornecedor atualizado com sucesso.",
                        lambda: cadastros_service.atualizar_fornecedor(
                            atual["id"],
                            nome_fantasia=nome_edit,
                            cnpj_cpf=doc_edit or None,
                            telefone=tel_edit or None,
                            categoria=cat_edit or None,
                            usuario_id=usuario["id"],
                        ),
                    )

            _render_status_e_botao(
                atual,
                chave_botao=f"btn_status_fornecedor_{sel_id}",
                flash_chave="fornecedores",
                rotulo_entidade="Fornecedor",
                acao_status=cadastros_service.alterar_status_fornecedor,
                usuario_id=usuario["id"],
            )


# ---------------------------------------------------------------------------
# Aba Catálogo de Serviços e Kit de Materiais
# ---------------------------------------------------------------------------


def _render_kit_materiais(
    servico: dict[str, Any],
    *,
    eh_admin: bool,
    usuario: dict[str, Any],
) -> None:
    servico_id_str = str(servico["id"])
    materiais_atuais = _carregar_materiais_servico(servico_id_str)

    with st.container(border=True):
        ticket_est = Decimal(str(servico["valor_honorario_padrao"])) + Decimal(
            str(servico["valor_taxa_detran_estimada"])
        )
        render_cabecalho_secao(
            f"Kit de Materiais — {servico['nome']}",
            (
                f"Ticket estimado: {formatar_brl(ticket_est)} · "
                f"SLA: {servico['sla_dias_corridos']} dia(s) · "
                f"Vistoria: {'Obrigatória' if servico['exige_vistoria'] else 'Dispensada'}"
            ),
            pill=(f"{len(materiais_atuais)} item(ns) no kit", "brand"),
        )
        if materiais_atuais:
            st.dataframe(
                estilizar_tabela_status(
                    [
                        {
                            "Insumo": m["insumo_nome"],
                            "Unidade": m["unidade_medida"],
                            "Quantidade Padrão": f"{m['quantidade_padrao']:.2f}",
                            "Status do Insumo": "Ativo" if m["insumo_ativo"] else "Inativo",
                        }
                        for m in materiais_atuais
                    ],
                    ("Status do Insumo",),
                ),
                width="stretch",
                hide_index=True,
            )
            if any(not m["insumo_ativo"] for m in materiais_atuais):
                st.warning(
                    "Há insumo(s) inativo(s) neste kit. Ao salvar alterações, "
                    "apenas insumos ativos poderão permanecer.",
                    icon=":material/warning:",
                )
        else:
            st.info(
                "Este serviço não possui insumos vinculados ao kit.",
                icon=":material/inventory_2:",
            )

        if not eh_admin:
            return

        insumos_ativos = _carregar_insumos(True, "")
        mapa_atuais = {m["insumo_id"]: m["quantidade_padrao"] for m in materiais_atuais}
        linhas_editor = [
            {
                "insumo_id": str(ins["id"]),
                "Usar": ins["id"] in mapa_atuais,
                "Insumo": ins["nome"],
                "Unidade": ins["unidade_medida"],
                "Quantidade": float(mapa_atuais.get(ins["id"], Decimal("1.00"))),
            }
            for ins in insumos_ativos
        ]
        if not linhas_editor:
            st.warning(
                "Cadastre ao menos um insumo ativo para configurar o kit do serviço.",
                icon=":material/warning:",
            )
            if materiais_atuais and st.button(
                "Limpar Kit de Materiais", key=f"btn_limpar_kit_{servico_id_str}"
            ):
                _executar_escrita(
                    "catalogo",
                    "Kit de materiais limpo com sucesso.",
                    lambda: cadastros_service.definir_materiais_servico(
                        servico["id"],
                        [],
                        usuario_id=usuario["id"],
                    ),
                )
            return

        chave_versao = f"_kit_ver_{servico_id_str}"
        versao_kit = int(st.session_state.get(chave_versao, 0))

        with st.form(f"form_kit_servico_{servico_id_str}"):
            editado = st.data_editor(
                linhas_editor,
                hide_index=True,
                width="stretch",
                column_order=("Usar", "Insumo", "Unidade", "Quantidade"),
                disabled=("Insumo", "Unidade"),
                column_config={
                    "Usar": st.column_config.CheckboxColumn("No Kit?"),
                    "Quantidade": st.column_config.NumberColumn(
                        "Quantidade Padrão", min_value=0.01, step=1.0, format="%.2f"
                    ),
                },
                key=f"editor_kit_{servico_id_str}_v{versao_kit}",
            )
            if st.form_submit_button(
                "Salvar Kit de Materiais", type="primary", icon=":material/save:"
            ):
                def _salvar_kit() -> None:
                    linhas = _extrair_linhas_editor(editado)
                    materiais_selecionados = [
                        {
                            "insumo_id": row["insumo_id"],
                            "quantidade_padrao": row.get("Quantidade"),
                        }
                        for row in linhas
                        if row.get("Usar")
                    ]
                    cadastros_service.definir_materiais_servico(
                        servico["id"],
                        materiais_selecionados,
                        usuario_id=usuario["id"],
                    )

                _executar_escrita(
                    "catalogo",
                    "Kit de materiais atualizado com sucesso.",
                    _salvar_kit,
                    ao_sucesso=lambda: st.session_state.__setitem__(
                        chave_versao, versao_kit + 1
                    ),
                )


def _render_aba_catalogo(usuario: dict[str, Any]) -> None:
    eh_admin = usuario.get("perfil") == PerfilUsuario.ADMIN
    if not eh_admin:
        st.info(
            "Perfil OPERADOR: visualização somente leitura. "
            "Apenas usuários ADMIN podem criar, editar, inativar serviços ou alterar kits.",
            icon=":material/lock:",
        )

    registros = _cabecalho_listagem(
        "catalogo",
        "Nome ou descrição do serviço...",
        _carregar_servicos,
    )
    if registros:
        linhas = [
            {
                "Serviço": r["nome"],
                "Honorário Padrão": formatar_brl(r["valor_honorario_padrao"]),
                "Taxa Detran Est.": formatar_brl(r["valor_taxa_detran_estimada"]),
                "SLA (dias)": r["sla_dias_corridos"],
                "Vistoria": "Sim" if r["exige_vistoria"] else "Não",
                "Itens no Kit": r["total_materiais"],
                "Status": "Ativo" if r["ativo"] else "Inativo",
            }
            for r in registros
        ]
        st.dataframe(
            estilizar_tabela_status(linhas, ("Status",)),
            width="stretch",
            hide_index=True,
        )
    else:
        st.info("Nenhum serviço encontrado para o filtro informado.", icon=":material/search_off:")

    if eh_admin:
        with st.expander("Novo Serviço no Catálogo", expanded=False, icon=":material/post_add:"):
            with st.form("form_criar_servico"):
                c1, c2 = st.columns([2, 3])
                nome = c1.text_input("Nome do Serviço *")
                descricao = c2.text_input("Descrição")

                c3, c4, c5, c6 = st.columns([1, 1, 1, 1])
                honorario = c3.number_input(
                    "Honorário Padrão (R$) *",
                    min_value=0.0,
                    value=150.0,
                    step=10.0,
                    format="%.2f",
                )
                taxa = c4.number_input(
                    "Taxa Detran Est. (R$) *",
                    min_value=0.0,
                    value=100.0,
                    step=10.0,
                    format="%.2f",
                )
                sla = c5.number_input("SLA (dias corridos) *", min_value=1, value=5, step=1)
                exige_vistoria = c6.checkbox("Exige vistoria", value=True)

                if st.form_submit_button(
                    "Cadastrar Serviço", type="primary", icon=":material/check:"
                ):
                    _executar_escrita(
                        "catalogo",
                        "Serviço cadastrado com sucesso.",
                        lambda: cadastros_service.criar_servico(
                            nome=nome,
                            descricao=descricao or None,
                            valor_honorario_padrao=honorario,
                            valor_taxa_detran_estimada=taxa,
                            sla_dias_corridos=sla,
                            exige_vistoria=exige_vistoria,
                            usuario_id=usuario["id"],
                        ),
                    )

    if registros:
        opcoes = {str(r["id"]): r for r in registros}
        sel_id = st.selectbox(
            "Selecionar serviço para visualizar kit de materiais"
            + (" / editar" if eh_admin else ""),
            options=list(opcoes.keys()),
            format_func=lambda sid: (
                f"{opcoes[sid]['nome']} "
                f"[{'Ativo' if opcoes[sid]['ativo'] else 'Inativo'}]"
            ),
            key="sel_catalogo_servico",
        )
        atual = opcoes[sel_id]

        if eh_admin:
            with st.expander(
                "Editar ou Ativar/Inativar Serviço", expanded=False, icon=":material/edit:"
            ):
                with st.form(f"form_edit_servico_{sel_id}"):
                    c1, c2 = st.columns([2, 3])
                    nome_edit = c1.text_input("Nome do Serviço *", value=atual["nome"])
                    desc_edit = c2.text_input("Descrição", value=atual["descricao"] or "")

                    c3, c4, c5, c6 = st.columns([1, 1, 1, 1])
                    hon_edit = c3.number_input(
                        "Honorário Padrão (R$) *",
                        min_value=0.0,
                        value=float(atual["valor_honorario_padrao"]),
                        step=10.0,
                        format="%.2f",
                    )
                    taxa_edit = c4.number_input(
                        "Taxa Detran Est. (R$) *",
                        min_value=0.0,
                        value=float(atual["valor_taxa_detran_estimada"]),
                        step=10.0,
                        format="%.2f",
                    )
                    sla_edit = c5.number_input(
                        "SLA (dias corridos) *",
                        min_value=1,
                        value=int(atual["sla_dias_corridos"]),
                        step=1,
                    )
                    vist_edit = c6.checkbox(
                        "Exige vistoria", value=bool(atual["exige_vistoria"])
                    )

                    if st.form_submit_button(
                        "Salvar Alterações do Serviço", icon=":material/save:"
                    ):
                        _executar_escrita(
                            "catalogo",
                            "Serviço atualizado com sucesso.",
                            lambda: cadastros_service.atualizar_servico(
                                atual["id"],
                                nome=nome_edit,
                                descricao=desc_edit or None,
                                valor_honorario_padrao=hon_edit,
                                valor_taxa_detran_estimada=taxa_edit,
                                sla_dias_corridos=sla_edit,
                                exige_vistoria=vist_edit,
                                usuario_id=usuario["id"],
                            ),
                        )

                _render_status_e_botao(
                    atual,
                    chave_botao=f"btn_status_servico_{sel_id}",
                    flash_chave="catalogo",
                    rotulo_entidade="Serviço",
                    acao_status=cadastros_service.alterar_status_servico,
                    usuario_id=usuario["id"],
                )

        _render_kit_materiais(atual, eh_admin=eh_admin, usuario=usuario)


# ---------------------------------------------------------------------------
# Renderização Principal da Página
# ---------------------------------------------------------------------------


def render_pagina_cadastros() -> None:
    usuario = obter_usuario_sessao()
    render_cabecalho_pagina(
        "Cadastros Base",
        "Gestão cadastral de Clientes, Veículos, Insumos, Fornecedores e Catálogo de Serviços.",
        modulo="DADOS MESTRES · GOVERNANÇA CADASTRAL",
        usuario=usuario,
    )

    tab_clientes, tab_veiculos, tab_insumos, tab_fornecedores, tab_catalogo = st.tabs(
        ["Clientes", "Veículos", "Insumos", "Fornecedores", "Catálogo de Serviços"]
    )
    with tab_clientes:
        _render_aba_clientes(usuario)
    with tab_veiculos:
        _render_aba_veiculos(usuario)
    with tab_insumos:
        _render_aba_insumos(usuario)
    with tab_fornecedores:
        _render_aba_fornecedores(usuario)
    with tab_catalogo:
        _render_aba_catalogo(usuario)


render_pagina_cadastros()
