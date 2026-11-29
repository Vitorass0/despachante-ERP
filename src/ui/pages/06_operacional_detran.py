from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import streamlit as st

from src.core.clock import agora, combinar_data_ui
from src.core.exceptions import ErroDominio
from src.domain.enums import FormaPagamento, MotivoPendenciaOS, StatusOrdemServico
from src.domain.state_machine import (
    ESTADOS_ATIVOS_BAIXA_INSUMOS,
    ESTADOS_TERMINAIS_OS,
    listar_proximas_etapas,
)
from src.services import operacional_service
from src.ui.components import (
    ROTULOS_FORMA_PAGAMENTO,
    ROTULOS_MOTIVO_PENDENCIA,
    ROTULOS_PAPEL_CLIENTE,
    ROTULOS_STATUS_OS,
    ROTULOS_TURNO,
    executar_escrita_ui,
    exibir_erro_dominio,
    exibir_flash_sucesso,
    formatar_brl,
    formatar_cpf_cnpj,
    formatar_data_br,
    formatar_data_hora_recife,
    formatar_placa,
    obter_usuario_sessao,
)

_FLASH_CHAVE = "operacional_os"


@st.cache_data(ttl=30)
def _carregar_ordens_servico(
    status_atual: str | None,
    placa_busca: str | None,
    cliente_busca: str | None,
    apenas_sla_atrasado: bool,
) -> list[dict[str, Any]]:
    return operacional_service.listar_ordens_servico(
        status_atual=status_atual,
        placa_busca=placa_busca,
        cliente_busca=cliente_busca,
        apenas_sla_atrasado=apenas_sla_atrasado,
    )


@st.cache_data(ttl=30)
def _carregar_detalhe_os(os_id: str) -> dict[str, Any]:
    return operacional_service.obter_ordem_servico(os_id)


def _rotulo_status(status: str) -> str:
    return ROTULOS_STATUS_OS.get(status, status)


def _formatar_prazo_sla(os_row: dict[str, Any]) -> str:
    data_str = formatar_data_br(os_row.get("data_prazo_sla"))
    if os_row.get("sla_atrasado"):
        return f"🔴 {data_str} (ATRASADO)"
    if os_row.get("status_atual") in ESTADOS_TERMINAIS_OS:
        return data_str
    return f"🟢 {data_str}"


def _render_metricas(ordens: list[dict[str, Any]]) -> None:
    total_exibido = len(ordens)
    total_ativas = sum(1 for o in ordens if o["status_atual"] not in ESTADOS_TERMINAIS_OS)
    total_sla_atrasado = sum(1 for o in ordens if o.get("sla_atrasado"))
    total_pendencia = sum(
        1 for o in ordens if o["status_atual"] == StatusOrdemServico.PENDENCIA_DETRAN
    )
    total_aguardando_dua = sum(
        1
        for o in ordens
        if not o["dua_repassada"] and o["status_atual"] not in ESTADOS_TERMINAIS_OS
    )

    m1, m2, m3, m4 = st.columns(4)
    m1.metric(
        "OS Exibidas",
        total_exibido,
        delta=f"{total_ativas} ativa(s)",
        delta_color="off",
    )
    m2.metric("SLA Atrasado", total_sla_atrasado)
    m3.metric("Em Pendência Detran", total_pendencia)
    m4.metric("Aguardando Repasse DUA", total_aguardando_dua)


