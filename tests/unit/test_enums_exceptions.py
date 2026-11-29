from __future__ import annotations

from src.core.exceptions import (
    EntidadeNaoEncontradaError,
    ErroDominio,
    EstoqueInsuficienteError,
    PermissaoNegadaError,
    RegraNegocioError,
    RetroatividadeInvalidaError,
    TransicaoInvalidaError,
    VagaEsgotadaError,
)
from src.domain.enums import (
    NATUREZAS_POR_TIPO,
    FormaPagamento,
    MotivoCancelamentoVenda,
    MotivoPendenciaOS,
    NaturezaTitulo,
    OrigemEstoque,
    OrigemTitulo,
    PapelCliente,
    PerfilUsuario,
    SituacaoTitulo,
    StatusCompra,
    StatusOrdemServico,
    StatusVenda,
    TipoMovimentacaoEstoque,
    TipoPessoa,
    TipoTitulo,
    TurnoAgenda,
)


def test_hierarquia_excecoes_dominio():
    subclasses = [
        PermissaoNegadaError,
        RetroatividadeInvalidaError,
        EstoqueInsuficienteError,
        VagaEsgotadaError,
        TransicaoInvalidaError,
        EntidadeNaoEncontradaError,
        RegraNegocioError,
    ]
    for exc_cls in subclasses:
        instancia = exc_cls("erro")
        assert isinstance(instancia, ErroDominio)
        assert isinstance(instancia, Exception)


def test_enums_espelham_checks_do_banco():
    assert {e.value for e in PerfilUsuario} == {"ADMIN", "OPERADOR"}
    assert {e.value for e in TipoPessoa} == {"PF", "PJ"}
    assert {e.value for e in FormaPagamento} == {
        "PIX",
        "DINHEIRO",
        "CARTAO_CREDITO",
        "CARTAO_DEBITO",
        "BOLETO",
        "TRANSFERENCIA",
    }
    assert {e.value for e in StatusCompra} == {"ABERTA", "CONFIRMADA", "CANCELADA"}
    assert {e.value for e in TipoMovimentacaoEstoque} == {
        "ENTRADA_COMPRA",
        "ESTORNO_COMPRA",
        "SAIDA_OPERACIONAL",
        "SAIDA_CONSUMO_INTERNO",
        "AJUSTE_ENTRADA",
        "AJUSTE_SAIDA",
    }
    assert {e.value for e in OrigemEstoque} == {"COMPRA", "ORDEM_SERVICO", "MANUAL"}
    assert {e.value for e in TurnoAgenda} == {"MANHA", "TARDE"}
    assert {e.value for e in PapelCliente} == {
        "PROPRIETARIO",
        "COMPRADOR",
        "VENDEDOR",
        "PROCURADOR",
    }
    assert {e.value for e in StatusVenda} == {"ORCAMENTO", "CONTRATADO", "CANCELADO"}
    assert {e.value for e in MotivoCancelamentoVenda} == {
        "DESISTENCIA_CLIENTE",
        "DOCUMENTACAO_IRREGULAR",
        "ERRO_LANCAMENTO",
        "INADIMPLENCIA",
        "OUTRO",
    }
    assert {e.value for e in StatusOrdemServico} == {
        "AGUARDANDO_DOCUMENTOS",
        "AGUARDANDO_DUA",
        "EM_VISTORIA",
        "PROTOCOLADO_DETRAN",
        "PENDENCIA_DETRAN",
        "CONCLUIDO",
        "CANCELADO",
    }
    assert {e.value for e in MotivoPendenciaOS} == {
        "FALTA_DOCUMENTO_CLIENTE",
        "MULTA_OU_DEBITO_ABERTO",
        "REPROVACAO_VISTORIA",
        "EXIGENCIA_DETRAN",
        "SISTEMA_DETRAN_INDISPONIVEL",
    }
    assert {e.value for e in TipoTitulo} == {"RECEITA", "DESPESA"}
    assert {e.value for e in NaturezaTitulo} == {
        "HONORARIO_SERVICO",
        "REPASSE_DUA_ENTRADA",
        "REPASSE_DUA_SAIDA",
        "COMPRA_INSUMO",
        "DESPESA_FIXA_OPERACIONAL",
        "ESTORNO_REEMBOLSO",
    }
    assert {e.value for e in OrigemTitulo} == {"VENDA", "COMPRA", "ORDEM_SERVICO", "MANUAL"}
    assert {e.value for e in SituacaoTitulo} == {"ABERTO", "PAGO", "CANCELADO"}
    assert set(NATUREZAS_POR_TIPO[TipoTitulo.RECEITA]) == {
        NaturezaTitulo.HONORARIO_SERVICO,
        NaturezaTitulo.REPASSE_DUA_ENTRADA,
    }
    assert set(NATUREZAS_POR_TIPO[TipoTitulo.DESPESA]) == {
        NaturezaTitulo.REPASSE_DUA_SAIDA,
        NaturezaTitulo.COMPRA_INSUMO,
        NaturezaTitulo.DESPESA_FIXA_OPERACIONAL,
        NaturezaTitulo.ESTORNO_REEMBOLSO,
    }
