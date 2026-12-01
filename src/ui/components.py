from __future__ import annotations

import html
import logging
from collections.abc import Callable, Mapping
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pandas as pd
import streamlit as st

from src.core.clock import garantir_aware_recife
from src.core.exceptions import ErroDominio
from src.domain.enums import (
    FormaPagamento,
    MotivoCancelamentoVenda,
    MotivoPendenciaOS,
    NaturezaTitulo,
    OrigemTitulo,
    PapelCliente,
    SituacaoTitulo,
    StatusOrdemServico,
    StatusVenda,
    TipoTitulo,
    TurnoAgenda,
)
from src.ui.styles import aplicar_tema_enterprise

_LOGGER = logging.getLogger(__name__)

ROTULOS_TURNO: dict[str, str] = {
    TurnoAgenda.MANHA: "Manhã",
    TurnoAgenda.TARDE: "Tarde",
}

ROTULOS_PAPEL_CLIENTE: dict[str, str] = {
    PapelCliente.PROPRIETARIO: "Proprietário",
    PapelCliente.COMPRADOR: "Comprador",
    PapelCliente.VENDEDOR: "Vendedor",
    PapelCliente.PROCURADOR: "Procurador",
}

ROTULOS_STATUS_VENDA: dict[str, str] = {
    StatusVenda.ORCAMENTO: "Orçamento",
    StatusVenda.CONTRATADO: "Contratado",
    StatusVenda.CANCELADO: "Cancelado",
}

ROTULOS_MOTIVO_CANCELAMENTO: dict[str, str] = {
    MotivoCancelamentoVenda.DESISTENCIA_CLIENTE: "Desistência do cliente",
    MotivoCancelamentoVenda.DOCUMENTACAO_IRREGULAR: "Documentação irregular",
    MotivoCancelamentoVenda.ERRO_LANCAMENTO: "Erro de lançamento",
    MotivoCancelamentoVenda.INADIMPLENCIA: "Inadimplência",
    MotivoCancelamentoVenda.OUTRO: "Outro",
}

ROTULOS_STATUS_OS: dict[str, str] = {
    StatusOrdemServico.AGUARDANDO_DOCUMENTOS: "Aguardando Documentos",
    StatusOrdemServico.AGUARDANDO_DUA: "Aguardando DUA",
    StatusOrdemServico.EM_VISTORIA: "Em Vistoria",
    StatusOrdemServico.PROTOCOLADO_DETRAN: "Protocolado no Detran-PE",
    StatusOrdemServico.PENDENCIA_DETRAN: "Pendência no Detran-PE",
    StatusOrdemServico.CONCLUIDO: "Concluído",
    StatusOrdemServico.CANCELADO: "Cancelado",
}

ROTULOS_MOTIVO_PENDENCIA: dict[str, str] = {
    MotivoPendenciaOS.FALTA_DOCUMENTO_CLIENTE: "Falta de documento do cliente",
    MotivoPendenciaOS.MULTA_OU_DEBITO_ABERTO: "Multa ou débito em aberto",
    MotivoPendenciaOS.REPROVACAO_VISTORIA: "Reprovação na vistoria",
    MotivoPendenciaOS.EXIGENCIA_DETRAN: "Exigência do Detran-PE",
    MotivoPendenciaOS.SISTEMA_DETRAN_INDISPONIVEL: "Sistema do Detran-PE indisponível",
}

ROTULOS_FORMA_PAGAMENTO: dict[str, str] = {
    FormaPagamento.PIX: "PIX",
    FormaPagamento.DINHEIRO: "Dinheiro",
    FormaPagamento.CARTAO_CREDITO: "Cartão de Crédito",
    FormaPagamento.CARTAO_DEBITO: "Cartão de Débito",
    FormaPagamento.BOLETO: "Boleto",
    FormaPagamento.TRANSFERENCIA: "Transferência",
}

ROTULOS_TIPO_TITULO: dict[str, str] = {
    TipoTitulo.RECEITA: "Receita",
    TipoTitulo.DESPESA: "Despesa",
}

