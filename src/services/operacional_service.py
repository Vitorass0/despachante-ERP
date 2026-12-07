from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import psycopg

from src.core.auth import validar_ator_transacao
from src.core.clock import agora, dia_recife, garantir_aware_recife
from src.core.database import unit_of_work
from src.core.exceptions import (
    EntidadeNaoEncontradaError,
    RegraNegocioError,
    RetroatividadeInvalidaError,
    TransicaoInvalidaError,
)
from src.db.cadastros_db import buscar_servico_por_id, listar_materiais_servico_db
from src.db.compras_estoque_db import (
    obter_ultimo_ocorrido_insumos_db,
    travar_insumos_por_ids,
)
from src.db.vendas_operacional_db import (
    atualizar_status_os_db,
    buscar_os_detalhada_db,
    buscar_os_por_id,
    buscar_venda_por_id,
    inserir_historico_os_db,
    listar_historico_os_db,
    listar_ordens_servico_db,
    obter_ultimo_ocorrido_os_db,
    obter_venda_id_por_os_id,
    registrar_repasse_dua_os_db,
    verificar_passagem_vistoria_db,
)
from src.domain.enums import (
    FormaPagamento,
    MotivoPendenciaOS,
    NaturezaTitulo,
    OrigemEstoque,
    OrigemTitulo,
    StatusOrdemServico,
    StatusVenda,
    TipoMovimentacaoEstoque,
    TipoTitulo,
)
from src.domain.state_machine import (
    ESTADOS_ATIVOS_BAIXA_INSUMOS,
    ESTADOS_TERMINAIS_OS,
    normalizar_status_os,
    validar_transicao,
)
from src.domain.validators import (
    normalizar_decimal,
    normalizar_enum,
    normalizar_enum_opcional,
    normalizar_texto_opcional,
    normalizar_uuid,
)
from src.services.estoque_service import (
    limpar_cache_ui,
    quantizar_duas_casas,
    quantizar_quatro_casas,
    registrar_movimentacao_travada,
    validar_ocorrido_em_ator,
    validar_ocorrido_em_tipo,
)
from src.services.financeiro_service import criar_titulo, listar_titulos, registrar_baixa


def _normalizar_motivo_pendencia(motivo: str | MotivoPendenciaOS | None) -> str | None:
    if isinstance(motivo, str) and not motivo.strip():
        return None
    return normalizar_enum_opcional(motivo, MotivoPendenciaOS, rotulo="Motivo da pendência")


def validar_monotonicidade_os(
    conn: psycopg.Connection,
    os_row: dict[str, Any],
    ocorrido_recife: datetime,
) -> None:
    """Garante que ocorrido_recife não seja anterior à abertura nem ao último evento da OS."""
    if ocorrido_recife < garantir_aware_recife(os_row["ocorrido_em"]):
        raise RetroatividadeInvalidaError(
            "A data/hora da operação não pode ser anterior à abertura da Ordem de Serviço."
        )
    ultimo_hist = obter_ultimo_ocorrido_os_db(conn, os_row["id"])
    if ultimo_hist is not None and ocorrido_recife < garantir_aware_recife(ultimo_hist):
        raise RetroatividadeInvalidaError(
            "A data/hora da operação não pode ser anterior ao último evento da Ordem de Serviço."
        )


