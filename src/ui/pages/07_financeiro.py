from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import streamlit as st

from src.core.clock import agora, combinar_data_ui
from src.core.exceptions import ErroDominio
from src.domain.enums import (
    FormaPagamento,
    NaturezaTitulo,
    OrigemTitulo,
    SituacaoTitulo,
    TipoTitulo,
)
from src.services import financeiro_service
from src.ui.components import (
    CONFIRMACAO_LANCAMENTO_IMUTAVEL,
    ROTULOS_FORMA_PAGAMENTO,
    ROTULOS_NATUREZA_TITULO,
    ROTULOS_ORIGEM_TITULO,
    ROTULOS_SITUACAO_TITULO,
    ROTULOS_TIPO_TITULO,
    estilizar_tabela_status,
    executar_escrita_ui,
    exibir_erro_dominio,
    exibir_flash_sucesso,
    formatar_badge_status_titulo,
    formatar_brl,
    formatar_data_br,
    formatar_data_hora_recife,
    obter_usuario_sessao,
    render_badge_status_titulo,
    render_barra_quitacao,
    render_cabecalho_pagina,
    render_cabecalho_secao,
    render_pill_html,
    render_selo_selecao,
    variante_status_titulo,
)

_NATUREZAS_RECEBER: tuple[NaturezaTitulo, ...] = (
    NaturezaTitulo.HONORARIO_SERVICO,
    NaturezaTitulo.REPASSE_DUA_ENTRADA,
)

_NATUREZAS_PAGAR: tuple[NaturezaTitulo, ...] = (
    NaturezaTitulo.COMPRA_INSUMO,
    NaturezaTitulo.REPASSE_DUA_SAIDA,
    NaturezaTitulo.DESPESA_FIXA_OPERACIONAL,
    NaturezaTitulo.ESTORNO_REEMBOLSO,
)


@st.cache_data(ttl=30)
def _carregar_titulos(
    tipo: str,
    situacao: str | None,
    apenas_atrasados: bool,
    natureza: str | None,
) -> list[dict[str, Any]]:
    return financeiro_service.listar_titulos(
        tipo=tipo,
        situacao=situacao,
        apenas_atrasados=apenas_atrasados,
        natureza=natureza,
    )


@st.cache_data(ttl=30)
def _carregar_titulo_detalhe(titulo_id: str) -> dict[str, Any]:
    return financeiro_service.obter_titulo(titulo_id)


@st.cache_data(ttl=30)
def _carregar_baixas_titulo(titulo_id: str) -> list[dict[str, Any]]:
    return financeiro_service.listar_baixas_titulo(titulo_id)


@st.cache_data(ttl=30)
def _carregar_resumo_fluxo_caixa(data_inicio: date, data_fim: date) -> dict[str, Any]:
    return financeiro_service.obter_resumo_fluxo_caixa(data_inicio, data_fim)


@st.cache_data(ttl=30)
def _carregar_extrato_baixas(
    data_inicio: date | None,
    data_fim: date | None,
    tipo: str | None,
) -> list[dict[str, Any]]:
    return financeiro_service.listar_extrato_baixas(
        data_inicio=data_inicio,
        data_fim=data_fim,
        tipo=tipo,
    )