ROTULOS_NATUREZA_TITULO: dict[str, str] = {
    NaturezaTitulo.HONORARIO_SERVICO: "Honorários de Serviço",
    NaturezaTitulo.REPASSE_DUA_ENTRADA: "Repasse DUA (Entrada)",
    NaturezaTitulo.REPASSE_DUA_SAIDA: "Repasse DUA (Saída)",
    NaturezaTitulo.COMPRA_INSUMO: "Compra de Insumos",
    NaturezaTitulo.DESPESA_FIXA_OPERACIONAL: "Despesa Fixa Operacional",
    NaturezaTitulo.ESTORNO_REEMBOLSO: "Estorno / Reembolso",
}

ROTULOS_ORIGEM_TITULO: dict[str, str] = {
    OrigemTitulo.VENDA: "Venda",
    OrigemTitulo.COMPRA: "Compra",
    OrigemTitulo.ORDEM_SERVICO: "Ordem de Serviço",
    OrigemTitulo.MANUAL: "Manual",
}

ROTULOS_SITUACAO_TITULO: dict[str, str] = {
    SituacaoTitulo.ABERTO: "Aberto",
    SituacaoTitulo.PAGO: "Pago",
    SituacaoTitulo.CANCELADO: "Cancelado",
}

_CORES_BADGE_TITULO: dict[str, str] = {
    SituacaoTitulo.ABERTO.value: "orange",
    SituacaoTitulo.PAGO.value: "green",
    SituacaoTitulo.CANCELADO.value: "gray",
    "ATRASADO": "red",
}

_CSS_CELULA_VERMELHO = "background-color: #FEE2E2; color: #991B1B; font-weight: 600;"
_CSS_CELULA_LARANJA = "background-color: #FFEDD5; color: #9A3412; font-weight: 600;"
_CSS_CELULA_AMARELO = "background-color: #FEF3C7; color: #92400E; font-weight: 600;"
_CSS_CELULA_VERDE = "background-color: #DCFCE7; color: #166534; font-weight: 600;"
_CSS_CELULA_AZUL = "background-color: #DBEAFE; color: #1E40AF; font-weight: 600;"
_CSS_CELULA_CINZA = "background-color: #F1F5F9; color: #475569; font-weight: 500;"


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


def obter_usuario_sessao() -> dict[str, Any]:
    """Obtém o usuário autenticado da sessão ou interrompe a página com aviso seguro."""
    usuario = st.session_state.get("usuario_autenticado")
    if not isinstance(usuario, Mapping) or not usuario.get("id"):
        st.warning("Sessão não autenticada. Retorne à tela inicial para fazer login.")
        st.stop()
    return dict(usuario)


def exibir_erro_dominio(exc: Exception) -> None:
    """Converte exceções de domínio em mensagens amigáveis e oculta detalhes internos."""
    if isinstance(exc, ErroDominio):
        st.error(str(exc))
        return
    _LOGGER.exception("Erro inesperado ao processar operação na interface.")
    st.error("Ocorreu um erro interno ao processar a solicitação. Tente novamente em instantes.")


def registrar_flash_sucesso(chave: str, mensagem: str) -> None:
    """Armazena mensagem de sucesso para exibição imediata após st.rerun()."""
    st.session_state[f"_flash_{chave}"] = mensagem


def exibir_flash_sucesso(chave: str) -> None:
    """Exibe e limpa eventual mensagem de sucesso pendente na sessão."""
    mensagem = st.session_state.pop(f"_flash_{chave}", None)
    if mensagem:
        st.success(mensagem)


def executar_escrita_ui(
    flash_chave: str,
    mensagem_sucesso: str,
    acao: Callable[[], Any],
    *,
    ao_sucesso: Callable[[], None] | None = None,
) -> None:
    """Executa escrita via service, trata erros de domínio, limpa cache e recarrega."""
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


def formatar_brl(valor: Decimal | int | float | None) -> str:
    """Formata valor numérico como moeda brasileira (R$ 1.234,56 ou -R$ 1.234,56)."""
    if valor is None:
        return "—"
    numero = Decimal(str(valor))
    if numero == 0:
        numero = Decimal("0.00")
    sinal = "-" if numero < 0 else ""
    abs_num = abs(numero)
    formatado = f"{abs_num:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{sinal}R$ {formatado}"