def _baixar_kit_materiais_os(
    uow_conn: psycopg.Connection,
    *,
    os_id: UUID,
    venda: dict[str, Any],
    servico: dict[str, Any],
    usuario_id: UUID,
    ocorrido_recife: datetime,
) -> None:
    """Consome atomicamente o kit padrão de insumos do serviço na saída de AGUARDANDO_DOCUMENTOS."""
    materiais = listar_materiais_servico_db(uow_conn, venda["servico_id"])
    if not materiais:
        return

    insumo_ids = [m["insumo_id"] for m in materiais]
    insumos_map = travar_insumos_por_ids(uow_conn, insumo_ids)
    ultimos_insumos = obter_ultimo_ocorrido_insumos_db(uow_conn, insumo_ids)

    motivo_baixa = (
        f"Baixa automática kit serviço - {servico['nome']} (Venda #{venda['codigo_venda']})"
    )
    for material in sorted(materiais, key=lambda item: item["insumo_id"]):
        insumo_id = material["insumo_id"]
        insumo = insumos_map.get(insumo_id)
        if insumo is None:
            raise EntidadeNaoEncontradaError("Insumo do kit do serviço não encontrado.")

        registrar_movimentacao_travada(
            uow_conn,
            insumo=insumo,
            ultimo_ocorrido_em=ultimos_insumos.get(insumo_id),
            tipo=TipoMovimentacaoEstoque.SAIDA_OPERACIONAL,
            quantidade=material["quantidade_padrao"],
            custo_unitario_momento=quantizar_quatro_casas(insumo["custo_medio_atual"]),
            novo_custo_medio=None,
            origem_tipo=OrigemEstoque.ORDEM_SERVICO,
            origem_id=os_id,
            motivo=motivo_baixa,
            usuario_id=usuario_id,
            ocorrido_recife=ocorrido_recife,
        )


def registrar_repasse_dua(
    *,
    os_id: UUID | str,
    valor_dua_real: Decimal | int | float | str,
    forma_pagamento: str | FormaPagamento,
    usuario_id: UUID | str,
    ocorrido_em: datetime,
    conn: psycopg.Connection | None = None,
) -> UUID:
    """Registra pagamento real da guia DUA da OS, gera despesa REPASSE_DUA_SAIDA e baixa integral.

    Retorna o UUID do título financeiro `REPASSE_DUA_SAIDA` gerado.
    """
    os_uuid = normalizar_uuid(os_id, rotulo="ordem de serviço")
    valor_norm = normalizar_decimal(
        valor_dua_real,
        nome_campo="Valor real da guia DUA",
        casas=2,
        permitir_zero=False,
    )
    forma_enum = normalizar_enum(forma_pagamento, FormaPagamento, rotulo="Forma de pagamento")
    validar_ocorrido_em_tipo(ocorrido_em)

    with unit_of_work(conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=False)
        ocorrido_recife = validar_ocorrido_em_ator(ocorrido_em, ator["perfil"])

        # Ordem canônica de locks: vendas_contratos -> ordens_servico -> titulos_financeiros
        venda_id = obter_venda_id_por_os_id(uow_conn, os_uuid)
        venda = buscar_venda_por_id(uow_conn, venda_id, for_update=True)
        os_row = buscar_os_por_id(uow_conn, os_uuid, for_update=True)

        if (
            venda["status_venda"] != StatusVenda.CONTRATADO
            or os_row["status_atual"] in ESTADOS_TERMINAIS_OS
        ):
            raise RegraNegocioError(
                f"Não é possível registrar repasse DUA em OS com status '{os_row['status_atual']}'."
            )
        if os_row["dua_repassada"]:
            raise RegraNegocioError(
                "O repasse da guia DUA já foi registrado para esta Ordem de Serviço."
            )

        validar_monotonicidade_os(uow_conn, os_row, ocorrido_recife)

        servico = buscar_servico_por_id(uow_conn, venda["servico_id"], for_update=False)
        registrar_repasse_dua_os_db(uow_conn, os_uuid, valor_dua_real=valor_norm)

        titulo_id = criar_titulo(
            uow_conn,
            tipo=TipoTitulo.DESPESA,
            natureza=NaturezaTitulo.REPASSE_DUA_SAIDA,
            descricao=f"Repasse DUA Detran-PE - {servico['nome']} (Venda #{venda['codigo_venda']})",
            valor_original=valor_norm,
            data_vencimento=dia_recife(ocorrido_recife),
            origem_tipo=OrigemTitulo.ORDEM_SERVICO,
            origem_id=os_uuid,
            usuario_id=ator["id"],
            ocorrido_em=ocorrido_recife,
        )
        registrar_baixa(
            titulo_id=titulo_id,
            valor_pago=valor_norm,
            forma_pagamento=forma_enum,
            usuario_id=ator["id"],
            ocorrido_em=ocorrido_recife,
            observacao="Baixa integral imediata no repasse da guia DUA",
            conn=uow_conn,
        )

    if conn is None:
        limpar_cache_ui()
    return titulo_id


