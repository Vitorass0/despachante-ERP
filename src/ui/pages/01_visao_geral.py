from __future__ import annotations

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import streamlit as st

from src.core.clock import agora
from src.core.exceptions import ErroDominio
from src.domain.enums import SituacaoTitulo, StatusOrdemServico, TipoTitulo
from src.domain.state_machine import ESTADOS_TERMINAIS_OS
from src.services import estoque_service, financeiro_service, operacional_service
from src.ui.components import (
    ROTULOS_NATUREZA_TITULO,
    ROTULOS_STATUS_OS,
    estilizar_tabela_status,
    exibir_erro_dominio,
    formatar_badge_status_titulo,
    formatar_brl,
    formatar_data_br,
    formatar_placa,
    obter_usuario_sessao,
    render_banner_operacional,
    render_cabecalho_pagina,
    render_cabecalho_secao,
)

_ORDEM_STATUS_ATIVOS: tuple[StatusOrdemServico, ...] = (
    StatusOrdemServico.AGUARDANDO_DOCUMENTOS,
    StatusOrdemServico.AGUARDANDO_DUA,
    StatusOrdemServico.EM_VISTORIA,
    StatusOrdemServico.PROTOCOLADO_DETRAN,
    StatusOrdemServico.PENDENCIA_DETRAN,
)

_JANELA_SLA_VENCENDO_DIAS = 2


@st.cache_data(ttl=30)
def _carregar_ordens_servico() -> list[dict[str, Any]]:
    return operacional_service.listar_ordens_servico()


@st.cache_data(ttl=30)
def _carregar_estoque_ativo() -> list[dict[str, Any]]:
    return estoque_service.listar_posicao_estoque(apenas_criticos=False, apenas_ativos=True)


@st.cache_data(ttl=30)
def _carregar_titulos_abertos() -> list[dict[str, Any]]:
    return financeiro_service.listar_titulos(situacao=SituacaoTitulo.ABERTO.value)