def _quantizar_moeda(valor: Any) -> Decimal:
    return Decimal(str(valor)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _minimo_ocorrido_baixa(detalhe: dict[str, Any], baixas: list[dict[str, Any]]) -> datetime:
    """Maior instante entre o lançamento do título e a última baixa (monotonicidade RN-06)."""
    instantes = [detalhe["ocorrido_em"]]
    instantes.extend(b["ocorrido_em"] for b in baixas if b.get("ocorrido_em") is not None)
    return max(instantes)


def _sincronizar_selecao(chave: str, opcoes: list[str]) -> None:
    if opcoes and st.session_state.get(chave) not in opcoes:
        st.session_state[chave] = opcoes[0]


def _formatar_opcao_titulo(titulo: dict[str, Any]) -> str:
    badge = formatar_badge_status_titulo(
        titulo["situacao"],
        em_atraso=bool(titulo.get("em_atraso")),
        total_pago=titulo.get("total_pago"),
    )
    venc = formatar_data_br(titulo.get("data_vencimento"))
    saldo = formatar_brl(titulo.get("saldo_aberto"))
    return f"[{badge}] {titulo['descricao']} — Venc.: {venc} — Saldo: {saldo}"


def _render_detalhe_e_baixa_titulo(
    *,
    tab_key: str,
    flash_chave: str,
    rotulo_baixa: str,
    detalhe: dict[str, Any],
    baixas: list[dict[str, Any]],
    usuario: dict[str, Any],
    hoje_recife: date,
) -> None:
    sel_id = str(detalhe["id"])
    situacao = detalhe["situacao"]
    em_atraso = bool(detalhe.get("em_atraso"))
    valor_original = _quantizar_moeda(detalhe["valor_original"])
    total_pago = _quantizar_moeda(detalhe["total_pago"])
    saldo_aberto = _quantizar_moeda(detalhe["saldo_aberto"])
    origem_rot = ROTULOS_ORIGEM_TITULO.get(detalhe["origem_tipo"], detalhe["origem_tipo"])
    natureza_rot = ROTULOS_NATUREZA_TITULO.get(detalhe["natureza"], detalhe["natureza"])
    versao_baixa = len(baixas)

    with st.container(border=True):
        c_titulo, c_badge = st.columns([4, 1])
        c_titulo.markdown(f"#### {detalhe['descricao']}")
        with c_badge:
            render_badge_status_titulo(situacao, em_atraso=em_atraso, total_pago=total_pago)

        if em_atraso:
            if total_pago > Decimal("0.00"):
                st.warning(
                    f"Título em ATRASO (com pagamento parcial): já foram pagos "
                    f"{formatar_brl(total_pago)}, restando {formatar_brl(saldo_aberto)} "
                    f"vencidos em {formatar_data_br(detalhe['data_vencimento'])}.",
                    icon=":material/warning:",
                )
            else:
                venc_fmt = formatar_data_br(detalhe["data_vencimento"])
                st.warning(
                    f"Título em ATRASO: vencido em {venc_fmt} "
                    f"com saldo em aberto de {formatar_brl(saldo_aberto)}.",
                    icon=":material/warning:",
                )

        m1, m2, m3 = st.columns(3)
        m1.metric("Valor Original", formatar_brl(valor_original))
        m2.metric("Total Pago", formatar_brl(total_pago))
        m3.metric("Saldo em Aberto", formatar_brl(saldo_aberto))

        render_barra_quitacao(
            valor_original=valor_original,
            total_pago=total_pago,
            em_atraso=em_atraso,
            cancelado=(situacao == SituacaoTitulo.CANCELADO),
        )

        st.caption(
            f"Natureza: **{natureza_rot}** · Origem: **{origem_rot}** · "
            f"Vencimento: **{formatar_data_br(detalhe['data_vencimento'])}** · "
            f"Lançado em: **{formatar_data_hora_recife(detalhe['ocorrido_em'])}**"
        )
        if detalhe["origem_tipo"] != OrigemTitulo.MANUAL:
            st.caption(
                f"Conciliação íntegra: título gerado pela operação de origem ({origem_rot}). "
                "O valor original não é editável no Financeiro."
            )

        if situacao == SituacaoTitulo.CANCELADO:
            motivo = detalhe.get("motivo_cancelamento") or "—"
            cancelado_em = formatar_data_hora_recife(detalhe.get("cancelado_em"))
            st.info(
                f"Título cancelado em {cancelado_em}. Motivo: {motivo}",
                icon=":material/cancel:",
            )
        elif situacao == SituacaoTitulo.PAGO or saldo_aberto <= Decimal("0.00"):
            st.success(
                "Título totalmente quitado. Saldo em aberto: R$ 0,00.",
                icon=":material/check_circle:",
            )
        else:
            st.markdown(f"##### Registrar {rotulo_baixa} (Parcial ou Total)")
            st.caption(f"Saldo disponível para baixa: {formatar_brl(saldo_aberto)}")
            form_key = f"form_baixa_{tab_key}_{sel_id}_{versao_baixa}"
            with st.form(form_key):
                c_val, c_forma, c_data = st.columns([1.2, 1.4, 1.2])
                valor_input = c_val.number_input(
                    "Valor da baixa (R$) *",
                    min_value=0.01,
                    value=float(saldo_aberto),
                    step=10.00,
                    format="%.2f",
                    key=f"fin_{tab_key}_valor_{sel_id}_{versao_baixa}",
                )
                forma_pagamento = c_forma.selectbox(
                    "Forma de pagamento *",
                    options=[f.value for f in FormaPagamento],
                    format_func=lambda f: ROTULOS_FORMA_PAGAMENTO.get(f, f),
                    key=f"fin_{tab_key}_forma_{sel_id}_{versao_baixa}",
                )
                data_baixa = c_data.date_input(
                    "Data da baixa",
                    value=hoje_recife,
                    key=f"fin_{tab_key}_data_{sel_id}_{versao_baixa}",
                )
                observacao = st.text_input(
                    "Observação (opcional)",
                    placeholder="Ex.: Sinal inicial, parcela 1 ou quitação final",
                    key=f"fin_{tab_key}_obs_{sel_id}_{versao_baixa}",
                )
                confirmou = st.checkbox(
                    CONFIRMACAO_LANCAMENTO_IMUTAVEL,
                    key=f"fin_{tab_key}_confirma_{sel_id}_{versao_baixa}",
                )

                if st.form_submit_button(
                    "Registrar Baixa", type="primary", icon=":material/payments:"
                ):
                    if not confirmou:
                        st.warning(
                            "Marque a confirmação para registrar a baixa: o lançamento é "
                            "imutável e não pode ser estornado nesta etapa.",
                            icon=":material/warning:",
                        )
                    else:
                        valor_dec = _quantizar_moeda(valor_input)
                        minimo = _minimo_ocorrido_baixa(detalhe, baixas)
                        executar_escrita_ui(
                            flash_chave,
                            f"Baixa de {formatar_brl(valor_dec)} registrada com sucesso.",
                            lambda: financeiro_service.registrar_baixa(
                                titulo_id=sel_id,
                                valor_pago=valor_dec,
                                forma_pagamento=forma_pagamento,
                                usuario_id=usuario["id"],
                                ocorrido_em=combinar_data_ui(data_baixa, minimo=minimo),
                                observacao=observacao.strip() or None,
                            ),
                        )

        st.markdown("##### Extrato de Baixas do Título")
        if baixas:
            st.dataframe(
                [
                    {
                        "Seq": b["seq"],
                        "Data/Hora (Recife)": formatar_data_hora_recife(b["ocorrido_em"]),
                        "Valor Pago": formatar_brl(b["valor_pago"]),
                        "Forma de Pagamento": ROTULOS_FORMA_PAGAMENTO.get(
                            b["forma_pagamento"], b["forma_pagamento"]
                        ),
                        "Observação": b.get("observacao") or "—",
                        "Registrado por": b["usuario_nome"],
                    }
                    for b in baixas
                ],
                width="stretch",
                hide_index=True,
            )
        else:
            st.caption("Nenhuma baixa registrada para este título até o momento.")


def _render_aba_titulos(
    *,
    tab_key: str,
    tipo: TipoTitulo,
    naturezas: tuple[NaturezaTitulo, ...],
    rotulo_baixa: str,
    usuario: dict[str, Any],
) -> None:
    flash_chave = f"financeiro_{tab_key}"
    exibir_flash_sucesso(flash_chave)
    hoje_recife = agora().date()

    c_sit, c_nat, c_atr = st.columns([1.3, 1.8, 1.2])
    filtro_situacao = c_sit.selectbox(
        "Situação",
        options=[
            "Todas",
            SituacaoTitulo.ABERTO.value,
            SituacaoTitulo.PAGO.value,
            SituacaoTitulo.CANCELADO.value,
        ],
        format_func=lambda s: "Todas" if s == "Todas" else ROTULOS_SITUACAO_TITULO.get(s, s),
        key=f"fin_{tab_key}_filtro_situacao",
    )
    filtro_natureza = c_nat.selectbox(
        "Natureza",
        options=["Todas", *(n.value for n in naturezas)],
        format_func=lambda n: "Todas" if n == "Todas" else ROTULOS_NATUREZA_TITULO.get(n, n),
        key=f"fin_{tab_key}_filtro_natureza",
    )
    apenas_atrasados = c_atr.checkbox(
        "Somente em atraso",
        value=False,
        key=f"fin_{tab_key}_apenas_atrasados",
    )

    situacao_arg = None if filtro_situacao == "Todas" else filtro_situacao
    natureza_arg = None if filtro_natureza == "Todas" else filtro_natureza

    try:
        titulos = _carregar_titulos(
            tipo.value,
            situacao_arg,
            bool(apenas_atrasados),
            natureza_arg,
        )
    except ErroDominio as exc:
        exibir_erro_dominio(exc)
        return

    total_original = sum((_quantizar_moeda(t["valor_original"]) for t in titulos), Decimal("0.00"))
    total_pago = sum((_quantizar_moeda(t["total_pago"]) for t in titulos), Decimal("0.00"))
    saldo_aberto = sum((_quantizar_moeda(t["saldo_aberto"]) for t in titulos), Decimal("0.00"))
    qtd_atrasados = sum(1 for t in titulos if t.get("em_atraso"))

    m1, m2, m3, m4 = st.columns(4)
    m1.metric(
        "Títulos Exibidos",
        len(titulos),
        delta=f"{qtd_atrasados} em atraso" if qtd_atrasados else None,
        delta_color="inverse" if qtd_atrasados else "off",
        delta_arrow="off",
    )
    m2.metric("Valor Original", formatar_brl(total_original))
    m3.metric("Total Pago", formatar_brl(total_pago))
    m4.metric("Saldo em Aberto", formatar_brl(saldo_aberto))

    if qtd_atrasados > 0:
        st.warning(
            f"Atenção: {qtd_atrasados} título(s) em atraso nos resultados exibidos "
            "(títulos com pagamento parcial continuam destacados como ATRASADO até a quitação).",
            icon=":material/warning:",
        )

    if not titulos:
        st.info(
            "Nenhum título financeiro encontrado para os filtros selecionados.",
            icon=":material/search_off:",
        )
        return

    st.dataframe(
        estilizar_tabela_status(
            [
                {
                    "Situação": formatar_badge_status_titulo(
                        t["situacao"],
                        em_atraso=bool(t.get("em_atraso")),
                        total_pago=t.get("total_pago"),
                    ),
                    "Descrição": t["descricao"],
                    "Natureza": ROTULOS_NATUREZA_TITULO.get(t["natureza"], t["natureza"]),
                    "Origem": ROTULOS_ORIGEM_TITULO.get(t["origem_tipo"], t["origem_tipo"]),
                    "Vencimento": formatar_data_br(t["data_vencimento"]),
                    "Valor Original": formatar_brl(t["valor_original"]),
                    "Total Pago": formatar_brl(t["total_pago"]),
                    "Saldo Aberto": formatar_brl(t["saldo_aberto"]),
                    "Lançado em": formatar_data_hora_recife(t["ocorrido_em"]),
                }
                for t in titulos
            ],
            ("Situação",),
        ),
        width="stretch",
        hide_index=True,
    )

    titulos_map = {str(t["id"]): t for t in titulos}
    chave_sel = f"fin_{tab_key}_titulo_selecionado"
    _sincronizar_selecao(chave_sel, list(titulos_map.keys()))

    c_sel, c_selo = st.columns([4, 1.25])
    sel_id = c_sel.selectbox(
        "Selecionar título para detalhes e baixa",
        options=list(titulos_map.keys()),
        format_func=lambda tid: _formatar_opcao_titulo(titulos_map[tid]),
        key=chave_sel,
    )
    titulo_sel_row = titulos_map[sel_id]
    selo_txt = formatar_badge_status_titulo(
        titulo_sel_row["situacao"],
        em_atraso=bool(titulo_sel_row.get("em_atraso")),
        total_pago=titulo_sel_row.get("total_pago"),
    )
    selo_var = variante_status_titulo(
        titulo_sel_row["situacao"],
        em_atraso=bool(titulo_sel_row.get("em_atraso")),
    )
    with c_selo:
        render_selo_selecao(selo_txt, selo_var)

    try:
        detalhe = _carregar_titulo_detalhe(sel_id)
        baixas = _carregar_baixas_titulo(sel_id)
    except ErroDominio as exc:
        exibir_erro_dominio(exc)
        return

    _render_detalhe_e_baixa_titulo(
        tab_key=tab_key,
        flash_chave=flash_chave,
        rotulo_baixa=rotulo_baixa,
        detalhe=detalhe,
        baixas=baixas,
        usuario=usuario,
        hoje_recife=hoje_recife,
    )


def _render_aba_fluxo_caixa() -> None:
    hoje_recife = agora().date()
    inicio_padrao = hoje_recife - timedelta(days=30)

    c_ini, c_fim, c_tipo = st.columns([1.2, 1.2, 1.4])
    data_inicio = c_ini.date_input(
        "Data inicial",
        value=inicio_padrao,
        key="fin_fluxo_data_inicio",
    )
    data_fim = c_fim.date_input(
        "Data final",
        value=hoje_recife,
        key="fin_fluxo_data_fim",
    )
    filtro_tipo = c_tipo.selectbox(
        "Tipo no extrato",
        options=["Todos", TipoTitulo.RECEITA.value, TipoTitulo.DESPESA.value],
        format_func=lambda t: "Todos" if t == "Todos" else ROTULOS_TIPO_TITULO.get(t, t),
        key="fin_fluxo_filtro_tipo",
    )
    tipo_arg = None if filtro_tipo == "Todos" else filtro_tipo

    try:
        resumo = _carregar_resumo_fluxo_caixa(data_inicio, data_fim)
        extrato = _carregar_extrato_baixas(data_inicio, data_fim, tipo_arg)
    except ErroDominio as exc:
        exibir_erro_dominio(exc)
        return

    with st.container(border=True):
        render_cabecalho_secao(
            "Consolidação de Caixa (Realizado x Projetado)",
            "Posição líquida realizada no período versus projeção considerando carteira em aberto.",
            pill=(
                f"{formatar_data_br(data_inicio)} a {formatar_data_br(data_fim)}",
                "brand",
            ),
        )
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Saldo Realizado (Caixa)", formatar_brl(resumo["saldo_realizado"]))
        k2.metric(
            "Total a Receber (Aberto)",
            formatar_brl(resumo["total_a_receber"]),
            delta=f"{resumo['qtd_titulos_abertos_receber']} título(s)",
            delta_color="off",
            delta_arrow="off",
        )
        k3.metric(
            "Total a Pagar (Aberto)",
            formatar_brl(resumo["total_a_pagar"]),
            delta=f"{resumo['qtd_titulos_abertos_pagar']} título(s)",
            delta_color="off",
            delta_arrow="off",
        )
        k4.metric("Saldo Projetado", formatar_brl(resumo["saldo_projetado"]))

        rec_real_fmt = formatar_brl(resumo["total_receitas_realizadas"])
        desp_real_fmt = formatar_brl(resumo["total_despesas_realizadas"])
        st.caption(
            f"Receitas realizadas no período: **{rec_real_fmt}** · "
            f"Despesas realizadas no período: **{desp_real_fmt}** · "
            f"Em atraso (Receber / Pagar): **{formatar_brl(resumo['a_receber_em_atraso'])}** "
            f"({resumo['qtd_titulos_atrasados_receber']}) / "
            f"**{formatar_brl(resumo['a_pagar_em_atraso'])}** "
            f"({resumo['qtd_titulos_atrasados_pagar']}) · "
            f"Saldo projetado (vencimentos do período): "
            f"**{formatar_brl(resumo['saldo_projetado_periodo'])}**"
        )

    render_cabecalho_secao(
        "Separação Econômica por Natureza (Honorários x Repasses DUA x Despesas)",
        "Isolamento contábil entre receita própria do escritório e taxas repassadas ao Detran-PE.",
    )
    col_hon, col_dua, col_desp = st.columns(3)

    with col_hon:
        with st.container(border=True):
            st.markdown(
                f'<div class="erp-eyebrow-row">'
                f"<strong>Honorários (Receita Própria)</strong>"
                f'{render_pill_html("Margem Operacional", "ok")}'
                f"</div>",
                unsafe_allow_html=True,
            )
            st.metric("Honorários Recebidos", formatar_brl(resumo["honorarios_recebidos"]))
            st.metric("Honorários a Receber", formatar_brl(resumo["honorarios_a_receber"]))

    with col_dua:
        with st.container(border=True):
            st.markdown(
                f'<div class="erp-eyebrow-row">'
                f"<strong>Repasses DUA (Detran-PE)</strong>"
                f'{render_pill_html("Conta Transitória", "warn")}'
                f"</div>",
                unsafe_allow_html=True,
            )
            st.metric("DUA Entradas (Recebidas)", formatar_brl(resumo["repasse_dua_entradas"]))
            st.metric("DUA Saídas (Pagas)", formatar_brl(resumo["repasse_dua_saidas"]))
            st.metric("Variação DUA Realizada", formatar_brl(resumo["variacao_dua_realizada"]))
            st.caption(
                f"Em aberto — A receber: {formatar_brl(resumo['repasse_dua_a_receber'])} · "
                f"A pagar: {formatar_brl(resumo['repasse_dua_a_pagar'])}"
            )

    with col_desp:
        with st.container(border=True):
            st.markdown(
                f'<div class="erp-eyebrow-row">'
                f"<strong>Insumos e Custos Operacionais</strong>"
                f'{render_pill_html("Saídas Próprias", "neutral")}'
                f"</div>",
                unsafe_allow_html=True,
            )
            st.metric("Compras de Insumos Pagas", formatar_brl(resumo["compras_insumos_pagas"]))
            st.metric("Compras de Insumos a Pagar", formatar_brl(resumo["compras_insumos_a_pagar"]))
            st.caption(
                f"Despesas fixas (pagas / a pagar): "
                f"{formatar_brl(resumo['despesas_fixas_pagas'])} / "
                f"{formatar_brl(resumo['despesas_fixas_a_pagar'])} · "
                f"Estornos (pagos / a pagar): "
                f"{formatar_brl(resumo['estornos_reembolsos_pagos'])} / "
                f"{formatar_brl(resumo['estornos_reembolsos_a_pagar'])}"
            )

    with st.container(border=True):
        render_cabecalho_secao(
            "Extrato Cronológico de Baixas no Período",
            "Livro razão de recebimentos e pagamentos efetivamente liquidados.",
            pill=(f"{len(extrato)} baixa(s)", "neutral"),
        )
        if not extrato:
            st.info(
                "Nenhuma baixa financeira registrada no período selecionado.",
                icon=":material/history:",
            )
            return

        st.dataframe(
            estilizar_tabela_status(
                [
                    {
                        "Data/Hora (Recife)": formatar_data_hora_recife(b["ocorrido_em"]),
                        "Seq": b["seq"],
                        "Tipo": ROTULOS_TIPO_TITULO.get(b["tipo"], b["tipo"]),
                        "Natureza": ROTULOS_NATUREZA_TITULO.get(b["natureza"], b["natureza"]),
                        "Título": b["titulo_descricao"],
                        "Origem": ROTULOS_ORIGEM_TITULO.get(b["origem_tipo"], b["origem_tipo"]),
                        "Forma de Pagamento": ROTULOS_FORMA_PAGAMENTO.get(
                            b["forma_pagamento"], b["forma_pagamento"]
                        ),
                        "Valor": formatar_brl(b["valor_pago"]),
                        "Observação": b.get("observacao") or "—",
                        "Responsável": b["usuario_nome"],
                    }
                    for b in extrato
                ],
                ("Tipo",),
            ),
            width="stretch",
            hide_index=True,
        )


def main() -> None:
    usuario = obter_usuario_sessao()
    render_cabecalho_pagina(
        "Financeiro",
        "Gestão de Contas a Receber e a Pagar, registro de baixas parciais/totais "
        "e consolidação do Fluxo de Caixa (Honorários x Repasses Detran-PE x Insumos).",
        modulo="TESOURARIA & CONCILIAÇÃO · LEDGER FINANCEIRO",
        usuario=usuario,
    )

    aba_receber, aba_pagar, aba_fluxo = st.tabs(
        [
            "Contas a Receber",
            "Contas a Pagar",
            "Fluxo de Caixa (Realizado x Projetado)",
        ]
    )

    with aba_receber:
        _render_aba_titulos(
            tab_key="receber",
            tipo=TipoTitulo.RECEITA,
            naturezas=_NATUREZAS_RECEBER,
            rotulo_baixa="Recebimento",
            usuario=usuario,
        )

    with aba_pagar:
        _render_aba_titulos(
            tab_key="pagar",
            tipo=TipoTitulo.DESPESA,
            naturezas=_NATUREZAS_PAGAR,
            rotulo_baixa="Pagamento",
            usuario=usuario,
        )

    with aba_fluxo:
        _render_aba_fluxo_caixa()


main()