def _render_filtros() -> tuple[str | None, str | None, str | None, bool]:
    col_status, col_placa, col_cliente, col_sla = st.columns([2, 2, 2, 1.5])
    filtro_status = col_status.selectbox(
        "Status da OS",
        options=["Todos", *(s.value for s in StatusOrdemServico)],
        format_func=lambda s: "Todos" if s == "Todos" else _rotulo_status(s),
        key="op_filtro_status",
    )
    filtro_placa = col_placa.text_input(
        "Placa / Chassi / Protocolo",
        placeholder="Ex.: PEQ1A23, chassi ou protocolo...",
        key="op_filtro_placa",
    )
    filtro_cliente = col_cliente.text_input(
        "Cliente",
        placeholder="Nome ou CPF/CNPJ...",
        key="op_filtro_cliente",
    )
    apenas_sla_atrasado = col_sla.checkbox(
        "Apenas com SLA atrasado",
        value=False,
        key="op_filtro_sla_atrasado",
    )

    status_arg = None if filtro_status == "Todos" else filtro_status
    placa_arg = filtro_placa.strip() or None
    cliente_arg = filtro_cliente.strip() or None
    return status_arg, placa_arg, cliente_arg, bool(apenas_sla_atrasado)


def _render_tabela_ordens(ordens: list[dict[str, Any]]) -> None:
    atrasadas = sum(1 for o in ordens if o.get("sla_atrasado"))
    if atrasadas > 0:
        st.warning(f"⚠️ Atenção: {atrasadas} Ordem(ns) de Serviço com prazo de SLA atrasado.")

    st.dataframe(
        [
            {
                "Venda": f"#{o['codigo_venda']}",
                "Cliente": o["cliente_nome"],
                "Veículo / Placa": (
                    f"{o['veiculo_marca_modelo']} ({formatar_placa(o.get('veiculo_placa'))})"
                ),
                "Serviço": o["servico_nome"],
                "Status Atual": _rotulo_status(o["status_atual"]),
                "Protocolo Detran": o.get("numero_protocolo_detran") or "—",
                "DUA Repassada": "Sim" if o["dua_repassada"] else "Não",
                "Insumos Baixados": "Sim" if o["insumos_baixados"] else "Não",
                "Prazo SLA": _formatar_prazo_sla(o),
                "Responsável": o["responsavel_nome"],
            }
            for o in ordens
        ],
        width="stretch",
        hide_index=True,
    )