def avancar_status_os(
    *,
    os_id: UUID | str,
    novo_status: str | StatusOrdemServico,
    usuario_id: UUID | str,
    ocorrido_em: datetime,
    numero_protocolo_detran: str | None = None,
    motivo_pendencia: str | MotivoPendenciaOS | None = None,
    observacao: str | None = None,
    conn: psycopg.Connection | None = None,
) -> None:
    """Avança a OS na esteira do Detran-PE validando máquina de estados, guardas e estoque."""
    os_uuid = normalizar_uuid(os_id, rotulo="ordem de serviço")
    novo_enum = normalizar_status_os(novo_status)
    validar_ocorrido_em_tipo(ocorrido_em)
    protocolo_norm = normalizar_texto_opcional(
        numero_protocolo_detran,
        nome_campo="Número do protocolo Detran-PE",
        max_len=40,
    )
    motivo_pend_norm = _normalizar_motivo_pendencia(motivo_pendencia)
    observacao_norm = normalizar_texto_opcional(observacao, nome_campo="Observação")

    with unit_of_work(conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=False)
        ocorrido_recife = validar_ocorrido_em_ator(ocorrido_em, ator["perfil"])

        # Ordem canônica de locks: vendas_contratos -> ordens_servico -> insumos (id ASC)
        venda_id = obter_venda_id_por_os_id(uow_conn, os_uuid)
        venda = buscar_venda_por_id(uow_conn, venda_id, for_update=True)
        os_row = buscar_os_por_id(uow_conn, os_uuid, for_update=True)

        if novo_enum == StatusOrdemServico.CANCELADO:
            raise TransicaoInvalidaError(
                "Para cancelar a Ordem de Serviço, utilize o cancelamento de venda/OS."
            )

        servico = buscar_servico_por_id(uow_conn, venda["servico_id"], for_update=False)
        ja_passou_vistoria = verificar_passagem_vistoria_db(uow_conn, os_uuid)
        validar_transicao(
            os_row["status_atual"],
            novo_enum,
            bool(servico["exige_vistoria"]),
            ja_passou_vistoria,
        )
        validar_monotonicidade_os(uow_conn, os_row, ocorrido_recife)

        if novo_enum == StatusOrdemServico.PENDENCIA_DETRAN:
            if motivo_pend_norm is None:
                raise RegraNegocioError(
                    "Motivo da pendência é obrigatório ao registrar PENDENCIA_DETRAN."
                )
            motivo_db: str | None = motivo_pend_norm
        else:
            if motivo_pend_norm is not None:
                raise RegraNegocioError(
                    "Motivo de pendência só deve ser informado ao mover para PENDENCIA_DETRAN."
                )
            motivo_db = None

        protocolo_final = (
            protocolo_norm if protocolo_norm is not None else os_row["numero_protocolo_detran"]
        )
        if novo_enum == StatusOrdemServico.PROTOCOLADO_DETRAN:
            if not protocolo_final:
                raise RegraNegocioError(
                    "Número do protocolo do Detran-PE é obrigatório para protocolar a OS."
                )
            if (
                quantizar_duas_casas(venda["valor_taxas_detran"]) > Decimal("0.00")
                and not os_row["dua_repassada"]
            ):
                raise RegraNegocioError(
                    "Não é possível protocolar no Detran-PE antes de registrar "
                    "o repasse da guia DUA."
                )
            if os_row["dua_repassada"]:
                titulos_dua = [
                    t
                    for t in listar_titulos(
                        natureza=NaturezaTitulo.REPASSE_DUA_SAIDA,
                        origem_tipo=OrigemTitulo.ORDEM_SERVICO,
                        origem_id=os_uuid,
                        conn=uow_conn,
                    )
                    if t["cancelado_em"] is None
                ]
                for titulo_dua in titulos_dua:
                    if ocorrido_recife < garantir_aware_recife(titulo_dua["ocorrido_em"]):
                        raise RetroatividadeInvalidaError(
                            "A data/hora do protocolo no Detran-PE não pode ser anterior "
                            "ao registro do repasse da guia DUA."
                        )

        data_conclusao_nova = (
            ocorrido_recife
            if novo_enum == StatusOrdemServico.CONCLUIDO
            else os_row["data_conclusao"]
        )

        insumos_baixados_novo = bool(os_row["insumos_baixados"])
        if (
            os_row["status_atual"] == StatusOrdemServico.AGUARDANDO_DOCUMENTOS
            and not insumos_baixados_novo
            and novo_enum in ESTADOS_ATIVOS_BAIXA_INSUMOS
        ):
            _baixar_kit_materiais_os(
                uow_conn,
                os_id=os_uuid,
                venda=venda,
                servico=servico,
                usuario_id=ator["id"],
                ocorrido_recife=ocorrido_recife,
            )
            insumos_baixados_novo = True

        atualizar_status_os_db(
            uow_conn,
            os_uuid,
            status_atual=novo_enum.value,
            motivo_pendencia=motivo_db,
            numero_protocolo_detran=protocolo_final,
            data_conclusao=data_conclusao_nova,
            insumos_baixados=insumos_baixados_novo,
        )
        inserir_historico_os_db(
            uow_conn,
            ordem_servico_id=os_uuid,
            status_anterior=os_row["status_atual"],
            status_novo=novo_enum.value,
            motivo_pendencia=motivo_db,
            observacao=observacao_norm,
            usuario_id=ator["id"],
            ocorrido_em=ocorrido_recife,
        )

    if conn is None:
        limpar_cache_ui()