def resolver_status_visual_titulo(situacao: str, *, em_atraso: bool = False) -> str:
    """Resolve o status visual do título, destacando ATRASADO sempre que em_atraso=True."""
    if situacao == SituacaoTitulo.CANCELADO:
        return SituacaoTitulo.CANCELADO.value
    if situacao == SituacaoTitulo.PAGO:
        return SituacaoTitulo.PAGO.value
    if em_atraso or situacao == "ATRASADO":
        return "ATRASADO"
    return SituacaoTitulo.ABERTO.value


def formatar_badge_status_titulo(
    situacao: str,
    *,
    em_atraso: bool = False,
    total_pago: Decimal | int | float | None = None,
) -> str:
    """Retorna selo textual para situação do título (ABERTO, PAGO, CANCELADO, ATRASADO)."""
    status_visual = resolver_status_visual_titulo(situacao, em_atraso=em_atraso)
    pago_dec = Decimal(str(total_pago)) if total_pago is not None else Decimal("0.00")
    tem_parcial = pago_dec > Decimal("0.00") and status_visual in (
        SituacaoTitulo.ABERTO.value,
        "ATRASADO",
    )

    if status_visual == "ATRASADO":
        return "ATRASADO (Parcial)" if tem_parcial else "ATRASADO"
    if status_visual == SituacaoTitulo.PAGO:
        return "PAGO"
    if status_visual == SituacaoTitulo.CANCELADO:
        return "CANCELADO"
    return "ABERTO (Parcial)" if tem_parcial else "ABERTO"


def variante_status_titulo(situacao: str, *, em_atraso: bool = False) -> str:
    """Mapeia a situação do título para variante visual semântica (err, warn, ok, neutral)."""
    status_visual = resolver_status_visual_titulo(situacao, em_atraso=em_atraso)
    if status_visual == "ATRASADO":
        return "err"
    if status_visual == SituacaoTitulo.PAGO:
        return "ok"
    if status_visual == SituacaoTitulo.CANCELADO:
        return "neutral"
    return "warn"


def estilo_celula_status(valor: Any) -> str:
    """Retorna destaque CSS semântico de fundo e texto para células de status em tabelas."""
    texto = str(valor or "").strip()
    if not texto or texto == "—":
        return ""
    upper = texto.upper()

    if (
        "ATRASADO" in upper
        or "EM ATRASO" in upper
        or "CRÍTICO" in upper
        or "CRITICO" in upper
        or "PENDÊNCIA" in upper
        or "PENDENCIA" in upper
        or upper in {"ESGOTADA", "DESPESA"}
    ):
        return _CSS_CELULA_VERMELHO
    if "VENCE HOJE" in upper:
        return _CSS_CELULA_LARANJA
    if (
        "ABERTO" in upper
        or "ABERTA" in upper
        or "VENCE EM BREVE" in upper
        or "ORÇAMENTO" in upper
        or "ORCAMENTO" in upper
        or "AGUARDANDO" in upper
        or "EM VISTORIA" in upper
        or upper == "NÃO"
    ):
        return _CSS_CELULA_AMARELO
    if "PROTOCOLADO" in upper:
        return _CSS_CELULA_AZUL
    if "CANCELAD" in upper or "INATIVO" in upper:
        return _CSS_CELULA_CINZA
    if (
        upper
        in {
            "PAGO",
            "NORMAL",
            "CONCLUÍDO",
            "CONCLUIDO",
            "CONTRATADO",
            "CONFIRMADA",
            "ATIVO",
            "DISPONÍVEL",
            "DISPONIVEL",
            "RECEITA",
            "SIM",
        }
        or "NO PRAZO" in upper
    ):
        return _CSS_CELULA_VERDE
    return ""


def estilizar_tabela_status(
    linhas: list[dict[str, Any]],
    colunas_status: tuple[str, ...],
) -> Any:
    """Aplica destaque cromático semântico nas colunas de status de um conjunto de linhas."""
    df = pd.DataFrame(linhas)
    if df.empty:
        return df
    presentes = [col for col in colunas_status if col in df.columns]
    if not presentes:
        return df
    limite_atual = int(pd.options.styler.render.max_elements)
    if df.size > limite_atual:
        return df
    return df.style.map(estilo_celula_status, subset=presentes)