def _render_resumo_os(detalhe: dict[str, Any]) -> None:
    status_atual = detalhe["status_atual"]
    with st.container(border=True):
        st.markdown(f"### Venda #{detalhe['codigo_venda']} — {detalhe['servico_nome']}")
        st.caption(
            f"Status atual: **{_rotulo_status(status_atual)}** · "
            f"Protocolo Detran-PE: **{detalhe.get('numero_protocolo_detran') or '—'}** · "
            f"Prazo SLA: **{_formatar_prazo_sla(detalhe)}**"
        )

        if detalhe.get("motivo_pendencia"):
            motivo_rot = ROTULOS_MOTIVO_PENDENCIA.get(
                detalhe["motivo_pendencia"], detalhe["motivo_pendencia"]
            )
            st.warning(f"Motivo da pendência atual: **{motivo_rot}**")

        c1, c2, c3 = st.columns(3)
        papel_rot = ROTULOS_PAPEL_CLIENTE.get(detalhe["papel_cliente"], detalhe["papel_cliente"])
        with c1:
            st.markdown(
                "  \n".join(
                    [
                        f"**Cliente:** {detalhe['cliente_nome']}",
                        f"**CPF/CNPJ:** {formatar_cpf_cnpj(detalhe.get('cliente_cpf_cnpj'))}",
                        f"**Papel:** {papel_rot}",
                        f"**Telefone:** {detalhe.get('cliente_telefone') or '—'}",
                    ]
                )
            )

        with c2:
            exige_vist_txt = "Sim" if detalhe["servico_exige_vistoria"] else "Não"
            passou_vist_txt = "Sim" if detalhe["ja_passou_por_vistoria"] else "Não"
            linhas_veic = [
                f"**Veículo:** {detalhe['veiculo_marca_modelo']}",
                f"**Placa:** {formatar_placa(detalhe.get('veiculo_placa'))}",
                f"**Chassi:** `{detalhe['veiculo_chassi']}`",
                f"**Serviço:** {detalhe['servico_nome']}",
                f"**Exige vistoria:** {exige_vist_txt}",
                f"**Já passou por vistoria:** {passou_vist_txt}",
            ]
            if detalhe.get("agenda_data"):
                turno_rot = ROTULOS_TURNO.get(
                    detalhe.get("agenda_turno") or "",
                    detalhe.get("agenda_turno") or "—",
                )
                linhas_veic.append(
                    f"**Agenda:** {formatar_data_br(detalhe['agenda_data'])} ({turno_rot})"
                )
            st.markdown("  \n".join(linhas_veic))

        with c3:
            valor_dua_real_txt = (
                formatar_brl(detalhe["valor_dua_real"])
                if detalhe["dua_repassada"]
                else "Não repassada"
            )
            insumos_txt = "Sim" if detalhe["insumos_baixados"] else "Não (baixa ao avançar)"
            linhas_op = [
                f"**Taxas Detran estimadas:** {formatar_brl(detalhe.get('valor_taxas_detran'))}",
                f"**DUA real paga:** {valor_dua_real_txt}",
                f"**Insumos baixados:** {insumos_txt}",
                f"**Responsável:** {detalhe['responsavel_nome']}",
                f"**Aberta em:** {formatar_data_hora_recife(detalhe.get('ocorrido_em'))}",
            ]
            if detalhe.get("data_conclusao"):
                linhas_op.append(
                    f"**Concluída em:** {formatar_data_hora_recife(detalhe['data_conclusao'])}"
                )
            st.markdown("  \n".join(linhas_op))

        if detalhe.get("observacoes"):
            st.caption(f"Observações da OS: {detalhe['observacoes']}")

        st.markdown("**Kit de Materiais do Serviço**")
        materiais_kit = detalhe.get("materiais_kit") or []
        if materiais_kit:
            st.dataframe(
                [
                    {
                        "Insumo": item["insumo_nome"],
                        "Quantidade": f"{item['quantidade_padrao']:.2f}",
                        "Unidade": item["unidade_medida"],
                        "Situação": "Ativo" if item.get("insumo_ativo", True) else "Inativo",
                    }
                    for item in materiais_kit
                ],
                width="stretch",
                hide_index=True,
            )
        else:
            st.caption("Este serviço não possui kit de materiais configurado.")