def _quantizar_moeda(valor: Any) -> Decimal:
    return Decimal(str(valor)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _classificar_sla_os(os_row: dict[str, Any], hoje_recife: date) -> tuple[int, str] | None:
    prazo = os_row["data_prazo_sla"]
    if os_row.get("sla_atrasado") or prazo < hoje_recife:
        return (0, "ATRASADO")
    if prazo == hoje_recife:
        return (1, "VENCE HOJE")
    if prazo <= hoje_recife + timedelta(days=_JANELA_SLA_VENCENDO_DIAS):
        return (2, "VENCE EM BREVE")
    return None


def _formatar_alerta_conta(titulo: dict[str, Any]) -> str:
    if titulo.get("em_atraso"):
        return formatar_badge_status_titulo(
            titulo["situacao"],
            em_atraso=True,
            total_pago=titulo.get("total_pago"),
        )
    pago_dec = _quantizar_moeda(titulo.get("total_pago") or Decimal("0.00"))
    return "VENCE HOJE (Parcial)" if pago_dec > Decimal("0.00") else "VENCE HOJE"


def _render_os_por_status(os_ativas: list[dict[str, Any]], hoje_recife: date) -> None:
    with st.container(border=True):
        render_cabecalho_secao(
            "OS Ativas por Status",
            "Distribuição de carga na esteira Detran-PE e gargalos de SLA ou repasse DUA.",
            pill=(f"{len(os_ativas)} em andamento", "brand" if os_ativas else "neutral"),
        )
        if not os_ativas:
            st.info("Nenhuma Ordem de Serviço ativa no momento.", icon=":material/info:")
            return

        contagens = {status.value: 0 for status in _ORDEM_STATUS_ATIVOS}
        atrasadas_por_status = {status.value: 0 for status in _ORDEM_STATUS_ATIVOS}
        vencendo_hoje_por_status = {status.value: 0 for status in _ORDEM_STATUS_ATIVOS}
        aguardando_dua_por_status = {status.value: 0 for status in _ORDEM_STATUS_ATIVOS}

        for os_row in os_ativas:
            status = os_row["status_atual"]
            if status not in contagens:
                continue
            contagens[status] += 1
            if os_row.get("sla_atrasado") or os_row["data_prazo_sla"] < hoje_recife:
                atrasadas_por_status[status] += 1
            elif os_row["data_prazo_sla"] == hoje_recife:
                vencendo_hoje_por_status[status] += 1
            if (
                Decimal(str(os_row.get("valor_taxas_detran") or 0)) > Decimal("0.00")
                and not os_row.get("dua_repassada")
            ):
                aguardando_dua_por_status[status] += 1

        cols = st.columns(len(_ORDEM_STATUS_ATIVOS))
        for col, status in zip(cols, _ORDEM_STATUS_ATIVOS, strict=True):
            rotulo = ROTULOS_STATUS_OS.get(status.value, status.value)
            atraso_st = atrasadas_por_status[status.value]
            col.metric(
                rotulo,
                contagens[status.value],
                delta=f"{atraso_st} atrasada(s)" if atraso_st else "Em dia",
                delta_color="inverse" if atraso_st else "off",
                delta_arrow="off",
            )

        max_ativas = max(max(contagens.values(), default=1), 1)
        st.dataframe(
            [
                {
                    "Status": ROTULOS_STATUS_OS.get(status.value, status.value),
                    "OS Ativas": contagens[status.value],
                    "SLA Atrasado": atrasadas_por_status[status.value],
                    "SLA Vence Hoje": vencendo_hoje_por_status[status.value],
                    "Aguardando Repasse DUA": aguardando_dua_por_status[status.value],
                }
                for status in _ORDEM_STATUS_ATIVOS
            ],
            width="stretch",
            hide_index=True,
            column_config={
                "OS Ativas": st.column_config.ProgressColumn(
                    "OS Ativas",
                    min_value=0,
                    max_value=max_ativas,
                    format="%d",
                ),
            },
        )


def _render_sla_critico(
    os_sla_critico: list[tuple[int, str, dict[str, Any]]],
    qtd_atrasadas_ou_hoje: int,
) -> None:
    with st.container(border=True):
        var_pill = (
            "err" if qtd_atrasadas_ou_hoje > 0 else ("warn" if os_sla_critico else "ok")
        )
        render_cabecalho_secao(
            "Fila Prioritária de SLA (Vencendo ou Atrasado)",
            "Ordens de Serviço ordenadas por urgência de prazo contratual.",
            pill=(f"{len(os_sla_critico)} em monitoramento", var_pill),
        )
        if not os_sla_critico:
            st.success(
                "Nenhuma OS com SLA atrasado ou vencendo nos próximos dias.",
                icon=":material/check_circle:",
            )
            return

        if qtd_atrasadas_ou_hoje > 0:
            st.warning(
                f"Atenção: {qtd_atrasadas_ou_hoje} Ordem(ns) de Serviço com SLA atrasado ou "
                "vencendo hoje.",
                icon=":material/warning:",
            )

        st.dataframe(
            estilizar_tabela_status(
                [
                    {
                        "Situação SLA": selo_sla,
                        "Venda": f"#{os_row['codigo_venda']}",
                        "Cliente": os_row["cliente_nome"],
                        "Veículo / Placa": (
                            f"{os_row['veiculo_marca_modelo']} "
                            f"({formatar_placa(os_row.get('veiculo_placa'))})"
                        ),
                        "Serviço": os_row["servico_nome"],
                        "Status Atual": ROTULOS_STATUS_OS.get(
                            os_row["status_atual"], os_row["status_atual"]
                        ),
                        "Prazo SLA": formatar_data_br(os_row["data_prazo_sla"]),
                        "DUA Repassada": "Sim" if os_row.get("dua_repassada") else "Não",
                        "Responsável": os_row["responsavel_nome"],
                    }
                    for _, selo_sla, os_row in os_sla_critico
                ],
                ("Situação SLA", "Status Atual", "DUA Repassada"),
            ),
            width="stretch",
            hide_index=True,
        )


def _render_estoque_critico(insumos_criticos: list[dict[str, Any]]) -> None:
    with st.container(border=True):
        render_cabecalho_secao(
            "Itens em Estoque Crítico",
            "Insumos ativos com saldo físico igual ou inferior ao ponto de reposição.",
            pill=(
                f"{len(insumos_criticos)} crítico(s)" if insumos_criticos else "Estoque saudável",
                "err" if insumos_criticos else "ok",
            ),
        )
        if not insumos_criticos:
            st.success(
                "Todos os insumos ativos estão acima do estoque mínimo.",
                icon=":material/check_circle:",
            )
            return

        st.warning(
            f"Alerta de reposição: {len(insumos_criticos)} insumo(s) com saldo igual ou "
            "inferior ao estoque mínimo.",
            icon=":material/warning:",
        )
        st.dataframe(
            estilizar_tabela_status(
                [
                    {
                        "Situação": "CRÍTICO",
                        "Insumo": item["nome"],
                        "Categoria": item["categoria"],
                        "Localização": item["localizacao"],
                        "Saldo Atual": f"{item['saldo_atual']:.2f} {item['unidade_medida']}",
                        "Estoque Mínimo": f"{item['estoque_minimo']:.2f} {item['unidade_medida']}",
                        "Diferença": f"{(item['saldo_atual'] - item['estoque_minimo']):.2f}",
                        "Custo Médio": f"R$ {item['custo_medio_atual']:.4f}",
                    }
                    for item in insumos_criticos
                ],
                ("Situação",),
            ),
            width="stretch",
            hide_index=True,
        )


def _render_painel_contas_do_dia(
    titulo_painel: str,
    contas: list[dict[str, Any]],
    mensagem_vazio: str,
    soma_aberta: Decimal,
) -> None:
    with st.container(border=True):
        qtd_atrasadas = sum(1 for c in contas if c.get("em_atraso"))
        var_pill = "err" if qtd_atrasadas > 0 else ("warn" if contas else "ok")
        render_cabecalho_secao(
            titulo_painel,
            f"Volume pendente imediato: {formatar_brl(soma_aberta)}",
            pill=(f"{len(contas)} título(s)", var_pill),
        )
        if not contas:
            st.success(mensagem_vazio, icon=":material/check_circle:")
            return

        if qtd_atrasadas > 0:
            st.warning(
                f"{qtd_atrasadas} título(s) em atraso.",
                icon=":material/warning:",
            )

        ordenadas = sorted(
            contas,
            key=lambda c: (not bool(c.get("em_atraso")), c["data_vencimento"], c["descricao"]),
        )
        st.dataframe(
            estilizar_tabela_status(
                [
                    {
                        "Situação": _formatar_alerta_conta(c),
                        "Descrição": c["descricao"],
                        "Natureza": ROTULOS_NATUREZA_TITULO.get(c["natureza"], c["natureza"]),
                        "Vencimento": formatar_data_br(c["data_vencimento"]),
                        "Valor Original": formatar_brl(c["valor_original"]),
                        "Total Pago": formatar_brl(c["total_pago"]),
                        "Saldo Aberto": formatar_brl(c["saldo_aberto"]),
                    }
                    for c in ordenadas
                ],
                ("Situação",),
            ),
            width="stretch",
            hide_index=True,
        )


def main() -> None:
    usuario = obter_usuario_sessao()
    hoje_recife = agora().date()

    render_cabecalho_pagina(
        "Visão Geral",
        f"Torre de controle operacional e financeira do dia — {formatar_data_br(hoje_recife)}.",
        modulo="TORRE DE CONTROLE · OPERAÇÃO DIÁRIA",
        usuario=usuario,
        pills_extra=[(f"Hoje: {formatar_data_br(hoje_recife)}", "brand")],
    )

    try:
        ordens = _carregar_ordens_servico()
        estoque_ativo = _carregar_estoque_ativo()
        titulos_abertos = _carregar_titulos_abertos()
    except ErroDominio as exc:
        exibir_erro_dominio(exc)
        return

    os_ativas = [o for o in ordens if o["status_atual"] not in ESTADOS_TERMINAIS_OS]
    os_sla_critico: list[tuple[int, str, dict[str, Any]]] = []
    for os_row in os_ativas:
        classif = _classificar_sla_os(os_row, hoje_recife)
        if classif is not None:
            prioridade, selo = classif
            os_sla_critico.append((prioridade, selo, os_row))
    os_sla_critico.sort(key=lambda item: (item[0], item[2]["data_prazo_sla"]))
    qtd_sla_atrasadas_ou_hoje = sum(1 for prioridade, _, _ in os_sla_critico if prioridade <= 1)

    insumos_criticos = [i for i in estoque_ativo if i.get("estoque_critico")]

    contas_receber_alerta = [
        t
        for t in titulos_abertos
        if t["tipo"] == TipoTitulo.RECEITA
        and (t.get("em_atraso") or t["data_vencimento"] == hoje_recife)
    ]
    contas_pagar_alerta = [
        t
        for t in titulos_abertos
        if t["tipo"] == TipoTitulo.DESPESA
        and (t.get("em_atraso") or t["data_vencimento"] == hoje_recife)
    ]

    soma_receber_alerta = sum(
        (_quantizar_moeda(t["saldo_aberto"]) for t in contas_receber_alerta),
        Decimal("0.00"),
    )
    soma_pagar_alerta = sum(
        (_quantizar_moeda(t["saldo_aberto"]) for t in contas_pagar_alerta),
        Decimal("0.00"),
    )

    total_alertas = (
        qtd_sla_atrasadas_ou_hoje
        + len(insumos_criticos)
        + len(contas_receber_alerta)
        + len(contas_pagar_alerta)
    )
    tem_atraso_grave = (
        any(p == 0 for p, _, _ in os_sla_critico)
        or any(c.get("em_atraso") for c in contas_receber_alerta)
        or any(c.get("em_atraso") for c in contas_pagar_alerta)
    )
    if total_alertas == 0:
        render_banner_operacional(
            nivel="ok",
            titulo="Operação sob controle",
            descricao=(
                "Nenhum prazo crítico vencido, estoque abastecido e tesouraria do dia em dia."
            ),
            pills=[("0 alertas críticos", "ok")],
        )
    else:
        render_banner_operacional(
            nivel="err" if tem_atraso_grave else "warn",
            titulo=f"Triagem prioritária: {total_alertas} ponto(s) exigem atenção hoje",
            descricao=(
                "Priorize OS com SLA vencido/hoje, reposição de insumos críticos "
                "e liquidação dos títulos do dia."
            ),
            pills=[
                (f"SLA: {qtd_sla_atrasadas_ou_hoje}", "err" if qtd_sla_atrasadas_ou_hoje else "ok"),
                (f"Estoque: {len(insumos_criticos)}", "warn" if insumos_criticos else "ok"),
                (
                    f"Tesouraria: {len(contas_receber_alerta) + len(contas_pagar_alerta)}",
                    "warn" if (contas_receber_alerta or contas_pagar_alerta) else "ok",
                ),
            ],
        )

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric(
        "OS Ativas",
        len(os_ativas),
        delta="Esteira Detran-PE",
        delta_color="off",
        delta_arrow="off",
        help="Ordens de Serviço em andamento (exclui Concluídas e Canceladas).",
    )
    k2.metric(
        "SLA Crítico (Atrasado / Hoje)",
        qtd_sla_atrasadas_ou_hoje,
        delta="Ação imediata" if qtd_sla_atrasadas_ou_hoje else "Em dia",
        delta_color="inverse" if qtd_sla_atrasadas_ou_hoje else "off",
        delta_arrow="off",
        help="OS ativas cujo prazo SLA venceu ou vence na data de hoje.",
    )
    k3.metric(
        "Estoque Crítico",
        len(insumos_criticos),
        delta="Repor" if insumos_criticos else "Abastecido",
        delta_color="inverse" if insumos_criticos else "off",
        delta_arrow="off",
        help="Insumos ativos com saldo atual menor ou igual ao estoque mínimo.",
    )
    k4.metric(
        "A Receber (Hoje / Atraso)",
        formatar_brl(soma_receber_alerta),
        delta=f"{len(contas_receber_alerta)} título(s)",
        delta_color="off",
        delta_arrow="off",
        help="Soma do saldo em aberto de receitas vencidas ou vencendo hoje.",
    )
    k5.metric(
        "A Pagar (Hoje / Atraso)",
        formatar_brl(soma_pagar_alerta),
        delta=f"{len(contas_pagar_alerta)} título(s)",
        delta_color="off",
        delta_arrow="off",
        help="Soma do saldo em aberto de despesas vencidas ou vencendo hoje.",
    )

    _render_os_por_status(os_ativas, hoje_recife)
    _render_sla_critico(os_sla_critico, qtd_sla_atrasadas_ou_hoje)
    _render_estoque_critico(insumos_criticos)

    render_cabecalho_secao(
        "Tesouraria do Dia (Vencendo Hoje e em Atraso)",
        "Acompanhamento imediato de recebíveis de clientes e obrigações operacionais.",
    )
    col_rec, col_pag = st.columns(2)
    with col_rec:
        _render_painel_contas_do_dia(
            "Contas a Receber (Hoje / Atrasadas)",
            contas_receber_alerta,
            "Nenhuma conta a receber vencendo hoje ou em atraso.",
            soma_receber_alerta,
        )
    with col_pag:
        _render_painel_contas_do_dia(
            "Contas a Pagar (Hoje / Atrasadas)",
            contas_pagar_alerta,
            "Nenhuma conta a pagar vencendo hoje ou em atraso.",
            soma_pagar_alerta,
        )


main()
