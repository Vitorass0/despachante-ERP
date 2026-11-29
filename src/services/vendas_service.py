from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

import psycopg

from src.core.auth import validar_ator_transacao
from src.core.clock import agora, dia_recife, garantir_aware_recife
from src.core.database import unit_of_work
from src.core.exceptions import (
    RegraNegocioError,
    RetroatividadeInvalidaError,
    VagaEsgotadaError,
)
from src.db.cadastros_db import (
    buscar_cliente_por_id,
    buscar_servico_por_id,
    buscar_veiculo_por_id,
)
from src.db.vendas_operacional_db import (
    atualizar_capacidade_vaga_db,
    atualizar_ocupacao_vaga_db,
    atualizar_status_os_db,
    atualizar_venda_cancelada_db,
    atualizar_venda_contratada_db,
    buscar_os_por_venda_id,
    buscar_vaga_por_data_turno,
    buscar_vaga_por_id,
    buscar_venda_detalhada_db,
    buscar_venda_por_id,
    inserir_historico_os_db,
    inserir_ordem_servico_db,
    inserir_vaga_db,
    inserir_venda_orcamento_db,
    listar_vagas_db,
    listar_vendas_db,
    verificar_passagem_vistoria_db,
)
from src.domain.enums import (
    MotivoCancelamentoVenda,
    NaturezaTitulo,
    OrigemTitulo,
    PapelCliente,
    StatusOrdemServico,
    StatusVenda,
    TipoTitulo,
    TurnoAgenda,
)
from src.domain.state_machine import validar_transicao
from src.domain.validators import (
    normalizar_decimal,
    normalizar_enum,
    normalizar_enum_opcional,
    normalizar_inteiro_positivo,
    normalizar_texto_opcional,
    normalizar_uuid,
)
from src.services.estoque_service import (
    limpar_cache_ui,
    quantizar_duas_casas,
    validar_ocorrido_em_ator,
    validar_ocorrido_em_tipo,
)
from src.services.financeiro_service import (
    cancelar_titulos_por_origens_sem_baixa,
    criar_titulo,
    listar_titulos,
)
from src.services.operacional_service import validar_monotonicidade_os


def _normalizar_data(valor: date, *, nome_campo: str) -> date:
    if isinstance(valor, bool) or not isinstance(valor, date):
        raise RegraNegocioError(f"{nome_campo} deve ser uma data válida.")
    if isinstance(valor, datetime):
        if valor.tzinfo is None or valor.utcoffset() is None:
            raise RegraNegocioError(f"{nome_campo} em formato data/hora deve possuir fuso horário.")
        return dia_recife(valor)
    return valor


