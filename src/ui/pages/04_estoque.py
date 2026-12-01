from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import streamlit as st

from src.core.clock import agora, combinar_data_ui
from src.domain.enums import PerfilUsuario, TipoMovimentacaoEstoque
from src.services import estoque_service
from src.ui.components import (
    estilizar_tabela_status,
    executar_escrita_ui,
    exibir_flash_sucesso,
    formatar_brl,
    formatar_data_hora_recife,
    obter_usuario_sessao,
    render_cabecalho_pagina,
    render_cabecalho_secao,
)

_ROTULOS_TIPO_MOV: dict[str, str] = {
    TipoMovimentacaoEstoque.ENTRADA_COMPRA: "Entrada por Compra",
    TipoMovimentacaoEstoque.ESTORNO_COMPRA: "Estorno de Compra",
    TipoMovimentacaoEstoque.SAIDA_OPERACIONAL: "Saída Operacional (OS)",
    TipoMovimentacaoEstoque.SAIDA_CONSUMO_INTERNO: "Consumo Interno",
    TipoMovimentacaoEstoque.AJUSTE_ENTRADA: "Ajuste (Entrada)",
    TipoMovimentacaoEstoque.AJUSTE_SAIDA: "Ajuste (Saída)",
}


@st.cache_data(ttl=30)
def _carregar_posicao_estoque(
    apenas_criticos: bool,
    apenas_ativos: bool = True,
) -> list[dict[str, Any]]:
    return estoque_service.listar_posicao_estoque(
        apenas_criticos=apenas_criticos,
        apenas_ativos=apenas_ativos,
    )


@st.cache_data(ttl=30)
def _carregar_extrato_estoque(insumo_id: str | None) -> list[dict[str, Any]]:
    return estoque_service.listar_extrato_estoque(insumo_id=insumo_id)


def _render_alerta_e_posicao() -> list[dict[str, Any]]:
    todos_ativos = _carregar_posicao_estoque(apenas_criticos=False)
    criticos = [item for item in todos_ativos if item["estoque_critico"]]
    valor_total_estoque = sum(
        (Decimal(str(item["valor_estoque"])) for item in todos_ativos),
        Decimal("0.00"),
    )

    m1, m2, m3 = st.columns(3)
    m1.metric("Insumos Ativos", len(todos_ativos))
    m2.metric(
        "Itens em Estoque Crítico",
        len(criticos),
        delta="Reposição necessária" if criticos else "Abastecido",
        delta_color="inverse" if criticos else "off",
        delta_arrow="off",
    )
    m3.metric("Valor Total em Estoque", formatar_brl(valor_total_estoque))

    if criticos:
        nomes_criticos = ", ".join(
            f"{c['nome']} ({c['saldo_atual']} {c['unidade_medida']} / mín. {c['estoque_minimo']})"
            for c in criticos
        )
        st.warning(
            f"Alerta de Estoque Crítico ({len(criticos)} item(ns)): {nomes_criticos}",
            icon=":material/warning:",
        )

    with st.container(border=True):
        render_cabecalho_secao(
            "Posição Física e Custo Médio Ponderado",
            "Saldos em tempo real por endereço físico no escritório.",
            pill=(f"{len(todos_ativos)} ativo(s)", "brand"),
        )
        apenas_criticos = st.checkbox(
            "Exibir apenas itens em estoque crítico (saldo <= mínimo)",
            value=False,
            key="estoque_apenas_criticos",
        )
        exibidos = criticos if apenas_criticos else todos_ativos

        if exibidos:
            st.dataframe(
                estilizar_tabela_status(
                    [
                        {
                            "Situação": "CRÍTICO" if item["estoque_critico"] else "Normal",
                            "Insumo": item["nome"],
                            "Categoria": item["categoria"],
                            "Localização": item["localizacao"],
                            "Unidade": item["unidade_medida"],
                            "Saldo Atual": f"{item['saldo_atual']:.2f}",
                            "Estoque Mínimo": f"{item['estoque_minimo']:.2f}",
                            "Custo Médio": f"R$ {item['custo_medio_atual']:.4f}",
                            "Valor em Estoque": formatar_brl(item["valor_estoque"]),
                        }
                        for item in exibidos
                    ],
                    ("Situação",),
                ),
                width="stretch",
                hide_index=True,
            )
        else:
            st.info(
                "Nenhum insumo encontrado para o filtro selecionado.",
                icon=":material/search_off:",
            )

    return todos_ativos