def render_selo_selecao(rotulo: str, variante: str = "neutral") -> None:
    """Renderiza destaque semântico alinhado ao lado de um seletor st.selectbox."""
    st.markdown(
        f'<div class="erp-sel-selo erp-sel-{esc(variante)}">{esc(rotulo)}</div>',
        unsafe_allow_html=True,
    )


def render_badge_status_titulo(
    situacao: str,
    *,
    em_atraso: bool = False,
    total_pago: Decimal | int | float | None = None,
) -> None:
    """Renderiza badge visual de situação do título no card de detalhes."""
    status_visual = resolver_status_visual_titulo(situacao, em_atraso=em_atraso)
    pago_dec = Decimal(str(total_pago)) if total_pago is not None else Decimal("0.00")
    tem_parcial = pago_dec > Decimal("0.00") and status_visual in (
        SituacaoTitulo.ABERTO.value,
        "ATRASADO",
    )
    rotulo = f"{status_visual} · PARCIAL" if tem_parcial else status_visual
    cor = _CORES_BADGE_TITULO.get(status_visual, "gray")

    if hasattr(st, "badge"):
        icones = {
            "ATRASADO": ":material/error:",
            SituacaoTitulo.ABERTO.value: ":material/schedule:",
            SituacaoTitulo.PAGO.value: ":material/check_circle:",
            SituacaoTitulo.CANCELADO.value: ":material/cancel:",
        }
        st.badge(rotulo, icon=icones.get(status_visual), color=cor)
        return

    st.markdown(
        f"**{formatar_badge_status_titulo(situacao, em_atraso=em_atraso, total_pago=total_pago)}**"
    )


def formatar_cpf_cnpj(valor: str | None) -> str:
    """Aplica máscara visual de CPF (11 dígitos) ou CNPJ (14 dígitos) para exibição."""
    if not valor:
        return "—"
    digitos = valor.strip()
    if len(digitos) == 11:
        return f"{digitos[:3]}.{digitos[3:6]}.{digitos[6:9]}-{digitos[9:]}"
    if len(digitos) == 14:
        return f"{digitos[:2]}.{digitos[2:5]}.{digitos[5:8]}/{digitos[8:12]}-{digitos[12:]}"
    return digitos


def formatar_placa(valor: str | None) -> str:
    """Formata placa ou destaca veículo 0 km sem placa cadastrada."""
    if not valor:
        return "0 km (sem placa)"
    return valor


def formatar_data_hora_recife(dt: datetime | None) -> str:
    """Formata timestamp no fuso único America/Recife."""
    if dt is None:
        return "—"
    return garantir_aware_recife(dt).strftime("%d/%m/%Y %H:%M")


def formatar_data_br(valor: date | None) -> str:
    """Formata uma data como DD/MM/AAAA."""
    if valor is None:
        return "—"
    if isinstance(valor, datetime):
        return garantir_aware_recife(valor).strftime("%d/%m/%Y")
    return valor.strftime("%d/%m/%Y")


def esc(valor: Any) -> str:
    """Escapa texto dinâmico para interpolação segura em fragmentos HTML."""
    if valor is None:
        return "—"
    return html.escape(str(valor), quote=True)


def render_pill_html(texto: str, variante: str = "neutral") -> str:
    """Gera HTML de pílula semântica (brand, ok, warn, err, neutral)."""
    classe = f"erp-pill erp-pill-{variante}"
    return f'<span class="{classe}">{esc(texto)}</span>'


def render_cabecalho_pagina(
    titulo: str,
    subtitulo: str,
    *,
    modulo: str,
    usuario: Mapping[str, Any] | None = None,
    pills_extra: list[tuple[str, str]] | None = None,
) -> None:
    """Aplica o Design System e renderiza cabeçalho padronizado de página."""
    aplicar_tema_enterprise()
    pills_html: list[str] = []
    if pills_extra:
        for txt, var in pills_extra:
            pills_html.append(render_pill_html(txt, var))
    if usuario and usuario.get("perfil"):
        perfil = str(usuario["perfil"])
        var_perfil = "brand" if perfil == "ADMIN" else "neutral"
        pills_html.append(render_pill_html(f"Perfil: {perfil}", var_perfil))
    pills_html.append(render_pill_html("America/Recife", "neutral"))

    bloco_pills = "".join(pills_html)
    st.markdown(
        f'<div class="erp-eyebrow-row">'
        f'<span class="erp-eyebrow">{esc(modulo)}</span>'
        f'<div class="erp-pills-inline">{bloco_pills}</div>'
        f"</div>",
        unsafe_allow_html=True,
    )
    st.title(titulo)
    st.caption(subtitulo)