def _validar_entidades_ativas_venda(
    conn: psycopg.Connection,
    *,
    cliente_id: UUID,
    veiculo_id: UUID,
    servico_id: UUID,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    cliente = buscar_cliente_por_id(conn, cliente_id, for_update=False)
    if not cliente["ativo"]:
        raise RegraNegocioError(
            f"Cliente '{cliente['nome_razao_social']}' está inativo e não pode ser usado na venda."
        )

    veiculo = buscar_veiculo_por_id(conn, veiculo_id, for_update=False)
    if not veiculo["ativo"]:
        raise RegraNegocioError(
            f"Veículo '{veiculo['marca_modelo']}' está inativo e não pode ser usado na venda."
        )

    servico = buscar_servico_por_id(conn, servico_id, for_update=False)
    if not servico["ativo"]:
        raise RegraNegocioError(
            f"Serviço '{servico['nome']}' está inativo e não pode ser usado na venda."
        )

    return cliente, veiculo, servico


def criar_ou_atualizar_vaga(
    *,
    data_atendimento: date,
    turno: str | TurnoAgenda,
    capacidade_maxima: int,
    usuario_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> UUID:
    """Cria ou atualiza capacidade de vaga geral por (data_atendimento, turno) (ADMIN)."""
    data_norm = _normalizar_data(data_atendimento, nome_campo="Data de atendimento")
    turno_enum = normalizar_enum(turno, TurnoAgenda, rotulo="Turno")
    capacidade_norm = normalizar_inteiro_positivo(capacidade_maxima, nome_campo="Capacidade máxima")

    with unit_of_work(conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=True)

        vaga = buscar_vaga_por_data_turno(
            uow_conn,
            data_atendimento=data_norm,
            turno=turno_enum.value,
            for_update=True,
        )
        if vaga is None:
            vaga_id = inserir_vaga_db(
                uow_conn,
                data_atendimento=data_norm,
                turno=turno_enum.value,
                capacidade_maxima=capacidade_norm,
                criado_por=ator["id"],
            )
            if vaga_id is None:
                vaga = buscar_vaga_por_data_turno(
                    uow_conn,
                    data_atendimento=data_norm,
                    turno=turno_enum.value,
                    for_update=True,
                )
                assert vaga is not None

        if vaga is not None:
            if capacidade_norm < vaga["vagas_ocupadas"]:
                raise RegraNegocioError(
                    f"Capacidade máxima ({capacidade_norm}) não pode ser reduzida abaixo das "
                    f"vagas já ocupadas ({vaga['vagas_ocupadas']})."
                )
            vaga_id = atualizar_capacidade_vaga_db(
                uow_conn,
                vaga["id"],
                capacidade_maxima=capacidade_norm,
                atualizado_por=ator["id"],
                atualizado_em=agora(),
            )

    if conn is None:
        limpar_cache_ui()
    assert vaga_id is not None
    return vaga_id


def criar_orcamento(
    *,
    cliente_id: UUID | str,
    papel_cliente: str | PapelCliente = PapelCliente.PROPRIETARIO,
    veiculo_id: UUID | str,
    servico_id: UUID | str,
    agenda_vaga_id: UUID | str | None = None,
    valor_honorarios: Decimal | int | float | str,
    valor_taxas_detran: Decimal | int | float | str,
    valor_desconto: Decimal | int | float | str = Decimal("0.00"),
    data_vencimento_recebimento: date,
    usuario_id: UUID | str,
    ocorrido_em: datetime,
    conn: psycopg.Connection | None = None,
) -> UUID:
    """Cria um orçamento de serviço validando entidades ativas, sem ocupar vaga nem faturar."""
    cliente_uuid = normalizar_uuid(cliente_id, rotulo="cliente")
    papel_enum = normalizar_enum(papel_cliente, PapelCliente, rotulo="Papel do cliente")
    veiculo_uuid = normalizar_uuid(veiculo_id, rotulo="veículo")
    servico_uuid = normalizar_uuid(servico_id, rotulo="serviço")
    vaga_uuid = (
        normalizar_uuid(agenda_vaga_id, rotulo="vaga da agenda")
        if agenda_vaga_id is not None
        else None
    )

    honorarios_norm = normalizar_decimal(
        valor_honorarios,
        nome_campo="Valor dos honorários",
        casas=2,
        permitir_zero=True,
    )
    taxas_norm = normalizar_decimal(
        valor_taxas_detran,
        nome_campo="Valor das taxas Detran",
        casas=2,
        permitir_zero=True,
    )
    desconto_norm = normalizar_decimal(
        valor_desconto,
        nome_campo="Valor do desconto",
        casas=2,
        permitir_zero=True,
    )
    if desconto_norm > honorarios_norm:
        raise RegraNegocioError(
            "O valor do desconto não pode ser maior que o valor dos honorários."
        )

    vencimento_norm = _normalizar_data(
        data_vencimento_recebimento, nome_campo="Data de vencimento do recebimento"
    )
    validar_ocorrido_em_tipo(ocorrido_em)

    with unit_of_work(conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=False)
        ocorrido_recife = validar_ocorrido_em_ator(ocorrido_em, ator["perfil"])

        _validar_entidades_ativas_venda(
            uow_conn,
            cliente_id=cliente_uuid,
            veiculo_id=veiculo_uuid,
            servico_id=servico_uuid,
        )
        if vaga_uuid is not None:
            buscar_vaga_por_id(uow_conn, vaga_uuid, for_update=False)

        venda_id = inserir_venda_orcamento_db(
            uow_conn,
            cliente_id=cliente_uuid,
            papel_cliente=papel_enum.value,
            veiculo_id=veiculo_uuid,
            servico_id=servico_uuid,
            agenda_vaga_id=vaga_uuid,
            valor_honorarios=honorarios_norm,
            valor_taxas_detran=taxas_norm,
            valor_desconto=desconto_norm,
            data_vencimento_recebimento=vencimento_norm,
            usuario_id=ator["id"],
            ocorrido_em=ocorrido_recife,
        )

    if conn is None:
        limpar_cache_ui()
    return venda_id


def contratar_venda(
    *,
    venda_id: UUID | str,
    usuario_id: UUID | str,
    ocorrido_em: datetime,
    conn: psycopg.Connection | None = None,
) -> UUID:
    """Contrata orçamento em transação ACID: ocupa vaga, gera OS e cria títulos a receber."""
    venda_uuid = normalizar_uuid(venda_id, rotulo="venda")
    validar_ocorrido_em_tipo(ocorrido_em)

    with unit_of_work(conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=False)
        ocorrido_recife = validar_ocorrido_em_ator(ocorrido_em, ator["perfil"])

        # Ordem canônica de locks: vendas_contratos -> agenda_vagas -> titulos_financeiros
        venda = buscar_venda_por_id(uow_conn, venda_uuid, for_update=True)
        if venda["status_venda"] != StatusVenda.ORCAMENTO:
            raise RegraNegocioError(
                f"Venda não pode ser contratada pois está com status '{venda['status_venda']}'."
            )
        if ocorrido_recife < garantir_aware_recife(venda["ocorrido_em"]):
            raise RetroatividadeInvalidaError(
                "A data/hora da contratação não pode ser anterior à criação do orçamento."
            )

        _, _, servico = _validar_entidades_ativas_venda(
            uow_conn,
            cliente_id=venda["cliente_id"],
            veiculo_id=venda["veiculo_id"],
            servico_id=venda["servico_id"],
        )

        if venda["agenda_vaga_id"] is not None:
            vaga = buscar_vaga_por_id(uow_conn, venda["agenda_vaga_id"], for_update=True)
            if vaga["data_atendimento"] < dia_recife(ocorrido_recife):
                raise RegraNegocioError(
                    "A data da vaga selecionada na agenda já passou em relação "
                    "à data da contratação."
                )
            if vaga["vagas_ocupadas"] >= vaga["capacidade_maxima"]:
                raise VagaEsgotadaError(
                    f"Vaga esgotada para {vaga['data_atendimento'].strftime('%d/%m/%Y')} "
                    f"({vaga['turno']})."
                )
            atualizar_ocupacao_vaga_db(
                uow_conn,
                vaga["id"],
                vagas_ocupadas=vaga["vagas_ocupadas"] + 1,
                atualizado_por=ator["id"],
                atualizado_em=agora(),
            )

        atualizar_venda_contratada_db(
            uow_conn,
            venda_uuid,
            contratado_em=ocorrido_recife,
        )

        data_prazo_sla = dia_recife(ocorrido_recife) + timedelta(
            days=int(servico["sla_dias_corridos"])
        )
        os_id = inserir_ordem_servico_db(
            uow_conn,
            venda_id=venda_uuid,
            status_atual=StatusOrdemServico.AGUARDANDO_DOCUMENTOS.value,
            data_prazo_sla=data_prazo_sla,
            responsavel_id=ator["id"],
            ocorrido_em=ocorrido_recife,
        )
        inserir_historico_os_db(
            uow_conn,
            ordem_servico_id=os_id,
            status_anterior=None,
            status_novo=StatusOrdemServico.AGUARDANDO_DOCUMENTOS.value,
            motivo_pendencia=None,
            observacao="Abertura automática da Ordem de Serviço na contratação",
            usuario_id=ator["id"],
            ocorrido_em=ocorrido_recife,
        )

        honorario_liquido = quantizar_duas_casas(venda["valor_honorarios"]) - quantizar_duas_casas(
            venda["valor_desconto"]
        )
        if honorario_liquido > Decimal("0.00"):
            criar_titulo(
                uow_conn,
                tipo=TipoTitulo.RECEITA,
                natureza=NaturezaTitulo.HONORARIO_SERVICO,
                descricao=f"Honorários - {servico['nome']} (Venda #{venda['codigo_venda']})",
                valor_original=honorario_liquido,
                data_vencimento=venda["data_vencimento_recebimento"],
                origem_tipo=OrigemTitulo.VENDA,
                origem_id=venda_uuid,
                usuario_id=ator["id"],
                ocorrido_em=ocorrido_recife,
            )

        taxas_detran = quantizar_duas_casas(venda["valor_taxas_detran"])
        if taxas_detran > Decimal("0.00"):
            criar_titulo(
                uow_conn,
                tipo=TipoTitulo.RECEITA,
                natureza=NaturezaTitulo.REPASSE_DUA_ENTRADA,
                descricao=(
                    f"Taxas Detran/DUA - {servico['nome']} (Venda #{venda['codigo_venda']})"
                ),
                valor_original=taxas_detran,
                data_vencimento=venda["data_vencimento_recebimento"],
                origem_tipo=OrigemTitulo.VENDA,
                origem_id=venda_uuid,
                usuario_id=ator["id"],
                ocorrido_em=ocorrido_recife,
            )

    if conn is None:
        limpar_cache_ui()
    return os_id


def cancelar_venda_ou_os(
    *,
    venda_id: UUID | str,
    motivo_cancelamento: str | MotivoCancelamentoVenda,
    usuario_id: UUID | str,
    ocorrido_em: datetime,
    conn: psycopg.Connection | None = None,
) -> None:
    """Cancela orçamento ou venda contratada (sem baixas financeiras), liberando vaga futura."""
    venda_uuid = normalizar_uuid(venda_id, rotulo="venda")
    motivo_enum = normalizar_enum(
        motivo_cancelamento, MotivoCancelamentoVenda, rotulo="Motivo do cancelamento"
    )
    validar_ocorrido_em_tipo(ocorrido_em)

    with unit_of_work(conn) as uow_conn:
        ator = validar_ator_transacao(uow_conn, usuario_id, exigir_admin=False)
        ocorrido_recife = validar_ocorrido_em_ator(ocorrido_em, ator["perfil"])

        # Ordem canônica de locks:
        # vendas_contratos -> ordens_servico -> agenda_vagas -> titulos_financeiros
        venda = buscar_venda_por_id(uow_conn, venda_uuid, for_update=True)
        if venda["status_venda"] == StatusVenda.CANCELADO:
            raise RegraNegocioError("Esta venda/orçamento já está cancelada.")

        if venda["status_venda"] == StatusVenda.ORCAMENTO:
            if ocorrido_recife < garantir_aware_recife(venda["ocorrido_em"]):
                raise RetroatividadeInvalidaError(
                    "A data/hora do cancelamento não pode ser anterior à criação do orçamento."
                )
            atualizar_venda_cancelada_db(
                uow_conn,
                venda_uuid,
                motivo_cancelamento=motivo_enum.value,
                cancelado_em=ocorrido_recife,
                cancelado_por=ator["id"],
            )
        elif venda["status_venda"] == StatusVenda.CONTRATADO:
            if ocorrido_recife < garantir_aware_recife(venda["contratado_em"]):
                raise RetroatividadeInvalidaError(
                    "A data/hora do cancelamento não pode ser anterior à contratação da venda."
                )

            os_row = buscar_os_por_venda_id(uow_conn, venda_uuid, for_update=True)
            validar_monotonicidade_os(uow_conn, os_row, ocorrido_recife)
            os_nao_concluida = os_row["status_atual"] != StatusOrdemServico.CONCLUIDO
            if os_nao_concluida:
                servico = buscar_servico_por_id(uow_conn, venda["servico_id"], for_update=False)
                ja_passou_vistoria = verificar_passagem_vistoria_db(uow_conn, os_row["id"])
                validar_transicao(
                    os_row["status_atual"],
                    StatusOrdemServico.CANCELADO,
                    bool(servico["exige_vistoria"]),
                    ja_passou_vistoria,
                )

            vaga: dict[str, Any] | None = None
            if venda["agenda_vaga_id"] is not None:
                vaga = buscar_vaga_por_id(uow_conn, venda["agenda_vaga_id"], for_update=True)

            try:
                cancelar_titulos_por_origens_sem_baixa(
                    uow_conn,
                    origens=[
                        (OrigemTitulo.VENDA, venda_uuid),
                        (OrigemTitulo.ORDEM_SERVICO, os_row["id"]),
                    ],
                    usuario_id=ator["id"],
                    ocorrido_em=ocorrido_recife,
                    motivo=f"Cancelamento da venda #{venda['codigo_venda']}: {motivo_enum.value}",
                )
            except RegraNegocioError as exc:
                if "baixa financeira" in str(exc).lower():
                    raise RegraNegocioError(
                        "Não é possível cancelar venda/OS que já possui baixa financeira "
                        "registrada (recebimento ou repasse DUA já pago)."
                    ) from exc
                raise

            atualizar_venda_cancelada_db(
                uow_conn,
                venda_uuid,
                motivo_cancelamento=motivo_enum.value,
                cancelado_em=ocorrido_recife,
                cancelado_por=ator["id"],
            )

            if os_nao_concluida:
                atualizar_status_os_db(
                    uow_conn,
                    os_row["id"],
                    status_atual=StatusOrdemServico.CANCELADO.value,
                    motivo_pendencia=None,
                    numero_protocolo_detran=os_row["numero_protocolo_detran"],
                    data_conclusao=os_row["data_conclusao"],
                    insumos_baixados=bool(os_row["insumos_baixados"]),
                )
                inserir_historico_os_db(
                    uow_conn,
                    ordem_servico_id=os_row["id"],
                    status_anterior=os_row["status_atual"],
                    status_novo=StatusOrdemServico.CANCELADO.value,
                    motivo_pendencia=None,
                    observacao=(
                        f"Cancelamento da venda #{venda['codigo_venda']}: {motivo_enum.value}"
                    ),
                    usuario_id=ator["id"],
                    ocorrido_em=ocorrido_recife,
                )

            if (
                vaga is not None
                and vaga["data_atendimento"] >= dia_recife(ocorrido_recife)
                and vaga["vagas_ocupadas"] > 0
            ):
                atualizar_ocupacao_vaga_db(
                    uow_conn,
                    vaga["id"],
                    vagas_ocupadas=vaga["vagas_ocupadas"] - 1,
                    atualizado_por=ator["id"],
                    atualizado_em=agora(),
                )
        else:
            raise RegraNegocioError(f"Status de venda inesperado: {venda['status_venda']}.")

    if conn is None:
        limpar_cache_ui()


def listar_vagas(
    data_inicio: date | None = None,
    data_fim: date | None = None,
    *,
    apenas_com_saldo: bool = False,
    conn: psycopg.Connection | None = None,
) -> list[dict[str, Any]]:
    """Lista vagas da agenda por período e disponibilidade."""
    if not isinstance(apenas_com_saldo, bool):
        raise RegraNegocioError("O filtro apenas_com_saldo deve ser verdadeiro ou falso.")

    inicio_norm = (
        _normalizar_data(data_inicio, nome_campo="Data inicial")
        if data_inicio is not None
        else None
    )
    fim_norm = _normalizar_data(data_fim, nome_campo="Data final") if data_fim is not None else None
    if inicio_norm is not None and fim_norm is not None and inicio_norm > fim_norm:
        raise RegraNegocioError("A data inicial não pode ser posterior à data final.")

    with unit_of_work(conn) as uow_conn:
        return listar_vagas_db(
            uow_conn,
            data_inicio=inicio_norm,
            data_fim=fim_norm,
            apenas_com_saldo=apenas_com_saldo,
        )


def obter_vaga(
    vaga_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> dict[str, Any]:
    """Obtém uma vaga da agenda pelo UUID."""
    alvo_id = normalizar_uuid(vaga_id, rotulo="vaga da agenda")
    with unit_of_work(conn) as uow_conn:
        return buscar_vaga_por_id(uow_conn, alvo_id, for_update=False)


def listar_vendas(
    status_venda: str | StatusVenda | None = None,
    busca: str | None = None,
    conn: psycopg.Connection | None = None,
) -> list[dict[str, Any]]:
    """Lista orçamentos e contratos com dados de cliente, veículo, serviço e OS."""
    status_norm = normalizar_enum_opcional(status_venda, StatusVenda, rotulo="Status da venda")
    busca_norm = normalizar_texto_opcional(busca, nome_campo="Busca")
    with unit_of_work(conn) as uow_conn:
        return listar_vendas_db(uow_conn, status_venda=status_norm, busca=busca_norm)


def obter_venda(
    venda_id: UUID | str,
    conn: psycopg.Connection | None = None,
) -> dict[str, Any]:
    """Obtém detalhes completos de uma venda/orçamento e seus títulos financeiros."""
    alvo_id = normalizar_uuid(venda_id, rotulo="venda")
    with unit_of_work(conn) as uow_conn:
        detalhe = buscar_venda_detalhada_db(uow_conn, alvo_id)
        titulos_venda = listar_titulos(
            origem_tipo=OrigemTitulo.VENDA,
            origem_id=alvo_id,
            conn=uow_conn,
        )
        titulos_os = (
            listar_titulos(
                origem_tipo=OrigemTitulo.ORDEM_SERVICO,
                origem_id=detalhe["os_id"],
                conn=uow_conn,
            )
            if detalhe.get("os_id") is not None
            else []
        )
        detalhe["titulos"] = [*titulos_venda, *titulos_os]
        return detalhe