def _render_movimentacoes_manuais(
    usuario: dict[str, Any],
    insumos: list[dict[str, Any]],
) -> None:
    exibir_flash_sucesso("estoque_mov")
    if not insumos:
        st.info("Nenhum insumo ativo cadastrado.")
        return

    insumos_map = {str(i["id"]): i for i in insumos}
    hoje_recife = agora().date()
    eh_admin = usuario["perfil"] == PerfilUsuario.ADMIN

    col_consumo, col_ajuste = st.columns(2)

    with col_consumo:
        with st.container(border=True):
            render_cabecalho_secao(
                "Saída por Consumo Interno",
                "Baixa rápida para materiais administrativos e uso interno da equipe.",
                pill=("Operador / Admin", "neutral"),
            )
            with st.form("form_consumo_interno"):
                sel_insumo = st.selectbox(
                    "Insumo *",
                    options=list(insumos_map.keys()),
                    format_func=lambda iid: (
                        f"{insumos_map[iid]['nome']} — Saldo: "
                        f"{insumos_map[iid]['saldo_atual']} {insumos_map[iid]['unidade_medida']}"
                    ),
                    key="consumo_insumo_id",
                )
                c1, c2 = st.columns(2)
                qtd_consumo = c1.number_input(
                    "Quantidade *", min_value=0.01, value=1.00, step=1.00
                )
                data_consumo = c2.date_input("Data da ocorrência", value=hoje_recife)
                motivo_consumo = st.text_input(
                    "Motivo (opcional)",
                    placeholder="Ex.: Troca de toner impressora / uso interno",
                )

                if st.form_submit_button(
                    "Registrar Consumo Interno",
                    type="primary",
                    icon=":material/outbox:",
                ):
                    qtd_dec = Decimal(str(qtd_consumo)).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
                    executar_escrita_ui(
                        "estoque_mov",
                        "Consumo interno registrado no ledger de estoque.",
                        lambda: estoque_service.registrar_consumo_interno(
                            insumo_id=sel_insumo,
                            quantidade=qtd_dec,
                            usuario_id=usuario["id"],
                            ocorrido_em=combinar_data_ui(data_consumo),
                            motivo=motivo_consumo or None,
                        ),
                    )

    with col_ajuste:
        with st.container(border=True):
            render_cabecalho_secao(
                "Ajuste Manual de Inventário",
                "Reconciliação de contagem física com trilha de auditoria obrigatória.",
                pill=("Exclusivo ADMIN", "brand"),
            )
            if not eh_admin:
                st.info(
                    "Ajustes manuais de inventário exigem perfil ADMIN. "
                    "Solicite ao administrador caso haja divergência de contagem.",
                    icon=":material/lock:",
                )
                return

            with st.form("form_ajuste_inventario"):
                sel_insumo_aj = st.selectbox(
                    "Insumo *",
                    options=list(insumos_map.keys()),
                    format_func=lambda iid: (
                        f"{insumos_map[iid]['nome']} — Saldo: "
                        f"{insumos_map[iid]['saldo_atual']} {insumos_map[iid]['unidade_medida']}"
                    ),
                    key="ajuste_insumo_id",
                )
                tipo_ajuste = st.selectbox(
                    "Tipo de ajuste *",
                    options=[
                        TipoMovimentacaoEstoque.AJUSTE_ENTRADA.value,
                        TipoMovimentacaoEstoque.AJUSTE_SAIDA.value,
                    ],
                    format_func=lambda t: _ROTULOS_TIPO_MOV.get(t, t),
                )
                c1, c2 = st.columns(2)
                qtd_ajuste = c1.number_input(
                    "Quantidade *", min_value=0.01, value=1.00, step=1.00
                )
                data_ajuste = c2.date_input("Data do ajuste", value=hoje_recife)
                motivo_ajuste = st.text_input(
                    "Motivo do ajuste *",
                    placeholder="Ex.: Inventário físico mensal / material danificado",
                )

                if st.form_submit_button(
                    "Registrar Ajuste de Inventário",
                    type="primary",
                    icon=":material/fact_check:",
                ):
                    qtd_aj_dec = Decimal(str(qtd_ajuste)).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
                    executar_escrita_ui(
                        "estoque_mov",
                        "Ajuste de inventário registrado com sucesso.",
                        lambda: estoque_service.registrar_ajuste_inventario(
                            insumo_id=sel_insumo_aj,
                            tipo_ajuste=tipo_ajuste,
                            quantidade=qtd_aj_dec,
                            motivo=motivo_ajuste,
                            usuario_id=usuario["id"],
                            ocorrido_em=combinar_data_ui(data_ajuste),
                        ),
                    )


