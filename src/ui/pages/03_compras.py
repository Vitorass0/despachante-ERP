from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import streamlit as st

from src.core.clock import agora, combinar_data_ui
from src.domain.enums import FormaPagamento, PerfilUsuario, StatusCompra
from src.services import cadastros_service, compras_service
from src.ui.components import (
    estilizar_tabela_status,
    executar_escrita_ui,
    exibir_flash_sucesso,
    formatar_brl,
    formatar_data_br,
    formatar_data_hora_recife,
    obter_usuario_sessao,
    render_cabecalho_pagina,
    render_cabecalho_secao,
    render_kv_card,
    render_pill_html,
    render_selo_selecao,
)

_CHAVE_ITENS = "compras_itens_rascunho"

_ROTULOS_FORMA_PAGAMENTO: dict[str, str] = {
    FormaPagamento.PIX: "PIX",
    FormaPagamento.DINHEIRO: "Dinheiro",
    FormaPagamento.CARTAO_CREDITO: "Cartão de Crédito",
    FormaPagamento.CARTAO_DEBITO: "Cartão de Débito",
    FormaPagamento.BOLETO: "Boleto",
    FormaPagamento.TRANSFERENCIA: "Transferência",
}


@st.cache_data(ttl=30)
def _carregar_fornecedores_ativos() -> list[dict[str, Any]]:
    return cadastros_service.listar_fornecedores(apenas_ativos=True)


@st.cache_data(ttl=30)
def _carregar_insumos_ativos() -> list[dict[str, Any]]:
    return cadastros_service.listar_insumos(apenas_ativos=True)


@st.cache_data(ttl=30)
def _carregar_compras(status: str | None, compra_avulsa: bool | None) -> list[dict[str, Any]]:
    return compras_service.listar_compras(status=status, compra_avulsa=compra_avulsa)


@st.cache_data(ttl=30)
def _carregar_compra_detalhe(compra_id: str) -> dict[str, Any]:
    return compras_service.obter_compra(compra_id)


def _obter_rascunho_itens() -> list[dict[str, Any]]:
    itens = st.session_state.get(_CHAVE_ITENS)
    if not isinstance(itens, list):
        itens = []
        st.session_state[_CHAVE_ITENS] = itens
    return itens


def _limpar_rascunho_itens() -> None:
    st.session_state[_CHAVE_ITENS] = []


def _formatar_origem_compra(compra: dict[str, Any]) -> str:
    if compra["compra_avulsa"]:
        return f"Avulsa: {compra['local_compra_avulsa']}"
    return compra.get("fornecedor_nome") or "Fornecedor cadastrado"


def _formatar_condicao_compra(compra: dict[str, Any]) -> str:
    if not compra["pago_a_vista"]:
        return "A prazo"
    forma = compra["forma_pagamento"]
    rotulo_forma = _ROTULOS_FORMA_PAGAMENTO.get(forma, forma)
    return f"À vista ({rotulo_forma})"