def render_cabecalho_secao(
    titulo: str,
    subtitulo: str | None = None,
    *,
    pill: tuple[str, str] | None = None,
) -> None:
    """Renderiza divisor semântico de seção com título, subtítulo e pílula opcional."""
    pill_html = render_pill_html(pill[0], pill[1]) if pill else ""
    sub_html = f'<div class="erp-sec-sub">{esc(subtitulo)}</div>' if subtitulo else ""
    st.markdown(
        f'<div class="erp-sec-header">'
        f"<div>"
        f'<div class="erp-sec-title">{esc(titulo)}</div>'
        f"{sub_html}"
        f"</div>"
        f"{pill_html}"
        f"</div>",
        unsafe_allow_html=True,
    )


def render_banner_operacional(
    *,
    nivel: str,
    titulo: str,
    descricao: str,
    pills: list[tuple[str, str]] | None = None,
) -> None:
    """Renderiza faixa executiva de saúde operacional (ok, warn, err)."""
    bloco_pills = "".join(render_pill_html(t, v) for t, v in (pills or []))
    st.markdown(
        f'<div class="erp-banner erp-banner-{esc(nivel)}">'
        f"<div>"
        f'<div class="erp-banner-title">{esc(titulo)}</div>'
        f'<div class="erp-banner-desc">{esc(descricao)}</div>'
        f"</div>"
        f'<div class="erp-pills-inline">{bloco_pills}</div>'
        f"</div>",
        unsafe_allow_html=True,
    )


def render_kv_card(titulo: str, linhas: list[tuple[str, str, bool]]) -> None:
    """Renderiza cartão chave-valor estruturado (chave, valor, codigo_mono)."""
    itens_html: list[str] = []
    for chave, valor, usar_mono in linhas:
        val_fmt = f'<span class="erp-mono">{esc(valor)}</span>' if usar_mono else esc(valor)
        itens_html.append(
            f'<div class="erp-kv-row">'
            f'<span class="erp-kv-key">{esc(chave)}</span>'
            f'<span class="erp-kv-val">{val_fmt}</span>'
            f"</div>"
        )
    corpo = "".join(itens_html)
    st.markdown(
        f'<div class="erp-kv-card">'
        f'<div class="erp-kv-heading">{esc(titulo)}</div>'
        f"{corpo}"
        f"</div>",
        unsafe_allow_html=True,
    )