def listar_ordens_servico(
    status_atual: str | StatusOrdemServico | None = None,
    placa_busca: str | None = None,
    cliente_busca: str | None = None,
    apenas_sla_atrasado: bool = False,
    conn: psycopg.Connection | None = None,
) -> list[dict[str, Any]]:
    """Lista Ordens de Serviço com filtros operacionais e indicação de atraso de SLA."""
    if not isinstance(apenas_sla_atrasado, bool):
        raise RegraNegocioError("O filtro apenas_sla_atrasado deve ser verdadeiro ou falso.")

    status_norm = normalizar_status_os(status_atual).value if status_atual is not None else None
    placa_norm = normalizar_texto_opcional(placa_busca, nome_campo="Busca por placa/protocolo")
    cliente_norm = normalizar_texto_opcional(cliente_busca, nome_campo="Busca por cliente")
    data_ref = dia_recife(agora())

    with unit_of_work(conn) as uow_conn:
        return listar_ordens_servico_db(
            uow_conn,
            data_referencia=data_ref,
            status_atual=status_norm,
            placa_busca=placa_norm,
            cliente_busca=cliente_norm,
            apenas_sla_atrasado=apenas_sla_atrasado,
        )


def obter_ordem_servico(
    os_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> dict[str, Any]:
    """Obtém detalhes completos da OS, histórico cronológico e kit de materiais do serviço."""
    os_uuid = normalizar_uuid(os_id, rotulo="ordem de serviço")
    data_ref = dia_recife(agora())

    with unit_of_work(conn) as uow_conn:
        os_detalhe = buscar_os_detalhada_db(uow_conn, os_uuid, data_referencia=data_ref)
        os_detalhe["historico"] = listar_historico_os_db(uow_conn, os_uuid)
        os_detalhe["materiais_kit"] = listar_materiais_servico_db(
            uow_conn, os_detalhe["servico_id"]
        )
        return os_detalhe


def listar_historico_os(
    os_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> list[dict[str, Any]]:
    """Lista a linha do tempo cronológica (ocorrido_em, seq) de uma OS existente."""
    os_uuid = normalizar_uuid(os_id, rotulo="ordem de serviço")
    with unit_of_work(conn) as uow_conn:
        buscar_os_por_id(uow_conn, os_uuid, for_update=False)
        return listar_historico_os_db(uow_conn, os_uuid)