def _render_aba_nova_compra(usuario: dict[str, Any]) -> None:
    exibir_flash_sucesso("compras_nova")

    fornecedores = _carregar_fornecedores_ativos()
    insumos = _carregar_insumos_ativos()
    hoje_recife = agora().date()

    with st.container(border=True):
        render_cabecalho_secao(
            "1. Origem Fiscal e Condição Financeira",
            "Defina o fornecedor ou comércio local e o regime de liquidação da despesa.",
        )
        modo_origem = st.radio(
            "Origem da compra",
            options=["Fornecedor Cadastrado", "Compra Avulsa (Comércio Local)"],
            horizontal=True,
            key="compra_modo_origem",
        )
        compra_avulsa = modo_origem == "Compra Avulsa (Comércio Local)"

        fornecedor_id: Any = None
        local_compra_avulsa: str | None = None

        c_origem, c_doc = st.columns([2, 1])
        if compra_avulsa:
            local_compra_avulsa = c_origem.text_input(
                "Local da compra avulsa *",
                placeholder="Ex.: Kalunga Recife / Papelaria do Centro",
                key="compra_local_avulsa",
            )
        else:
            if fornecedores:
                forn_map = {str(f["id"]): f for f in fornecedores}
                fornecedor_id = c_origem.selectbox(
                    "Fornecedor cadastrado *",
                    options=list(forn_map.keys()),
                    format_func=lambda fid: forn_map[fid]["nome_fantasia"],
                    key="compra_fornecedor_id",
                )
            else:
                c_origem.warning(
                    "Nenhum fornecedor ativo cadastrado. "
                    "Cadastre em Cadastros ou use Compra Avulsa.",
                    icon=":material/warning:",
                )

        numero_documento = c_doc.text_input(
            "Nº Documento / Nota",
            placeholder="Ex.: NF-1234",
            key="compra_numero_documento",
        )

        c_data, c_venc, c_cond, c_forma = st.columns(4)
        data_compra = c_data.date_input("Data da compra", value=hoje_recife, key="compra_data")
        data_vencimento = c_venc.date_input(
            "Data de vencimento", value=hoje_recife, key="compra_vencimento"
        )
        condicao = c_cond.radio(
            "Condição de pagamento",
            options=["A prazo (Conta a Pagar)", "À vista (Baixa imediata)"],
            key="compra_condicao_pagamento",
        )
        pago_a_vista = condicao == "À vista (Baixa imediata)"

        forma_pagamento: str | None = None
        if pago_a_vista:
            forma_pagamento = c_forma.selectbox(
                "Forma de pagamento *",
                options=[f.value for f in FormaPagamento],
                format_func=lambda f: _ROTULOS_FORMA_PAGAMENTO.get(f, f),
                key="compra_forma_pagamento",
            )
        else:
            c_forma.caption("Pagamento será baixado posteriormente no módulo Financeiro.")

        observacao = st.text_input(
            "Observação",
            placeholder="Detalhes opcionais sobre a aquisição",
            key="compra_observacao",
        )

    with st.container(border=True):
        itens_rascunho = _obter_rascunho_itens()
        render_cabecalho_secao(
            "2. Composição de Itens da Compra",
            "Inclua os insumos adquiridos para cálculo automático do custo médio ponderado.",
            pill=(f"{len(itens_rascunho)} item(ns) no carrinho", "brand"),
        )

        if not insumos:
            st.warning(
                "Nenhum insumo ativo disponível para compra.",
                icon=":material/warning:",
            )
            return

        insumos_map = {str(i["id"]): i for i in insumos}
        with st.form("form_adicionar_item_compra", clear_on_submit=True):
            ci_ins, ci_qtd, ci_custo = st.columns([2.2, 1, 1])
            sel_insumo_id = ci_ins.selectbox(
                "Insumo *",
                options=list(insumos_map.keys()),
                format_func=lambda iid: (
                    f"{insumos_map[iid]['nome']} ({insumos_map[iid]['unidade_medida']}) "
                    f"— Saldo: {insumos_map[iid]['saldo_atual']}"
                ),
            )
            qtd_item = ci_qtd.number_input("Quantidade *", min_value=0.01, value=1.00, step=1.00)
            custo_item = ci_custo.number_input(
                "Custo unitário (R$) *",
                min_value=0.0000,
                value=1.0000,
                step=0.1000,
                format="%.4f",
            )

            if st.form_submit_button("Adicionar Item", icon=":material/add_shopping_cart:"):
                itens_atuais = _obter_rascunho_itens()
                insumo_sel = insumos_map[sel_insumo_id]
                qtd_dec = Decimal(str(qtd_item)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                custo_dec = Decimal(str(custo_item)).quantize(
                    Decimal("0.0001"), rounding=ROUND_HALF_UP
                )
                existente = next(
                    (it for it in itens_atuais if it["insumo_id"] == sel_insumo_id), None
                )
                if existente is not None:
                    existente["quantidade"] = qtd_dec
                    existente["custo_unitario"] = custo_dec
                else:
                    itens_atuais.append(
                        {
                            "insumo_id": sel_insumo_id,
                            "insumo_nome": insumo_sel["nome"],
                            "unidade_medida": insumo_sel["unidade_medida"],
                            "quantidade": qtd_dec,
                            "custo_unitario": custo_dec,
                        }
                    )
                st.rerun()

        itens_rascunho = _obter_rascunho_itens()
        if itens_rascunho:
            linhas_itens = []
            total_compra = Decimal("0.00")
            for it in itens_rascunho:
                subtotal = (it["quantidade"] * it["custo_unitario"]).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                total_compra += subtotal
                linhas_itens.append(
                    {
                        "Insumo": it["insumo_nome"],
                        "Unidade": it["unidade_medida"],
                        "Quantidade": f"{it['quantidade']:.2f}",
                        "Custo Unitário": f"R$ {it['custo_unitario']:.4f}",
                        "Subtotal": formatar_brl(subtotal),
                    }
                )
            st.dataframe(linhas_itens, width="stretch", hide_index=True)

            c_total, c_rem, c_limpar = st.columns([1.6, 2, 1])
            c_total.metric("Total da Compra", formatar_brl(total_compra))
            rem_id = c_rem.selectbox(
                "Remover item",
                options=[it["insumo_id"] for it in itens_rascunho],
                format_func=lambda iid: next(
                    it["insumo_nome"] for it in itens_rascunho if it["insumo_id"] == iid
                ),
                label_visibility="collapsed",
            )
            if c_rem.button(
                "Remover Item Selecionado", icon=":material/delete:", width="stretch"
            ):
                st.session_state[_CHAVE_ITENS] = [
                    it for it in itens_rascunho if it["insumo_id"] != rem_id
                ]
                st.rerun()
            if c_limpar.button("Limpar Lista", icon=":material/clear_all:", width="stretch"):
                _limpar_rascunho_itens()
                st.rerun()
        else:
            st.info(
                "Adicione ao menos um insumo acima para compor a compra.",
                icon=":material/shopping_basket:",
            )

    itens_payload = [
        {
            "insumo_id": it["insumo_id"],
            "quantidade": it["quantidade"],
            "custo_unitario": it["custo_unitario"],
        }
        for it in itens_rascunho
    ]
    ocorrido_em = combinar_data_ui(data_compra)

    with st.container(border=True):
        render_cabecalho_secao(
            "3. Efetivação da Compra",
            "Confirme imediatamente para dar entrada física e gerar título, ou salve em aberto.",
        )
        c_btn_confirm, c_btn_aberta = st.columns(2)
        if c_btn_confirm.button(
            "Registrar e Confirmar Compra",
            type="primary",
            icon=":material/check_circle:",
            width="stretch",
        ):
            executar_escrita_ui(
                "compras_nova",
                "Compra registrada e confirmada com entrada no estoque e conta a pagar gerada!",
                lambda: compras_service.registrar_e_confirmar_compra(
                    compra_avulsa=compra_avulsa,
                    fornecedor_id=fornecedor_id,
                    local_compra_avulsa=local_compra_avulsa,
                    numero_documento=numero_documento or None,
                    pago_a_vista=pago_a_vista,
                    forma_pagamento=forma_pagamento,
                    data_vencimento=data_vencimento,
                    itens=itens_payload,
                    usuario_id=usuario["id"],
                    ocorrido_em=ocorrido_em,
                    observacao=observacao or None,
                ),
                ao_sucesso=_limpar_rascunho_itens,
            )

        if c_btn_aberta.button(
            "Salvar como Compra Aberta",
            icon=":material/schedule:",
            width="stretch",
        ):
            executar_escrita_ui(
                "compras_nova",
                (
                    "Compra salva como ABERTA. Confirme-a na aba de Histórico "
                    "para dar entrada no estoque."
                ),
                lambda: compras_service.criar_compra_aberta(
                    compra_avulsa=compra_avulsa,
                    fornecedor_id=fornecedor_id,
                    local_compra_avulsa=local_compra_avulsa,
                    numero_documento=numero_documento or None,
                    pago_a_vista=pago_a_vista,
                    forma_pagamento=forma_pagamento,
                    data_vencimento=data_vencimento,
                    itens=itens_payload,
                    usuario_id=usuario["id"],
                    ocorrido_em=ocorrido_em,
                    observacao=observacao or None,
                ),
                ao_sucesso=_limpar_rascunho_itens,
            )


def _render_aba_historico(usuario: dict[str, Any]) -> None:
    exibir_flash_sucesso("compras_hist")

    cf1, cf2 = st.columns(2)
    filtro_status = cf1.selectbox(
        "Status da compra",
        options=[
            "Todos",
            StatusCompra.ABERTA.value,
            StatusCompra.CONFIRMADA.value,
            StatusCompra.CANCELADA.value,
        ],
        key="hist_filtro_status",
    )
    filtro_origem = cf2.selectbox(
        "Tipo de origem",
        options=["Todas", "Fornecedor Cadastrado", "Compra Avulsa"],
        key="hist_filtro_origem",
    )

    status_arg = None if filtro_status == "Todos" else filtro_status
    avulsa_arg = None if filtro_origem == "Todas" else (filtro_origem == "Compra Avulsa")

    compras = _carregar_compras(status_arg, avulsa_arg)
    if not compras:
        st.info(
            "Nenhuma compra encontrada para os filtros selecionados.",
            icon=":material/search_off:",
        )
        return

    soma_compras = sum((Decimal(str(c["valor_total"])) for c in compras), Decimal("0.00"))
    qtd_abertas = sum(1 for c in compras if c["status"] == StatusCompra.ABERTA)
    pills_hist = [
        render_pill_html(f"{len(compras)} compra(s)", "brand"),
        render_pill_html(f"Volume: {formatar_brl(soma_compras)}", "neutral"),
    ]
    if qtd_abertas:
        pills_hist.append(render_pill_html(f"{qtd_abertas} pendente(s) de confirmação", "warn"))
    st.markdown(
        f'<div class="erp-pills-inline" style="margin:0.15rem 0 0.6rem 0;">'
        f'{"".join(pills_hist)}</div>',
        unsafe_allow_html=True,
    )

    st.dataframe(
        estilizar_tabela_status(
            [
                {
                    "Ocorrido em": formatar_data_hora_recife(c["ocorrido_em"]),
                    "Origem": _formatar_origem_compra(c),
                    "Documento": c["numero_documento"] or "—",
                    "Condição": _formatar_condicao_compra(c),
                    "Valor Total": formatar_brl(c["valor_total"]),
                    "Status": c["status"],
                    "Financeiro": c.get("titulo_situacao") or "—",
                    "Registrado por": c["usuario_nome"],
                }
                for c in compras
            ],
            ("Status", "Financeiro"),
        ),
        width="stretch",
        hide_index=True,
    )

    compras_map = {str(c["id"]): c for c in compras}
    c_sel, c_selo = st.columns([4, 1.25])
    sel_compra_id = c_sel.selectbox(
        "Selecionar compra para detalhes e ações",
        options=list(compras_map.keys()),
        format_func=lambda cid: (
            f"{formatar_data_hora_recife(compras_map[cid]['ocorrido_em'])} — "
            f"{_formatar_origem_compra(compras_map[cid])} — "
            f"{formatar_brl(compras_map[cid]['valor_total'])} [{compras_map[cid]['status']}]"
        ),
        key="hist_compra_selecionada",
    )

    detalhe = _carregar_compra_detalhe(sel_compra_id)
    var_status = (
        "ok"
        if detalhe["status"] == StatusCompra.CONFIRMADA
        else ("warn" if detalhe["status"] == StatusCompra.ABERTA else "neutral")
    )
    with c_selo:
        render_selo_selecao(str(detalhe["status"]), var_status)
    with st.container(border=True):
        render_cabecalho_secao(
            f"Dossiê da Compra — {_formatar_origem_compra(detalhe)}",
            f"Registrada em {formatar_data_hora_recife(detalhe['ocorrido_em'])} "
            f"por {detalhe['usuario_nome']}",
            pill=(str(detalhe["status"]), var_status),
        )
        k_orig, k_fin = st.columns(2)
        with k_orig:
            render_kv_card(
                "Identificação Fiscal",
                [
                    ("Origem", _formatar_origem_compra(detalhe), False),
                    ("Documento / NF", detalhe["numero_documento"] or "—", True),
                    ("Vencimento", formatar_data_br(detalhe.get("data_vencimento")), False),
                ],
            )
        with k_fin:
            cond_txt = (
                f"À vista ({_ROTULOS_FORMA_PAGAMENTO.get(detalhe['forma_pagamento'], '')})"
                if detalhe["pago_a_vista"]
                else "A prazo"
            )
            render_kv_card(
                "Posição Financeira",
                [
                    ("Condição", cond_txt, False),
                    ("Valor Total", formatar_brl(detalhe["valor_total"]), False),
                    ("Título Vinculado", detalhe.get("titulo_situacao") or "—", False),
                ],
            )

        st.markdown("##### Itens da Compra")
        st.dataframe(
            [
                {
                    "Insumo": it["insumo_nome"],
                    "Localização": it["localizacao"],
                    "Unidade": it["unidade_medida"],
                    "Quantidade": f"{it['quantidade']:.2f}",
                    "Custo Unitário": f"R$ {it['custo_unitario']:.4f}",
                    "Subtotal": formatar_brl(it["subtotal"]),
                }
                for it in detalhe["itens"]
            ],
            width="stretch",
            hide_index=True,
        )

        if detalhe["observacao"]:
            st.caption(f"Observação: {detalhe['observacao']}")

        eh_admin = usuario["perfil"] == PerfilUsuario.ADMIN
        hoje_recife = agora().date()

        if detalhe["status"] == StatusCompra.ABERTA:
            c_conf, c_canc = st.columns(2)
            with c_conf:
                data_conf = st.date_input(
                    "Data da confirmação",
                    value=hoje_recife,
                    key=f"data_conf_{sel_compra_id}",
                )
                if st.button(
                    "Confirmar Compra Aberta",
                    type="primary",
                    icon=":material/check_circle:",
                    width="stretch",
                    key=f"btn_conf_{sel_compra_id}",
                ):
                    executar_escrita_ui(
                        "compras_hist",
                        "Compra confirmada com entrada no estoque e título financeiro gerado.",
                        lambda: compras_service.confirmar_compra(
                            compra_id=sel_compra_id,
                            usuario_id=usuario["id"],
                            ocorrido_em=combinar_data_ui(data_conf, minimo=detalhe["ocorrido_em"]),
                        ),
                    )
            with c_canc:
                with st.form(f"form_canc_aberta_{sel_compra_id}"):
                    motivo_aberta = st.text_input("Motivo do cancelamento *")
                    if st.form_submit_button("Cancelar Compra Aberta", icon=":material/cancel:"):
                        executar_escrita_ui(
                            "compras_hist",
                            "Compra aberta cancelada.",
                            lambda: compras_service.cancelar_compra(
                                compra_id=sel_compra_id,
                                usuario_id=usuario["id"],
                                ocorrido_em=agora(),
                                motivo=motivo_aberta,
                            ),
                        )
        elif detalhe["status"] == StatusCompra.CONFIRMADA:
            if not eh_admin:
                st.info(
                    "O cancelamento de compras confirmadas é restrito ao perfil ADMIN.",
                    icon=":material/lock:",
                )
            elif detalhe["pago_a_vista"] or (
                detalhe.get("total_pago") or Decimal("0.00")
            ) > Decimal("0.00"):
                st.warning(
                    "Esta compra já possui pagamento registrado (à vista ou baixa financeira) "
                    "e não pode ser cancelada.",
                    icon=":material/warning:",
                )
            else:
                with st.form(f"form_canc_confirmada_{sel_compra_id}"):
                    st.markdown("##### Cancelar Compra Confirmada (ADMIN)")
                    c_m, c_d = st.columns([2, 1])
                    motivo_conf = c_m.text_input("Motivo do estorno/cancelamento *")
                    data_canc = c_d.date_input("Data do cancelamento", value=hoje_recife)
                    if st.form_submit_button(
                        "Cancelar Compra Confirmada", icon=":material/cancel:"
                    ):
                        executar_escrita_ui(
                            "compras_hist",
                            "Compra cancelada com estorno no estoque e cancelamento do título.",
                            lambda: compras_service.cancelar_compra(
                                compra_id=sel_compra_id,
                                usuario_id=usuario["id"],
                                ocorrido_em=combinar_data_ui(
                                    data_canc, minimo=detalhe["confirmado_em"]
                                ),
                                motivo=motivo_conf,
                            ),
                        )


def main() -> None:
    usuario = obter_usuario_sessao()
    render_cabecalho_pagina(
        "Compras de Insumos",
        "Aquisições com fornecedor cadastrado ou compra avulsa no comércio local, "
        "com entrada automática no estoque e geração de conta a pagar.",
        modulo="SUPRIMENTOS · ORIGEM DE CONTAS A PAGAR",
        usuario=usuario,
    )

    aba_nova, aba_hist = st.tabs(["Nova Compra", "Histórico e Cancelamento"])
    with aba_nova:
        _render_aba_nova_compra(usuario)
    with aba_hist:
        _render_aba_historico(usuario)


main()