def render_stepper_os(
    *,
    status_atual: str,
    exige_vistoria: bool,
    ja_passou_por_vistoria: bool,
    dua_repassada: bool,
    insumos_baixados: bool,
) -> None:
    """Renderiza esteira visual horizontal de etapas da Ordem de Serviço no Detran-PE."""
    etapas: list[tuple[str, str]] = [
        (StatusOrdemServico.AGUARDANDO_DOCUMENTOS.value, "1. Documentação"),
    ]
    mostrar_vistoria = exige_vistoria or ja_passou_por_vistoria
    if mostrar_vistoria:
        etapas.append((StatusOrdemServico.EM_VISTORIA.value, "2. Vistoria"))
    num_dua = 3 if mostrar_vistoria else 2
    etapas.append((StatusOrdemServico.AGUARDANDO_DUA.value, f"{num_dua}. Guia DUA"))
    etapas.append((StatusOrdemServico.PROTOCOLADO_DETRAN.value, f"{num_dua + 1}. Protocolo Detran"))
    etapas.append((StatusOrdemServico.CONCLUIDO.value, f"{num_dua + 2}. Concluído"))

    codigos = [cod for cod, _ in etapas]
    em_pendencia = status_atual == StatusOrdemServico.PENDENCIA_DETRAN.value
    cancelado = status_atual == StatusOrdemServico.CANCELADO.value
    concluido = status_atual == StatusOrdemServico.CONCLUIDO.value

    idx_ativo = codigos.index(status_atual) if status_atual in codigos else -1
    blocos_html: list[str] = []
    for idx, (cod, rotulo) in enumerate(etapas):
        if concluido:
            classe = "erp-step erp-step-done"
            simbolo = "✓"
        elif cancelado:
            classe = "erp-step erp-step-todo"
            simbolo = "–"
        elif em_pendencia:
            if cod == StatusOrdemServico.AGUARDANDO_DOCUMENTOS.value or (
                cod == StatusOrdemServico.EM_VISTORIA.value and ja_passou_por_vistoria
            ) or (cod == StatusOrdemServico.AGUARDANDO_DUA.value and dua_repassada):
                classe = "erp-step erp-step-done"
                simbolo = "✓"
            elif cod == StatusOrdemServico.PROTOCOLADO_DETRAN.value:
                classe = "erp-step erp-step-blocked"
                simbolo = "!"
            else:
                classe = "erp-step erp-step-todo"
                simbolo = str(idx + 1)
        elif idx < idx_ativo:
            classe = "erp-step erp-step-done"
            simbolo = "✓"
        elif idx == idx_ativo:
            classe = "erp-step erp-step-active"
            simbolo = str(idx + 1)
        else:
            classe = "erp-step erp-step-todo"
            simbolo = str(idx + 1)

        blocos_html.append(
            f'<div class="{classe}">'
            f'<span class="erp-step-dot">{simbolo}</span>'
            f'<span class="erp-step-label">{esc(rotulo)}</span>'
            f"</div>"
        )

    pills_apoio = [
        render_pill_html(
            "Insumos: Baixados" if insumos_baixados else "Insumos: Pendentes",
            "ok" if insumos_baixados else "neutral",
        ),
        render_pill_html(
            "DUA: Repassada" if dua_repassada else "DUA: Pendente",
            "ok" if dua_repassada else "warn",
        ),
    ]
    if exige_vistoria:
        pills_apoio.append(
            render_pill_html(
                "Vistoria: Realizada" if ja_passou_por_vistoria else "Vistoria: Obrigatória",
                "ok" if ja_passou_por_vistoria else "warn",
            )
        )
    else:
        pills_apoio.append(render_pill_html("Vistoria: Dispensada", "neutral"))

    if em_pendencia:
        pills_apoio.insert(0, render_pill_html("Retida em Pendência Detran-PE", "err"))

    st.markdown(
        f'<div class="erp-stepper">{"".join(blocos_html)}</div>'
        f'<div class="erp-pills-inline" style="margin-bottom:0.75rem;">'
        f'{"".join(pills_apoio)}'
        f"</div>",
        unsafe_allow_html=True,
    )


def render_barra_quitacao(
    *,
    valor_original: Decimal,
    total_pago: Decimal,
    em_atraso: bool,
    cancelado: bool = False,
) -> None:
    """Renderiza barra visual de progresso de liquidação financeira do título."""
    if cancelado or valor_original <= Decimal("0.00"):
        pct = 0.0
    else:
        pct = float(min(Decimal("100.00"), (total_pago / valor_original) * Decimal("100.00")))

    if cancelado:
        cor = "#94A3B8"
        rotulo = "Título cancelado"
    elif pct >= 100.0:
        cor = "#059669"
        rotulo = "100% quitado"
    elif em_atraso:
        cor = "#DC2626"
        rotulo = f"{pct:.0f}% quitado · Saldo vencido"
    elif pct > 0.0:
        cor = "#D97706"
        rotulo = f"{pct:.0f}% quitado (parcial)"
    else:
        cor = "#0F4C81"
        rotulo = "0% quitado · Aguardando baixa"

    st.markdown(
        f'<div class="erp-prog-wrap">'
        f'<div class="erp-prog-meta">'
        f"<span>Progresso de Liquidação</span>"
        f"<span>{esc(rotulo)}</span>"
        f"</div>"
        f'<div class="erp-prog-track">'
        f'<div class="erp-prog-bar" style="width:{pct:.1f}%;background:{cor};"></div>'
        f"</div>"
        f"</div>",
        unsafe_allow_html=True,
    )