def _render_secao_repasse_dua(
    detalhe: dict[str, Any],
    usuario: dict[str, Any],
    sel_os_id: str,
) -> None:
    st.markdown("#### Repasse da Guia DUA")
    if detalhe["dua_repassada"]:
        valor_pago_fmt = formatar_brl(detalhe["valor_dua_real"])
        st.success(f"Guia DUA já repassada — Valor real pago: **{valor_pago_fmt}**")
        return

    if detalhe["status_atual"] in ESTADOS_TERMINAIS_OS:
        st.info(
            f"Ordem de Serviço em estado terminal ({_rotulo_status(detalhe['status_atual'])}). "
            "Repasse DUA indisponível."
        )
        return

    valor_taxas = Decimal(str(detalhe.get("valor_taxas_detran") or "0.00"))
    valor_inicial = max(float(valor_taxas), 0.01) if valor_taxas > Decimal("0.00") else 1.00
    hoje_recife = agora().date()

    with st.form(f"form_repasse_dua_{sel_os_id}"):
        valor_dua_input = st.number_input(
            "Valor real da guia DUA (R$) *",
            min_value=0.01,
            value=valor_inicial,
            step=10.00,
            format="%.2f",
            key=f"op_dua_valor_{sel_os_id}",
        )
        c_forma, c_data = st.columns(2)
        forma_pagamento = c_forma.selectbox(
            "Forma de pagamento *",
            options=[f.value for f in FormaPagamento],
            format_func=lambda f: ROTULOS_FORMA_PAGAMENTO.get(f, f),
            key=f"op_dua_forma_{sel_os_id}",
        )
        data_repasse = c_data.date_input(
            "Data do repasse",
            value=hoje_recife,
            key=f"op_dua_data_{sel_os_id}",
        )

        if st.form_submit_button("Registrar Repasse DUA", type="primary"):
            valor_dua_dec = Decimal(str(valor_dua_input)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            executar_escrita_ui(
                _FLASH_CHAVE,
                "Repasse da guia DUA registrado com sucesso.",
                lambda: operacional_service.registrar_repasse_dua(
                    os_id=sel_os_id,
                    valor_dua_real=valor_dua_dec,
                    forma_pagamento=forma_pagamento,
                    usuario_id=usuario["id"],
                    ocorrido_em=combinar_data_ui(data_repasse),
                ),
            )


def _render_secao_avancar_etapa(
    detalhe: dict[str, Any],
    usuario: dict[str, Any],
    sel_os_id: str,
) -> None:
    st.markdown("#### Avançar Etapa")
    status_atual = detalhe["status_atual"]
    proximas_etapas = listar_proximas_etapas(
        status_atual,
        bool(detalhe["servico_exige_vistoria"]),
        bool(detalhe["ja_passou_por_vistoria"]),
        incluir_cancelado=False,
    )

    if status_atual in ESTADOS_TERMINAIS_OS or not proximas_etapas:
        st.info(
            f"Ordem de Serviço encerrada em **{_rotulo_status(status_atual)}**. "
            "Não há próximas etapas disponíveis."
        )
        return

    opcoes_etapas = [etapa.value for etapa in proximas_etapas]
    chave_etapa = f"op_proxima_etapa_{sel_os_id}"
    if st.session_state.get(chave_etapa) not in opcoes_etapas:
        st.session_state[chave_etapa] = opcoes_etapas[0]

    proxima_etapa = st.selectbox(
        "Próxima etapa *",
        options=opcoes_etapas,
        format_func=_rotulo_status,
        key=chave_etapa,
    )

    if (
        status_atual == StatusOrdemServico.AGUARDANDO_DOCUMENTOS
        and not detalhe["insumos_baixados"]
        and proxima_etapa in ESTADOS_ATIVOS_BAIXA_INSUMOS
        and (detalhe.get("materiais_kit") or [])
    ):
        st.caption(
            "Ao sair de Aguardando Documentos, o kit de materiais do serviço "
            "será baixado do estoque."
        )

    hoje_recife = agora().date()
    sufixo_form = f"{sel_os_id}_{status_atual}"
    with st.form(f"form_avancar_etapa_{sufixo_form}"):
        numero_protocolo: str | None = None
        motivo_pendencia: str | None = None

        if proxima_etapa == StatusOrdemServico.PROTOCOLADO_DETRAN:
            numero_protocolo = st.text_input(
                "Número do protocolo Detran-PE *",
                value=detalhe.get("numero_protocolo_detran") or "",
                placeholder="Ex.: PE-2026-123456",
                key=f"op_protocolo_{sufixo_form}",
            )
        elif proxima_etapa == StatusOrdemServico.PENDENCIA_DETRAN:
            motivo_pendencia = st.selectbox(
                "Motivo da pendência *",
                options=[m.value for m in MotivoPendenciaOS],
                format_func=lambda m: ROTULOS_MOTIVO_PENDENCIA.get(m, m),
                key=f"op_motivo_pend_{sufixo_form}",
            )

        c_data, c_obs = st.columns([1, 2])
        data_transicao = c_data.date_input(
            "Data da transição",
            value=hoje_recife,
            key=f"op_data_transicao_{sufixo_form}",
        )
        observacao = c_obs.text_input(
            "Observação (opcional)",
            placeholder="Detalhes sobre a movimentação no Detran-PE...",
            key=f"op_obs_transicao_{sufixo_form}",
        )

        if st.form_submit_button("Avançar Etapa", type="primary"):
            executar_escrita_ui(
                _FLASH_CHAVE,
                "Etapa da Ordem de Serviço atualizada com sucesso.",
                lambda: operacional_service.avancar_status_os(
                    os_id=sel_os_id,
                    novo_status=proxima_etapa,
                    usuario_id=usuario["id"],
                    ocorrido_em=combinar_data_ui(data_transicao),
                    numero_protocolo_detran=numero_protocolo or None,
                    motivo_pendencia=motivo_pendencia,
                    observacao=observacao or None,
                ),
            )


def _render_linha_tempo(detalhe: dict[str, Any]) -> None:
    st.markdown("#### Linha do Tempo da Ordem de Serviço")
    historico = detalhe.get("historico") or []
    if not historico:
        st.info("Nenhum evento registrado na linha do tempo desta Ordem de Serviço.")
        return

    for ev in historico:
        data_str = formatar_data_hora_recife(ev["ocorrido_em"])
        novo_rotulo = _rotulo_status(ev["status_novo"])
        if ev.get("status_anterior"):
            ant_rotulo = _rotulo_status(ev["status_anterior"])
            etapa_texto = f"{ant_rotulo} -> {novo_rotulo}"
        else:
            etapa_texto = f"Abertura ({novo_rotulo})"

        linhas = [f"- **{data_str}** — **{etapa_texto}** · Responsável: {ev['usuario_nome']}"]
        if ev.get("motivo_pendencia"):
            motivo_rot = ROTULOS_MOTIVO_PENDENCIA.get(
                ev["motivo_pendencia"], ev["motivo_pendencia"]
            )
            linhas.append(f"  - Motivo da pendência: **{motivo_rot}**")
        if ev.get("observacao"):
            linhas.append(f"  - Observação: {ev['observacao']}")
        st.markdown("\n".join(linhas))


def main() -> None:
    usuario = obter_usuario_sessao()
    st.title("🏛️ Operacional Detran-PE")
    st.caption(
        "Esteira operacional de Ordens de Serviço no Detran-PE: monitoramento de SLA, "
        "repasse da guia DUA, transição de etapas com baixa automática de insumos e linha do tempo."
    )
    exibir_flash_sucesso(_FLASH_CHAVE)

    container_metricas = st.container()
    status_arg, placa_arg, cliente_arg, apenas_sla_atrasado = _render_filtros()
    ordens = _carregar_ordens_servico(
        status_arg,
        placa_arg,
        cliente_arg,
        apenas_sla_atrasado,
    )

    with container_metricas:
        _render_metricas(ordens)

    if not ordens:
        st.info("Nenhuma Ordem de Serviço encontrada para os filtros selecionados.")
        return

    _render_tabela_ordens(ordens)
    st.divider()

    ordens_map = {str(o["id"]): o for o in ordens}
    if st.session_state.get("op_os_selecionada") not in ordens_map:
        st.session_state["op_os_selecionada"] = next(iter(ordens_map))

    sel_os_id = st.selectbox(
        "Selecionar Ordem de Serviço para detalhes e ações",
        options=list(ordens_map.keys()),
        format_func=lambda oid: (
            f"Venda #{ordens_map[oid]['codigo_venda']} — "
            f"{ordens_map[oid]['cliente_nome']} — "
            f"{formatar_placa(ordens_map[oid].get('veiculo_placa'))} — "
            f"{ordens_map[oid]['servico_nome']} "
            f"[{_rotulo_status(ordens_map[oid]['status_atual'])}]"
        ),
        key="op_os_selecionada",
    )

    try:
        detalhe = _carregar_detalhe_os(sel_os_id)
    except ErroDominio as exc:
        exibir_erro_dominio(exc)
        return

    _render_resumo_os(detalhe)

    col_dua, col_etapa = st.columns(2)
    with col_dua:
        _render_secao_repasse_dua(detalhe, usuario, sel_os_id)
    with col_etapa:
        _render_secao_avancar_etapa(detalhe, usuario, sel_os_id)

    st.divider()
    _render_linha_tempo(detalhe)


main()