def _render_extrato_ledger() -> None:
    with st.container(border=True):
        todos_insumos = _carregar_posicao_estoque(apenas_criticos=False, apenas_ativos=False)
        opcoes_filtro = ["Todos"] + [str(i["id"]) for i in todos_insumos]
        insumos_map = {
            str(i["id"]): (i["nome"] if i["ativo"] else f"{i['nome']} [Inativo]")
            for i in todos_insumos
        }

        sel_filtro = st.selectbox(
            "Filtrar extrato por insumo",
            options=opcoes_filtro,
            format_func=lambda val: (
                "Todos os insumos" if val == "Todos" else insumos_map.get(val, val)
            ),
            key="extrato_filtro_insumo",
        )
        insumo_arg = None if sel_filtro == "Todos" else sel_filtro
        movimentacoes = _carregar_extrato_estoque(insumo_arg)

        render_cabecalho_secao(
            "Livro Razão de Movimentações (Imutável)",
            "Histórico sequencial auditável de entradas, saídas operacionais e ajustes.",
            pill=(f"{len(movimentacoes)} lançamento(s)", "neutral"),
        )
        if not movimentacoes:
            st.info(
                "Nenhuma movimentação de estoque registrada para o filtro selecionado.",
                icon=":material/history:",
            )
            return

        st.dataframe(
            [
                {
                    "Ocorrido em": formatar_data_hora_recife(m["ocorrido_em"]),
                    "Seq": m["seq"],
                    "Insumo": m["insumo_nome"],
                    "Tipo": _ROTULOS_TIPO_MOV.get(m["tipo"], m["tipo"]),
                    "Quantidade": f"{m['quantidade']:.2f} {m['unidade_medida']}",
                    "Custo Momento": f"R$ {m['custo_unitario_momento']:.4f}",
                    "Saldo Anterior": f"{m['saldo_anterior']:.2f}",
                    "Saldo Posterior": f"{m['saldo_posterior']:.2f}",
                    "Origem": m["origem_tipo"],
                    "Motivo": m["motivo"] or "—",
                    "Responsável": m["usuario_nome"],
                }
                for m in movimentacoes
            ],
            width="stretch",
            hide_index=True,
        )


def main() -> None:
    usuario = obter_usuario_sessao()
    render_cabecalho_pagina(
        "Controle de Estoque",
        "Posição atual, localização física, alertas de estoque crítico, "
        "movimentações manuais e ledger histórico imutável.",
        modulo="ALMOXARIFADO · LEDGER DE INSUMOS",
        usuario=usuario,
    )

    insumos = _render_alerta_e_posicao()

    aba_mov, aba_extrato = st.tabs(["Consumo e Ajustes", "Extrato do Ledger"])
    with aba_mov:
        _render_movimentacoes_manuais(usuario, insumos)
    with aba_extrato:
        _render_extrato_ledger()


main()
