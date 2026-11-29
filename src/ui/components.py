from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from datetime import date, datetime
from decimal import Decimal
from typing import Any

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
        return "🔴 ATRASADO (Parcial)" if tem_parcial else "🔴 ATRASADO"
    if status_visual == SituacaoTitulo.PAGO:
        return "🟢 PAGO"
    if status_visual == SituacaoTitulo.CANCELADO:
        return "⚪ CANCELADO"
    return "🟡 ABERTO (Parcial)" if tem_parcial else "🟡 ABERTO"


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
            "ATRASADO": "🚨",
            SituacaoTitulo.ABERTO.value: "⏳",
            SituacaoTitulo.PAGO.value: "✅",
            SituacaoTitulo.CANCELADO.value: "🚫",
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
