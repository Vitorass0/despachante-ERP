from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from src.core.clock import TZ_RECIFE, reset_clock_provider, set_clock_provider
from src.core.exceptions import (
    EntidadeNaoEncontradaError,
    EstoqueInsuficienteError,
    PermissaoNegadaError,
    RegraNegocioError,
    RetroatividadeInvalidaError,
    TransicaoInvalidaError,
    VagaEsgotadaError,
)
from src.db.vendas_operacional_db import verificar_passagem_vistoria_db
from src.domain.enums import (
    FormaPagamento,
    MotivoCancelamentoVenda,
    MotivoPendenciaOS,
    NaturezaTitulo,
    OrigemEstoque,
    OrigemTitulo,
    PapelCliente,
    SituacaoTitulo,
    StatusOrdemServico,
    StatusVenda,
    TipoMovimentacaoEstoque,
    TipoTitulo,
    TurnoAgenda,
)
from src.services.cadastros_service import (
    alterar_status_cliente,
    alterar_status_servico,
    alterar_status_veiculo,
    criar_cliente,
    criar_insumo,
    criar_servico,
    criar_veiculo,
    definir_materiais_servico,
    obter_insumo,
)
from src.services.compras_service import registrar_e_confirmar_compra
from src.services.estoque_service import listar_extrato_estoque
from src.services.financeiro_service import (
    listar_baixas_titulo,
    listar_titulos,
    registrar_baixa,
)
from src.services.operacional_service import (
    avancar_status_os,
    listar_historico_os,
    listar_ordens_servico,
    obter_ordem_servico,
    registrar_repasse_dua,
)
from src.services.vendas_service import (
    cancelar_venda_ou_os,
    contratar_venda,
    criar_orcamento,
    criar_ou_atualizar_vaga,
    listar_vagas,
    listar_vendas,
    obter_vaga,
    obter_venda,
)


@pytest.fixture(autouse=True)
def _restaurar_relogio():
    yield
    reset_clock_provider()


def _inserir_usuario(conn, *, perfil: str = "ADMIN", ativo: bool = True) -> dict:
    email = f"vo.{perfil.lower()}.{uuid4().hex[:8]}@ufape.edu.br"
    return conn.execute(
        """
        INSERT INTO usuarios (email, nome, perfil, ativo)
        VALUES (%s, %s, %s, %s)
        RETURNING id, email, nome, perfil, ativo
        """,
        (email, f"Usuário VO {perfil}", perfil, ativo),
    ).fetchone()


def _gerar_cpf_valido(semente: int) -> str:
    base = f"{semente:09d}"[-9:]
    if len(set(base)) == 1:
        base = "123456789"
    soma1 = sum(int(d) * p for d, p in zip(base, range(10, 1, -1), strict=True))
    dv1 = 0 if soma1 % 11 < 2 else 11 - (soma1 % 11)
    soma2 = sum(int(d) * p for d, p in zip(base + str(dv1), range(11, 1, -1), strict=True))
    dv2 = 0 if soma2 % 11 < 2 else 11 - (soma2 % 11)
    return f"{base}{dv1}{dv2}"


def _criar_cliente_teste(conn, usuario_id, *, semente: int = 100000001) -> dict:
    cid = criar_cliente(
        tipo_pessoa="PF",
        cpf_cnpj=_gerar_cpf_valido(semente),
        nome_razao_social=f"Cliente Teste {semente}",
        telefone="81999990000",
        email=f"cliente{semente}@exemplo.com",
        usuario_id=usuario_id,
        conn=conn,
    )
    return {"id": cid}


def _criar_veiculo_teste(conn, usuario_id, *, placa: str | None = None) -> dict:
    sufixo = uuid4().hex[:8].upper()
    vid = criar_veiculo(
        chassi=f"9BWZZZ377{sufixo}",
        marca_modelo="VW Polo Track",
        placa=placa,
        ano_modelo=2026,
        cor="Prata",
        usuario_id=usuario_id,
        conn=conn,
    )
    return {"id": vid}


def _criar_insumo_com_saldo(
    conn,
    usuario_id,
    *,
    nome: str,
    saldo: Decimal,
    custo: Decimal,
    ocorrido_em: datetime,
) -> dict:
    iid = criar_insumo(
        nome=nome,
        categoria="Papelaria",
        unidade_medida="un",
        localizacao="Armário 1",
        estoque_minimo=Decimal("2.00"),
        usuario_id=usuario_id,
        conn=conn,
    )
    if saldo > Decimal("0.00"):
        registrar_e_confirmar_compra(
            compra_avulsa=True,
            local_compra_avulsa="Kalunga Recife",
            data_vencimento=ocorrido_em.date() + timedelta(days=10),
            itens=[{"insumo_id": iid, "quantidade": saldo, "custo_unitario": custo}],
            usuario_id=usuario_id,
            ocorrido_em=ocorrido_em,
            conn=conn,
        )
    return obter_insumo(iid, conn=conn)


def _criar_servico_com_kit(
    conn,
    admin_id,
    *,
    nome: str | None = None,
    honorario: Decimal = Decimal("250.00"),
    taxa: Decimal = Decimal("180.00"),
    sla: int = 10,
    exige_vistoria: bool = True,
    materiais: list[dict] | None = None,
) -> dict:
    sid = criar_servico(
        nome=nome or f"Serviço {uuid4().hex[:8]}",
        valor_honorario_padrao=honorario,
        valor_taxa_detran_estimada=taxa,
        sla_dias_corridos=sla,
        exige_vistoria=exige_vistoria,
        usuario_id=admin_id,
        conn=conn,
    )
    if materiais:
        definir_materiais_servico(sid, materiais, usuario_id=admin_id, conn=conn)
    return {"id": sid}


class TestVendasEAgenda:
    def test_desconto_abate_honorarios_e_desconto_total_nao_gera_titulo_honorarios(self, db_conn):
        t0 = datetime(2026, 11, 20, 9, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t0)

        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        operador = _inserir_usuario(db_conn, perfil="OPERADOR")
        cliente1 = _criar_cliente_teste(db_conn, admin["id"], semente=100000101)
        cliente2 = _criar_cliente_teste(db_conn, admin["id"], semente=100000102)
        veiculo1 = _criar_veiculo_teste(db_conn, admin["id"])
        veiculo2 = _criar_veiculo_teste(db_conn, admin["id"])
        servico = _criar_servico_com_kit(
            db_conn,
            admin["id"],
            honorario=Decimal("250.00"),
            taxa=Decimal("180.00"),
            sla=7,
            exige_vistoria=False,
        )

        # Cenário A: R$ 250 honorários - R$ 50 desconto -> título de R$ 200 + DUA R$ 180
        venda_parcial_id = criar_orcamento(
            cliente_id=cliente1["id"],
            papel_cliente=PapelCliente.PROPRIETARIO,
            veiculo_id=veiculo1["id"],
            servico_id=servico["id"],
            agenda_vaga_id=None,
            valor_honorarios=Decimal("250.00"),
            valor_taxas_detran=Decimal("180.00"),
            valor_desconto=Decimal("50.00"),
            data_vencimento_recebimento=date(2026, 11, 30),
            usuario_id=operador["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )
        os1_id = contratar_venda(
            venda_id=venda_parcial_id,
            usuario_id=operador["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )
        assert os1_id is not None

        titulos1 = listar_titulos(
            origem_tipo=OrigemTitulo.VENDA, origem_id=venda_parcial_id, conn=db_conn
        )
        por_natureza1 = {t["natureza"]: t for t in titulos1}
        assert set(por_natureza1.keys()) == {
            NaturezaTitulo.HONORARIO_SERVICO,
            NaturezaTitulo.REPASSE_DUA_ENTRADA,
        }
        assert por_natureza1[NaturezaTitulo.HONORARIO_SERVICO]["valor_original"] == Decimal(
            "200.00"
        )
        assert por_natureza1[NaturezaTitulo.REPASSE_DUA_ENTRADA]["valor_original"] == Decimal(
            "180.00"
        )
        assert por_natureza1[NaturezaTitulo.HONORARIO_SERVICO]["tipo"] == TipoTitulo.RECEITA

        venda1 = obter_venda(venda_parcial_id, conn=db_conn)
        assert venda1["valor_total"] == Decimal("380.00")
        assert venda1["status_venda"] == StatusVenda.CONTRATADO
        assert venda1["os_id"] == os1_id

        # Cenário B: desconto integral (R$ 250 em R$ 250) -> NÃO cria título HONORARIO_SERVICO
        venda_zero_id = criar_orcamento(
            cliente_id=cliente2["id"],
            papel_cliente=PapelCliente.COMPRADOR,
            veiculo_id=veiculo2["id"],
            servico_id=servico["id"],
            agenda_vaga_id=None,
            valor_honorarios=Decimal("250.00"),
            valor_taxas_detran=Decimal("180.00"),
            valor_desconto=Decimal("250.00"),
            data_vencimento_recebimento=date(2026, 11, 30),
            usuario_id=operador["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )
        contratar_venda(
            venda_id=venda_zero_id,
            usuario_id=operador["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )
        titulos2 = listar_titulos(
            origem_tipo=OrigemTitulo.VENDA, origem_id=venda_zero_id, conn=db_conn
        )
        assert len(titulos2) == 1
        assert titulos2[0]["natureza"] == NaturezaTitulo.REPASSE_DUA_ENTRADA
        assert titulos2[0]["valor_original"] == Decimal("180.00")

    def test_vaga_capacidade_1_aceita_primeira_contratacao_e_lanca_vaga_esgotada_na_segunda(
        self, db_conn
    ):
        t0 = datetime(2026, 11, 20, 9, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t0)

        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        operador = _inserir_usuario(db_conn, perfil="OPERADOR")
        c1 = _criar_cliente_teste(db_conn, admin["id"], semente=100000201)
        c2 = _criar_cliente_teste(db_conn, admin["id"], semente=100000202)
        v1 = _criar_veiculo_teste(db_conn, admin["id"])
        v2 = _criar_veiculo_teste(db_conn, admin["id"])
        servico = _criar_servico_com_kit(db_conn, admin["id"], exige_vistoria=False)

        # OPERADOR não pode criar vaga na agenda
        with pytest.raises(PermissaoNegadaError):
            criar_ou_atualizar_vaga(
                data_atendimento=date(2026, 11, 22),
                turno=TurnoAgenda.MANHA,
                capacidade_maxima=1,
                usuario_id=operador["id"],
                conn=db_conn,
            )

        vaga_id = criar_ou_atualizar_vaga(
            data_atendimento=date(2026, 11, 22),
            turno=TurnoAgenda.MANHA,
            capacidade_maxima=1,
            usuario_id=admin["id"],
            conn=db_conn,
        )

        # Dois orçamentos apontando para a mesma vaga (orçamento NÃO ocupa vaga ainda)
        venda1_id = criar_orcamento(
            cliente_id=c1["id"],
            papel_cliente=PapelCliente.PROPRIETARIO,
            veiculo_id=v1["id"],
            servico_id=servico["id"],
            agenda_vaga_id=vaga_id,
            valor_honorarios=Decimal("250.00"),
            valor_taxas_detran=Decimal("180.00"),
            valor_desconto=Decimal("0.00"),
            data_vencimento_recebimento=date(2026, 11, 25),
            usuario_id=operador["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )
        venda2_id = criar_orcamento(
            cliente_id=c2["id"],
            papel_cliente=PapelCliente.PROPRIETARIO,
            veiculo_id=v2["id"],
            servico_id=servico["id"],
            agenda_vaga_id=vaga_id,
            valor_honorarios=Decimal("250.00"),
            valor_taxas_detran=Decimal("180.00"),
            valor_desconto=Decimal("0.00"),
            data_vencimento_recebimento=date(2026, 11, 25),
            usuario_id=operador["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )
        assert obter_vaga(vaga_id, conn=db_conn)["vagas_ocupadas"] == 0

        # 1ª contratação ocupa a única vaga
        contratar_venda(venda_id=venda1_id, usuario_id=operador["id"], ocorrido_em=t0, conn=db_conn)
        vaga_pos = obter_vaga(vaga_id, conn=db_conn)
        assert vaga_pos["vagas_ocupadas"] == 1
        assert vaga_pos["vagas_livres"] == 0

        # Admin não pode reduzir capacidade abaixo das vagas já ocupadas
        # Expande para 2 e ajusta de volta para 1 (== vagas_ocupadas): permitido
        criar_ou_atualizar_vaga(
            data_atendimento=date(2026, 11, 22),
            turno=TurnoAgenda.MANHA,
            capacidade_maxima=2,
            usuario_id=admin["id"],
            conn=db_conn,
        )
        # Reajusta para 1 (== vagas_ocupadas)
        vaga_atualizada_id = criar_ou_atualizar_vaga(
            data_atendimento=date(2026, 11, 22),
            turno=TurnoAgenda.MANHA,
            capacidade_maxima=1,
            usuario_id=admin["id"],
            conn=db_conn,
        )
        assert vaga_atualizada_id == vaga_id

        # 2ª contratação lança VagaEsgotadaError e mantém venda2 como ORCAMENTO
        with pytest.raises(VagaEsgotadaError):
            contratar_venda(
                venda_id=venda2_id, usuario_id=operador["id"], ocorrido_em=t0, conn=db_conn
            )
        assert obter_venda(venda2_id, conn=db_conn)["status_venda"] == StatusVenda.ORCAMENTO

        # Amplia para 2, ocupa a 2ª vaga e tenta reduzir para 1 -> erro
        criar_ou_atualizar_vaga(
            data_atendimento=date(2026, 11, 22),
            turno=TurnoAgenda.MANHA,
            capacidade_maxima=2,
            usuario_id=admin["id"],
            conn=db_conn,
        )
        contratar_venda(venda_id=venda2_id, usuario_id=operador["id"], ocorrido_em=t0, conn=db_conn)
        with pytest.raises(RegraNegocioError, match="ocupadas"):
            criar_ou_atualizar_vaga(
                data_atendimento=date(2026, 11, 22),
                turno=TurnoAgenda.MANHA,
                capacidade_maxima=1,
                usuario_id=admin["id"],
                conn=db_conn,
            )

    def test_cancelar_orcamento_nao_decrementa_vagas_ocupadas(self, db_conn):
        t0 = datetime(2026, 11, 20, 9, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 20, 11, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t1)

        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        c1 = _criar_cliente_teste(db_conn, admin["id"], semente=100000301)
        c2 = _criar_cliente_teste(db_conn, admin["id"], semente=100000302)
        v1 = _criar_veiculo_teste(db_conn, admin["id"])
        v2 = _criar_veiculo_teste(db_conn, admin["id"])
        servico = _criar_servico_com_kit(db_conn, admin["id"], exige_vistoria=False)

        vaga_id = criar_ou_atualizar_vaga(
            data_atendimento=date(2026, 11, 23),
            turno=TurnoAgenda.TARDE,
            capacidade_maxima=3,
            usuario_id=admin["id"],
            conn=db_conn,
        )

        venda_contratada_id = criar_orcamento(
            cliente_id=c1["id"],
            papel_cliente=PapelCliente.PROPRIETARIO,
            veiculo_id=v1["id"],
            servico_id=servico["id"],
            agenda_vaga_id=vaga_id,
            valor_honorarios=Decimal("200.00"),
            valor_taxas_detran=Decimal("100.00"),
            valor_desconto=Decimal("0.00"),
            data_vencimento_recebimento=date(2026, 11, 25),
            usuario_id=admin["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )
        contratar_venda(
            venda_id=venda_contratada_id, usuario_id=admin["id"], ocorrido_em=t0, conn=db_conn
        )

        orcamento_id = criar_orcamento(
            cliente_id=c2["id"],
            papel_cliente=PapelCliente.PROPRIETARIO,
            veiculo_id=v2["id"],
            servico_id=servico["id"],
            agenda_vaga_id=vaga_id,
            valor_honorarios=Decimal("200.00"),
            valor_taxas_detran=Decimal("100.00"),
            valor_desconto=Decimal("0.00"),
            data_vencimento_recebimento=date(2026, 11, 25),
            usuario_id=admin["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )
        assert obter_vaga(vaga_id, conn=db_conn)["vagas_ocupadas"] == 1

        cancelar_venda_ou_os(
            venda_id=orcamento_id,
            motivo_cancelamento=MotivoCancelamentoVenda.DESISTENCIA_CLIENTE,
            usuario_id=admin["id"],
            ocorrido_em=t1,
            conn=db_conn,
        )

        vaga_pos = obter_vaga(vaga_id, conn=db_conn)
        assert vaga_pos["vagas_ocupadas"] == 1
        orc_pos = obter_venda(orcamento_id, conn=db_conn)
        assert orc_pos["status_venda"] == StatusVenda.CANCELADO
        assert orc_pos["os_id"] is None
        assert (
            listar_titulos(origem_tipo=OrigemTitulo.VENDA, origem_id=orcamento_id, conn=db_conn)
            == []
        )

    def test_cancelar_venda_contratada_sem_e_com_recebimento_e_regra_data_vaga(self, db_conn):
        t0 = datetime(2026, 11, 20, 9, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 20, 14, 0, 0, tzinfo=TZ_RECIFE)
        t_futuro = datetime(2026, 11, 25, 10, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t_futuro)

        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        operador = _inserir_usuario(db_conn, perfil="OPERADOR")
        c1 = _criar_cliente_teste(db_conn, admin["id"], semente=100000401)
        c2 = _criar_cliente_teste(db_conn, admin["id"], semente=100000402)
        c3 = _criar_cliente_teste(db_conn, admin["id"], semente=100000403)
        v1 = _criar_veiculo_teste(db_conn, admin["id"])
        v2 = _criar_veiculo_teste(db_conn, admin["id"])
        v3 = _criar_veiculo_teste(db_conn, admin["id"])
        servico = _criar_servico_com_kit(db_conn, admin["id"], exige_vistoria=False)

        vaga_futura_id = criar_ou_atualizar_vaga(
            data_atendimento=date(2026, 11, 28),
            turno=TurnoAgenda.MANHA,
            capacidade_maxima=2,
            usuario_id=admin["id"],
            conn=db_conn,
        )
        vaga_passada_id = criar_ou_atualizar_vaga(
            data_atendimento=date(2026, 11, 22),
            turno=TurnoAgenda.TARDE,
            capacidade_maxima=2,
            usuario_id=admin["id"],
            conn=db_conn,
        )

        # Venda 1: contratada sem pagamento, vaga futura -> cancela venda, OS, títulos e libera vaga
        venda1_id = criar_orcamento(
            cliente_id=c1["id"],
            papel_cliente=PapelCliente.PROPRIETARIO,
            veiculo_id=v1["id"],
            servico_id=servico["id"],
            agenda_vaga_id=vaga_futura_id,
            valor_honorarios=Decimal("200.00"),
            valor_taxas_detran=Decimal("100.00"),
            valor_desconto=Decimal("0.00"),
            data_vencimento_recebimento=date(2026, 11, 30),
            usuario_id=operador["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )
        os1_id = contratar_venda(
            venda_id=venda1_id, usuario_id=operador["id"], ocorrido_em=t0, conn=db_conn
        )
        assert obter_vaga(vaga_futura_id, conn=db_conn)["vagas_ocupadas"] == 1

        cancelar_venda_ou_os(
            venda_id=venda1_id,
            motivo_cancelamento=MotivoCancelamentoVenda.DOCUMENTACAO_IRREGULAR,
            usuario_id=operador["id"],
            ocorrido_em=t1,
            conn=db_conn,
        )
        assert obter_vaga(vaga_futura_id, conn=db_conn)["vagas_ocupadas"] == 0
        assert obter_venda(venda1_id, conn=db_conn)["status_venda"] == StatusVenda.CANCELADO
        os1 = obter_ordem_servico(os1_id, conn=db_conn)
        assert os1["status_atual"] == StatusOrdemServico.CANCELADO
        assert [h["status_novo"] for h in os1["historico"]] == [
            StatusOrdemServico.AGUARDANDO_DOCUMENTOS,
            StatusOrdemServico.CANCELADO,
        ]
        titulos1 = listar_titulos(origem_tipo=OrigemTitulo.VENDA, origem_id=venda1_id, conn=db_conn)
        assert all(t["situacao"] == SituacaoTitulo.CANCELADO for t in titulos1)

        # Venda 2: contratada com sinal recebido -> bloqueia cancelamento no MVP
        venda2_id = criar_orcamento(
            cliente_id=c2["id"],
            papel_cliente=PapelCliente.PROPRIETARIO,
            veiculo_id=v2["id"],
            servico_id=servico["id"],
            agenda_vaga_id=vaga_futura_id,
            valor_honorarios=Decimal("200.00"),
            valor_taxas_detran=Decimal("100.00"),
            valor_desconto=Decimal("0.00"),
            data_vencimento_recebimento=date(2026, 11, 30),
            usuario_id=operador["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )
        os2_id = contratar_venda(
            venda_id=venda2_id, usuario_id=operador["id"], ocorrido_em=t0, conn=db_conn
        )
        titulo_hon2 = next(
            t
            for t in listar_titulos(
                origem_tipo=OrigemTitulo.VENDA, origem_id=venda2_id, conn=db_conn
            )
            if t["natureza"] == NaturezaTitulo.HONORARIO_SERVICO
        )
        registrar_baixa(
            titulo_id=titulo_hon2["id"],
            valor_pago=Decimal("50.00"),
            forma_pagamento=FormaPagamento.PIX,
            usuario_id=operador["id"],
            ocorrido_em=t1,
            conn=db_conn,
        )

        with pytest.raises(RegraNegocioError, match="baixa"):
            cancelar_venda_ou_os(
                venda_id=venda2_id,
                motivo_cancelamento=MotivoCancelamentoVenda.DESISTENCIA_CLIENTE,
                usuario_id=admin["id"],
                ocorrido_em=t_futuro,
                conn=db_conn,
            )
        assert obter_venda(venda2_id, conn=db_conn)["status_venda"] == StatusVenda.CONTRATADO
        assert (
            obter_ordem_servico(os2_id, conn=db_conn)["status_atual"]
            == StatusOrdemServico.AGUARDANDO_DOCUMENTOS
        )

        # Venda 3: vaga já passou (22/11 < 25/11) -> cancelamento NÃO libera vaga retroativa
        venda3_id = criar_orcamento(
            cliente_id=c3["id"],
            papel_cliente=PapelCliente.PROPRIETARIO,
            veiculo_id=v3["id"],
            servico_id=servico["id"],
            agenda_vaga_id=vaga_passada_id,
            valor_honorarios=Decimal("200.00"),
            valor_taxas_detran=Decimal("0.00"),
            valor_desconto=Decimal("0.00"),
            data_vencimento_recebimento=date(2026, 11, 30),
            usuario_id=admin["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )
        contratar_venda(venda_id=venda3_id, usuario_id=admin["id"], ocorrido_em=t0, conn=db_conn)
        assert obter_vaga(vaga_passada_id, conn=db_conn)["vagas_ocupadas"] == 1

        cancelar_venda_ou_os(
            venda_id=venda3_id,
            motivo_cancelamento=MotivoCancelamentoVenda.INADIMPLENCIA,
            usuario_id=admin["id"],
            ocorrido_em=t_futuro,
            conn=db_conn,
        )
        assert obter_vaga(vaga_passada_id, conn=db_conn)["vagas_ocupadas"] == 1

    def test_validacoes_entidades_inativas_data_vaga_passada_e_duplo_clique_contratar(
        self, db_conn
    ):
        t0 = datetime(2026, 11, 20, 9, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 25, 9, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t1)

        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        c_ativo = _criar_cliente_teste(db_conn, admin["id"], semente=100000501)
        c_inativo = _criar_cliente_teste(db_conn, admin["id"], semente=100000502)
        alterar_status_cliente(c_inativo["id"], False, usuario_id=admin["id"], conn=db_conn)

        v_ativo = _criar_veiculo_teste(db_conn, admin["id"])
        v_inativo = _criar_veiculo_teste(db_conn, admin["id"])
        alterar_status_veiculo(v_inativo["id"], False, usuario_id=admin["id"], conn=db_conn)

        s_ativo = _criar_servico_com_kit(db_conn, admin["id"], exige_vistoria=False)
        s_inativo = _criar_servico_com_kit(db_conn, admin["id"], exige_vistoria=False)
        alterar_status_servico(s_inativo["id"], False, usuario_id=admin["id"], conn=db_conn)

        with pytest.raises(RegraNegocioError, match="inativo"):
            criar_orcamento(
                cliente_id=c_inativo["id"],
                papel_cliente=PapelCliente.PROPRIETARIO,
                veiculo_id=v_ativo["id"],
                servico_id=s_ativo["id"],
                agenda_vaga_id=None,
                valor_honorarios=Decimal("100.00"),
                valor_taxas_detran=Decimal("0.00"),
                valor_desconto=Decimal("0.00"),
                data_vencimento_recebimento=date(2026, 11, 30),
                usuario_id=admin["id"],
                ocorrido_em=t0,
                conn=db_conn,
            )

        with pytest.raises(RegraNegocioError, match="inativo"):
            criar_orcamento(
                cliente_id=c_ativo["id"],
                papel_cliente=PapelCliente.PROPRIETARIO,
                veiculo_id=v_inativo["id"],
                servico_id=s_ativo["id"],
                agenda_vaga_id=None,
                valor_honorarios=Decimal("100.00"),
                valor_taxas_detran=Decimal("0.00"),
                valor_desconto=Decimal("0.00"),
                data_vencimento_recebimento=date(2026, 11, 30),
                usuario_id=admin["id"],
                ocorrido_em=t0,
                conn=db_conn,
            )

        with pytest.raises(RegraNegocioError, match="inativo"):
            criar_orcamento(
                cliente_id=c_ativo["id"],
                papel_cliente=PapelCliente.PROPRIETARIO,
                veiculo_id=v_ativo["id"],
                servico_id=s_inativo["id"],
                agenda_vaga_id=None,
                valor_honorarios=Decimal("100.00"),
                valor_taxas_detran=Decimal("0.00"),
                valor_desconto=Decimal("0.00"),
                data_vencimento_recebimento=date(2026, 11, 30),
                usuario_id=admin["id"],
                ocorrido_em=t0,
                conn=db_conn,
            )

        # Vaga no dia 22/11 não pode ser contratada em 25/11
        vaga_expirada = criar_ou_atualizar_vaga(
            data_atendimento=date(2026, 11, 22),
            turno=TurnoAgenda.MANHA,
            capacidade_maxima=3,
            usuario_id=admin["id"],
            conn=db_conn,
        )
        orc_expirado = criar_orcamento(
            cliente_id=c_ativo["id"],
            papel_cliente=PapelCliente.PROPRIETARIO,
            veiculo_id=v_ativo["id"],
            servico_id=s_ativo["id"],
            agenda_vaga_id=vaga_expirada,
            valor_honorarios=Decimal("100.00"),
            valor_taxas_detran=Decimal("0.00"),
            valor_desconto=Decimal("0.00"),
            data_vencimento_recebimento=date(2026, 11, 30),
            usuario_id=admin["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )
        with pytest.raises(RegraNegocioError, match="data|vaga|passou"):
            contratar_venda(
                venda_id=orc_expirado, usuario_id=admin["id"], ocorrido_em=t1, conn=db_conn
            )

        # Duplo clique em contratar_venda rejeita a 2ª chamada
        orc_ok = criar_orcamento(
            cliente_id=c_ativo["id"],
            papel_cliente=PapelCliente.PROPRIETARIO,
            veiculo_id=v_ativo["id"],
            servico_id=s_ativo["id"],
            agenda_vaga_id=None,
            valor_honorarios=Decimal("100.00"),
            valor_taxas_detran=Decimal("0.00"),
            valor_desconto=Decimal("0.00"),
            data_vencimento_recebimento=date(2026, 11, 30),
            usuario_id=admin["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )
        contratar_venda(venda_id=orc_ok, usuario_id=admin["id"], ocorrido_em=t1, conn=db_conn)
        with pytest.raises(RegraNegocioError):
            contratar_venda(venda_id=orc_ok, usuario_id=admin["id"], ocorrido_em=t1, conn=db_conn)

        # Consultas listar_vagas / listar_vendas funcionam com filtros
        assert len(listar_vagas(date(2026, 11, 22), date(2026, 11, 22), conn=db_conn)) >= 1
        vendas_contratadas = listar_vendas(status_venda="CONTRATADO", conn=db_conn)
        assert any(v["id"] == orc_ok for v in vendas_contratadas)
        venda_det = obter_venda(orc_ok, conn=db_conn)
        assert any(
            v["id"] == orc_ok
            for v in listar_vendas(busca=f"#{venda_det['codigo_venda']}", conn=db_conn)
        )


class TestOperacionalDetranEstoqueEDUA:
    def test_avancar_sem_estoque_suficiente_faz_rollback_total(self, db_conn):
        t0 = datetime(2026, 11, 20, 9, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 20, 10, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t1)

        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        cliente = _criar_cliente_teste(db_conn, admin["id"], semente=100000601)
        veiculo = _criar_veiculo_teste(db_conn, admin["id"])

        # Kit com 2 insumos: primeiro tem saldo suficiente, segundo NÃO tem saldo suficiente
        capa = _criar_insumo_com_saldo(
            db_conn,
            admin["id"],
            nome=f"Capa {uuid4().hex[:6]}",
            saldo=Decimal("5.00"),
            custo=Decimal("2.0000"),
            ocorrido_em=t0,
        )
        papel = _criar_insumo_com_saldo(
            db_conn,
            admin["id"],
            nome=f"Papel A4 {uuid4().hex[:6]}",
            saldo=Decimal("10.00"),
            custo=Decimal("0.0500"),
            ocorrido_em=t0,
        )
        servico = _criar_servico_com_kit(
            db_conn,
            admin["id"],
            exige_vistoria=True,
            materiais=[
                {"insumo_id": capa["id"], "quantidade_padrao": Decimal("1.00")},
                {"insumo_id": papel["id"], "quantidade_padrao": Decimal("25.00")},
            ],
        )

        venda_id = criar_orcamento(
            cliente_id=cliente["id"],
            papel_cliente=PapelCliente.PROPRIETARIO,
            veiculo_id=veiculo["id"],
            servico_id=servico["id"],
            agenda_vaga_id=None,
            valor_honorarios=Decimal("250.00"),
            valor_taxas_detran=Decimal("180.00"),
            valor_desconto=Decimal("0.00"),
            data_vencimento_recebimento=date(2026, 11, 30),
            usuario_id=admin["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )
        os_id = contratar_venda(
            venda_id=venda_id, usuario_id=admin["id"], ocorrido_em=t0, conn=db_conn
        )

        with pytest.raises(EstoqueInsuficienteError):
            avancar_status_os(
                os_id=os_id,
                novo_status=StatusOrdemServico.AGUARDANDO_DUA,
                usuario_id=admin["id"],
                ocorrido_em=t1,
                conn=db_conn,
            )

        # Rollback total: OS segue em AGUARDANDO_DOCUMENTOS, apenas 1 evento no histórico,
        # e nenhum insumo foi debitado (nem mesmo a capa que tinha saldo)
        os_pos = obter_ordem_servico(os_id, conn=db_conn)
        assert os_pos["status_atual"] == StatusOrdemServico.AGUARDANDO_DOCUMENTOS
        assert os_pos["insumos_baixados"] is False
        assert len(listar_historico_os(os_id, conn=db_conn)) == 1
        assert obter_insumo(capa["id"], conn=db_conn)["saldo_atual"] == Decimal("5.00")
        assert obter_insumo(papel["id"], conn=db_conn)["saldo_atual"] == Decimal("10.00")
        assert (
            len(
                [
                    m
                    for m in listar_extrato_estoque(insumo_id=capa["id"], conn=db_conn)
                    if m["tipo"] == TipoMovimentacaoEstoque.SAIDA_OPERACIONAL
                ]
            )
            == 0
        )

    def test_fluxo_completo_dua_vistoria_protocolo_pendencia_retorno_conclusao_e_timeline(
        self, db_conn
    ):
        t0 = datetime(2026, 11, 20, 9, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 20, 10, 0, 0, tzinfo=TZ_RECIFE)
        t2 = datetime(2026, 11, 21, 11, 0, 0, tzinfo=TZ_RECIFE)
        t3 = datetime(2026, 11, 21, 15, 0, 0, tzinfo=TZ_RECIFE)
        t4 = datetime(2026, 11, 22, 9, 30, 0, tzinfo=TZ_RECIFE)
        t5 = datetime(2026, 11, 23, 14, 0, 0, tzinfo=TZ_RECIFE)
        t6 = datetime(2026, 11, 24, 16, 0, 0, tzinfo=TZ_RECIFE)
        t7 = datetime(2026, 11, 25, 17, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t7)

        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        operador = _inserir_usuario(db_conn, perfil="OPERADOR")
        cliente = _criar_cliente_teste(db_conn, admin["id"], semente=100000701)
        veiculo = _criar_veiculo_teste(db_conn, admin["id"], placa="PEK1A23")
        capa = _criar_insumo_com_saldo(
            db_conn,
            admin["id"],
            nome=f"Capa Fluxo {uuid4().hex[:6]}",
            saldo=Decimal("10.00"),
            custo=Decimal("3.2500"),
            ocorrido_em=t0,
        )
        servico = _criar_servico_com_kit(
            db_conn,
            admin["id"],
            nome=f"Transferência {uuid4().hex[:6]}",
            honorario=Decimal("250.00"),
            taxa=Decimal("180.00"),
            sla=10,
            exige_vistoria=True,
            materiais=[{"insumo_id": capa["id"], "quantidade_padrao": Decimal("2.00")}],
        )

        venda_id = criar_orcamento(
            cliente_id=cliente["id"],
            papel_cliente=PapelCliente.COMPRADOR,
            veiculo_id=veiculo["id"],
            servico_id=servico["id"],
            agenda_vaga_id=None,
            valor_honorarios=Decimal("250.00"),
            valor_taxas_detran=Decimal("180.00"),
            valor_desconto=Decimal("0.00"),
            data_vencimento_recebimento=date(2026, 11, 30),
            usuario_id=operador["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )
        os_id = contratar_venda(
            venda_id=venda_id, usuario_id=operador["id"], ocorrido_em=t0, conn=db_conn
        )

        # 1) Avança para AGUARDANDO_DUA -> baixa única de insumos
        avancar_status_os(
            os_id=os_id,
            novo_status=StatusOrdemServico.AGUARDANDO_DUA,
            usuario_id=operador["id"],
            ocorrido_em=t1,
            observacao="Documentação conferida",
            conn=db_conn,
        )
        assert obter_insumo(capa["id"], conn=db_conn)["saldo_atual"] == Decimal("8.00")
        extrato_capa = listar_extrato_estoque(insumo_id=capa["id"], conn=db_conn)
        saidas = [m for m in extrato_capa if m["tipo"] == TipoMovimentacaoEstoque.SAIDA_OPERACIONAL]
        assert len(saidas) == 1
        assert saidas[0]["origem_tipo"] == OrigemEstoque.ORDEM_SERVICO
        assert saidas[0]["origem_id"] == os_id
        assert saidas[0]["custo_unitario_momento"] == Decimal("3.2500")

        # 2) Tentar protocolar sem vistoria -> TransicaoInvalidaError
        with pytest.raises(TransicaoInvalidaError, match="[Vv]istoria"):
            avancar_status_os(
                os_id=os_id,
                novo_status=StatusOrdemServico.PROTOCOLADO_DETRAN,
                usuario_id=operador["id"],
                ocorrido_em=t2,
                numero_protocolo_detran="DETRAN-PE-0001",
                conn=db_conn,
            )

        # 3) Avança para EM_VISTORIA
        avancar_status_os(
            os_id=os_id,
            novo_status=StatusOrdemServico.EM_VISTORIA,
            usuario_id=operador["id"],
            ocorrido_em=t2,
            observacao="Vistoria realizada no posto",
            conn=db_conn,
        )

        # 4) Tentar protocolar serviço com taxa > 0 SEM registrar_repasse_dua -> bloqueado
        with pytest.raises(RegraNegocioError, match="DUA"):
            avancar_status_os(
                os_id=os_id,
                novo_status=StatusOrdemServico.PROTOCOLADO_DETRAN,
                usuario_id=operador["id"],
                ocorrido_em=t3,
                numero_protocolo_detran="DETRAN-PE-0001",
                conn=db_conn,
            )

        # 5) Registrar repasse DUA com valor real diferente do estimado (192.50 vs 180.00)
        titulo_dua_id = registrar_repasse_dua(
            os_id=os_id,
            valor_dua_real=Decimal("192.50"),
            forma_pagamento=FormaPagamento.PIX,
            usuario_id=operador["id"],
            ocorrido_em=t3,
            conn=db_conn,
        )
        # Repasse DUA duplicado deve ser bloqueado
        with pytest.raises(RegraNegocioError, match="DUA"):
            registrar_repasse_dua(
                os_id=os_id,
                valor_dua_real=Decimal("192.50"),
                forma_pagamento=FormaPagamento.PIX,
                usuario_id=operador["id"],
                ocorrido_em=t3,
                conn=db_conn,
            )

        titulos_os = listar_titulos(
            origem_tipo=OrigemTitulo.ORDEM_SERVICO, origem_id=os_id, conn=db_conn
        )
        assert len(titulos_os) == 1
        assert titulos_os[0]["id"] == titulo_dua_id
        assert titulos_os[0]["tipo"] == TipoTitulo.DESPESA
        assert titulos_os[0]["natureza"] == NaturezaTitulo.REPASSE_DUA_SAIDA
        assert titulos_os[0]["valor_original"] == Decimal("192.50")
        assert titulos_os[0]["situacao"] == SituacaoTitulo.PAGO
        assert len(listar_baixas_titulo(titulo_dua_id, conn=db_conn)) == 1

        # 6) Protocolar sem informar protocolo -> bloqueado; informando protocolo -> permitido
        with pytest.raises(RegraNegocioError, match="protocolo"):
            avancar_status_os(
                os_id=os_id,
                novo_status=StatusOrdemServico.PROTOCOLADO_DETRAN,
                usuario_id=operador["id"],
                ocorrido_em=t4,
                conn=db_conn,
            )

        avancar_status_os(
            os_id=os_id,
            novo_status=StatusOrdemServico.PROTOCOLADO_DETRAN,
            usuario_id=operador["id"],
            ocorrido_em=t4,
            numero_protocolo_detran="DETRAN-PE-2026-991",
            conn=db_conn,
        )

        # 7) Registrar pendência exige motivo
        with pytest.raises(RegraNegocioError, match="Motivo"):
            avancar_status_os(
                os_id=os_id,
                novo_status=StatusOrdemServico.PENDENCIA_DETRAN,
                usuario_id=operador["id"],
                ocorrido_em=t5,
                conn=db_conn,
            )

        avancar_status_os(
            os_id=os_id,
            novo_status=StatusOrdemServico.PENDENCIA_DETRAN,
            usuario_id=operador["id"],
            ocorrido_em=t5,
            motivo_pendencia=MotivoPendenciaOS.EXIGENCIA_DETRAN,
            observacao="Solicitado comprovante de residência atualizado",
            conn=db_conn,
        )

        # Monotonicidade: tentar retroagir antes de t5 falha
        with pytest.raises(RetroatividadeInvalidaError):
            avancar_status_os(
                os_id=os_id,
                novo_status=StatusOrdemServico.AGUARDANDO_DUA,
                usuario_id=admin["id"],
                ocorrido_em=t4,
                conn=db_conn,
            )

        # 8) Retorno da pendência para AGUARDANDO_DUA (não deve baixar insumos novamente!)
        # e depois para PROTOCOLADO_DETRAN (preserva protocolo e limpa motivo_pendencia)
        avancar_status_os(
            os_id=os_id,
            novo_status=StatusOrdemServico.AGUARDANDO_DUA,
            usuario_id=operador["id"],
            ocorrido_em=t6,
            observacao="Documento entregue",
            conn=db_conn,
        )
        assert obter_insumo(capa["id"], conn=db_conn)["saldo_atual"] == Decimal("8.00")

        avancar_status_os(
            os_id=os_id,
            novo_status=StatusOrdemServico.PROTOCOLADO_DETRAN,
            usuario_id=operador["id"],
            ocorrido_em=t6,
            conn=db_conn,
        )

        # 9) Conclusão preenche data_conclusao = ocorrido_em
        avancar_status_os(
            os_id=os_id,
            novo_status=StatusOrdemServico.CONCLUIDO,
            usuario_id=operador["id"],
            ocorrido_em=t7,
            observacao="CRLV-e emitido",
            conn=db_conn,
        )

        os_final = obter_ordem_servico(os_id, conn=db_conn)
        assert os_final["status_atual"] == StatusOrdemServico.CONCLUIDO
        assert os_final["data_conclusao"] == t7
        assert os_final["motivo_pendencia"] is None
        assert os_final["numero_protocolo_detran"] == "DETRAN-PE-2026-991"
        assert os_final["dua_repassada"] is True
        assert os_final["valor_dua_real"] == Decimal("192.50")
        assert os_final["insumos_baixados"] is True
        assert os_final["ja_passou_por_vistoria"] is True

        historico = os_final["historico"]
        assert [h["status_novo"] for h in historico] == [
            StatusOrdemServico.AGUARDANDO_DOCUMENTOS,
            StatusOrdemServico.AGUARDANDO_DUA,
            StatusOrdemServico.EM_VISTORIA,
            StatusOrdemServico.PROTOCOLADO_DETRAN,
            StatusOrdemServico.PENDENCIA_DETRAN,
            StatusOrdemServico.AGUARDANDO_DUA,
            StatusOrdemServico.PROTOCOLADO_DETRAN,
            StatusOrdemServico.CONCLUIDO,
        ]
        # Linha do tempo monotônica
        tempos = [h["ocorrido_em"] for h in historico]
        assert tempos == sorted(tempos)

        # Estados terminais rejeitam novas operações
        with pytest.raises(TransicaoInvalidaError):
            avancar_status_os(
                os_id=os_id,
                novo_status=StatusOrdemServico.PENDENCIA_DETRAN,
                usuario_id=admin["id"],
                ocorrido_em=t7,
                motivo_pendencia=MotivoPendenciaOS.EXIGENCIA_DETRAN,
                conn=db_conn,
            )
        with pytest.raises(RegraNegocioError):
            registrar_repasse_dua(
                os_id=os_id,
                valor_dua_real=Decimal("100.00"),
                forma_pagamento=FormaPagamento.PIX,
                usuario_id=admin["id"],
                ocorrido_em=t7,
                conn=db_conn,
            )

        # Filtros da lista de OS
        assert any(
            o["id"] == os_id
            for o in listar_ordens_servico(
                status_atual=StatusOrdemServico.CONCLUIDO,
                placa_busca="PEK1A23",
                conn=db_conn,
            )
        )

    def test_baixa_unica_ao_ir_direto_para_em_vistoria_ou_protocolado_sem_taxa_e_sla_atrasado(
        self, db_conn
    ):
        t0 = datetime(2026, 11, 1, 9, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 2, 10, 0, 0, tzinfo=TZ_RECIFE)
        t_depois_sla = datetime(2026, 11, 20, 10, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t_depois_sla)

        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        cliente = _criar_cliente_teste(db_conn, admin["id"], semente=100000801)
        veiculo = _criar_veiculo_teste(db_conn, admin["id"])
        pasta = _criar_insumo_com_saldo(
            db_conn,
            admin["id"],
            nome=f"Pasta {uuid4().hex[:6]}",
            saldo=Decimal("4.00"),
            custo=Decimal("1.5000"),
            ocorrido_em=t0,
        )
        # Serviço sem vistoria e sem taxas estimadas (taxa = 0) com SLA de 2 dias
        servico = _criar_servico_com_kit(
            db_conn,
            admin["id"],
            honorario=Decimal("100.00"),
            taxa=Decimal("0.00"),
            sla=2,
            exige_vistoria=False,
            materiais=[{"insumo_id": pasta["id"], "quantidade_padrao": Decimal("1.00")}],
        )

        venda_id = criar_orcamento(
            cliente_id=cliente["id"],
            papel_cliente=PapelCliente.PROPRIETARIO,
            veiculo_id=veiculo["id"],
            servico_id=servico["id"],
            agenda_vaga_id=None,
            valor_honorarios=Decimal("100.00"),
            valor_taxas_detran=Decimal("0.00"),
            valor_desconto=Decimal("0.00"),
            data_vencimento_recebimento=date(2026, 11, 10),
            usuario_id=admin["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )
        os_id = contratar_venda(
            venda_id=venda_id, usuario_id=admin["id"], ocorrido_em=t0, conn=db_conn
        )

        # Prazo SLA = 01/11 + 2 dias = 03/11; relógio em 20/11 -> sla_atrasado = True
        atrasadas = listar_ordens_servico(apenas_sla_atrasado=True, conn=db_conn)
        assert any(o["id"] == os_id and o["sla_atrasado"] is True for o in atrasadas)

        # Avança direto de AGUARDANDO_DOCUMENTOS -> PROTOCOLADO_DETRAN sem taxa/DUA
        avancar_status_os(
            os_id=os_id,
            novo_status=StatusOrdemServico.PROTOCOLADO_DETRAN,
            usuario_id=admin["id"],
            ocorrido_em=t1,
            numero_protocolo_detran="DETRAN-ISENTO-01",
            conn=db_conn,
        )
        assert obter_insumo(pasta["id"], conn=db_conn)["saldo_atual"] == Decimal("3.00")
        assert obter_ordem_servico(os_id, conn=db_conn)["insumos_baixados"] is True

        # Cancelar venda após insumos baixados NÃO devolve insumos ao estoque
        cancelar_venda_ou_os(
            venda_id=venda_id,
            motivo_cancelamento=MotivoCancelamentoVenda.OUTRO,
            usuario_id=admin["id"],
            ocorrido_em=t_depois_sla,
            conn=db_conn,
        )
        assert obter_insumo(pasta["id"], conn=db_conn)["saldo_atual"] == Decimal("3.00")

        # Cancelamento após DUA paga bloqueia no MVP
        venda_dua_id = criar_orcamento(
            cliente_id=cliente["id"],
            papel_cliente=PapelCliente.PROPRIETARIO,
            veiculo_id=veiculo["id"],
            servico_id=servico["id"],
            agenda_vaga_id=None,
            valor_honorarios=Decimal("100.00"),
            valor_taxas_detran=Decimal("50.00"),
            valor_desconto=Decimal("0.00"),
            data_vencimento_recebimento=date(2026, 11, 25),
            usuario_id=admin["id"],
            ocorrido_em=t_depois_sla,
            conn=db_conn,
        )
        os_dua_id = contratar_venda(
            venda_id=venda_dua_id,
            usuario_id=admin["id"],
            ocorrido_em=t_depois_sla,
            conn=db_conn,
        )
        registrar_repasse_dua(
            os_id=os_dua_id,
            valor_dua_real=Decimal("50.00"),
            forma_pagamento=FormaPagamento.PIX,
            usuario_id=admin["id"],
            ocorrido_em=t_depois_sla,
            conn=db_conn,
        )
        with pytest.raises(RegraNegocioError, match="baixa"):
            cancelar_venda_ou_os(
                venda_id=venda_dua_id,
                motivo_cancelamento=MotivoCancelamentoVenda.DESISTENCIA_CLIENTE,
                usuario_id=admin["id"],
                ocorrido_em=t_depois_sla,
                conn=db_conn,
            )

        with pytest.raises(EntidadeNaoEncontradaError):
            obter_ordem_servico(uuid4(), conn=db_conn)

    def test_bloquear_cancelamento_venda_com_os_concluida(self, db_conn):
        t0 = datetime(2026, 11, 20, 9, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 21, 10, 0, 0, tzinfo=TZ_RECIFE)
        t2 = datetime(2026, 11, 22, 11, 0, 0, tzinfo=TZ_RECIFE)
        t3 = datetime(2026, 11, 23, 12, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t3)

        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        cliente = _criar_cliente_teste(db_conn, admin["id"], semente=100000901)
        veiculo = _criar_veiculo_teste(db_conn, admin["id"])
        servico = _criar_servico_com_kit(
            db_conn,
            admin["id"],
            honorario=Decimal("150.00"),
            taxa=Decimal("0.00"),
            sla=5,
            exige_vistoria=False,
        )

        venda_id = criar_orcamento(
            cliente_id=cliente["id"],
            papel_cliente=PapelCliente.PROPRIETARIO,
            veiculo_id=veiculo["id"],
            servico_id=servico["id"],
            agenda_vaga_id=None,
            valor_honorarios=Decimal("150.00"),
            valor_taxas_detran=Decimal("0.00"),
            valor_desconto=Decimal("0.00"),
            data_vencimento_recebimento=date(2026, 11, 30),
            usuario_id=admin["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )
        os_id = contratar_venda(
            venda_id=venda_id, usuario_id=admin["id"], ocorrido_em=t0, conn=db_conn
        )

        avancar_status_os(
            os_id=os_id,
            novo_status=StatusOrdemServico.PROTOCOLADO_DETRAN,
            usuario_id=admin["id"],
            ocorrido_em=t1,
            numero_protocolo_detran="DETRAN-CONCL-01",
            conn=db_conn,
        )
        avancar_status_os(
            os_id=os_id,
            novo_status=StatusOrdemServico.CONCLUIDO,
            usuario_id=admin["id"],
            ocorrido_em=t2,
            conn=db_conn,
        )

        with pytest.raises(RegraNegocioError, match="concluída"):
            cancelar_venda_ou_os(
                venda_id=venda_id,
                motivo_cancelamento=MotivoCancelamentoVenda.OUTRO,
                usuario_id=admin["id"],
                ocorrido_em=t3,
                conn=db_conn,
            )

        assert obter_venda(venda_id, conn=db_conn)["status_venda"] == StatusVenda.CONTRATADO
        assert (
            obter_ordem_servico(os_id, conn=db_conn)["status_atual"]
            == StatusOrdemServico.CONCLUIDO
        )

    def test_protocolar_anterior_ao_repasse_dua_rejeita_retroatividade(self, db_conn):
        t0 = datetime(2026, 11, 20, 9, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 21, 10, 0, 0, tzinfo=TZ_RECIFE)
        t2 = datetime(2026, 11, 22, 11, 0, 0, tzinfo=TZ_RECIFE)
        t3 = datetime(2026, 11, 23, 12, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t3)

        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        cliente = _criar_cliente_teste(db_conn, admin["id"], semente=100000902)
        veiculo = _criar_veiculo_teste(db_conn, admin["id"])
        servico = _criar_servico_com_kit(
            db_conn,
            admin["id"],
            honorario=Decimal("200.00"),
            taxa=Decimal("180.00"),
            sla=5,
            exige_vistoria=True,
        )

        venda_id = criar_orcamento(
            cliente_id=cliente["id"],
            papel_cliente=PapelCliente.PROPRIETARIO,
            veiculo_id=veiculo["id"],
            servico_id=servico["id"],
            agenda_vaga_id=None,
            valor_honorarios=Decimal("200.00"),
            valor_taxas_detran=Decimal("180.00"),
            valor_desconto=Decimal("0.00"),
            data_vencimento_recebimento=date(2026, 11, 30),
            usuario_id=admin["id"],
            ocorrido_em=t0,
            conn=db_conn,
        )
        os_id = contratar_venda(
            venda_id=venda_id, usuario_id=admin["id"], ocorrido_em=t0, conn=db_conn
        )

        avancar_status_os(
            os_id=os_id,
            novo_status=StatusOrdemServico.EM_VISTORIA,
            usuario_id=admin["id"],
            ocorrido_em=t1,
            conn=db_conn,
        )
        registrar_repasse_dua(
            os_id=os_id,
            valor_dua_real=Decimal("180.00"),
            forma_pagamento=FormaPagamento.PIX,
            usuario_id=admin["id"],
            ocorrido_em=t3,
            conn=db_conn,
        )

        # Protocolo em t2 (após EM_VISTORIA em t1, porém anterior ao repasse DUA em t3) deve falhar
        with pytest.raises(RetroatividadeInvalidaError, match="repasse"):
            avancar_status_os(
                os_id=os_id,
                novo_status=StatusOrdemServico.PROTOCOLADO_DETRAN,
                usuario_id=admin["id"],
                ocorrido_em=t2,
                numero_protocolo_detran="DETRAN-MONO-01",
                conn=db_conn,
            )

        assert (
            obter_ordem_servico(os_id, conn=db_conn)["status_atual"]
            == StatusOrdemServico.EM_VISTORIA
        )

        # Em t3 (igual ou posterior ao repasse DUA) deve permitir protocolar
        avancar_status_os(
            os_id=os_id,
            novo_status=StatusOrdemServico.PROTOCOLADO_DETRAN,
            usuario_id=admin["id"],
            ocorrido_em=t3,
            numero_protocolo_detran="DETRAN-MONO-01",
            conn=db_conn,
        )
        assert (
            obter_ordem_servico(os_id, conn=db_conn)["status_atual"]
            == StatusOrdemServico.PROTOCOLADO_DETRAN
        )


    def _abrir_os_com_vistoria_sem_taxa(self, db_conn, *, semente: int, t_abertura: datetime):
        """OS de serviço que exige vistoria e não tem taxa Detran (foco apenas na vistoria)."""
        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        cliente = _criar_cliente_teste(db_conn, admin["id"], semente=semente)
        veiculo = _criar_veiculo_teste(db_conn, admin["id"])
        servico = _criar_servico_com_kit(
            db_conn,
            admin["id"],
            honorario=Decimal("200.00"),
            taxa=Decimal("0.00"),
            sla=5,
            exige_vistoria=True,
        )
        venda_id = criar_orcamento(
            cliente_id=cliente["id"],
            papel_cliente=PapelCliente.PROPRIETARIO,
            veiculo_id=veiculo["id"],
            servico_id=servico["id"],
            agenda_vaga_id=None,
            valor_honorarios=Decimal("200.00"),
            valor_taxas_detran=Decimal("0.00"),
            valor_desconto=Decimal("0.00"),
            data_vencimento_recebimento=date(2026, 11, 30),
            usuario_id=admin["id"],
            ocorrido_em=t_abertura,
            conn=db_conn,
        )
        os_id = contratar_venda(
            venda_id=venda_id, usuario_id=admin["id"], ocorrido_em=t_abertura, conn=db_conn
        )
        return admin, os_id

    def test_vistoria_reprovada_bloqueia_protocolo_ate_nova_passagem_por_em_vistoria(
        self, db_conn
    ):
        t0 = datetime(2026, 11, 20, 9, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 20, 10, 0, 0, tzinfo=TZ_RECIFE)
        t2 = datetime(2026, 11, 20, 11, 0, 0, tzinfo=TZ_RECIFE)
        t3 = datetime(2026, 11, 21, 9, 0, 0, tzinfo=TZ_RECIFE)
        t4 = datetime(2026, 11, 21, 10, 0, 0, tzinfo=TZ_RECIFE)
        t5 = datetime(2026, 11, 22, 9, 0, 0, tzinfo=TZ_RECIFE)
        t6 = datetime(2026, 11, 22, 10, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t6)
        admin, os_id = self._abrir_os_com_vistoria_sem_taxa(
            db_conn, semente=100000951, t_abertura=t0
        )

        # Sem nenhuma vistoria ainda
        assert verificar_passagem_vistoria_db(db_conn, os_id) is False
        assert obter_ordem_servico(os_id, conn=db_conn)["ja_passou_por_vistoria"] is False

        # EM_VISTORIA -> vistoria válida
        avancar_status_os(
            os_id=os_id,
            novo_status=StatusOrdemServico.EM_VISTORIA,
            usuario_id=admin["id"],
            ocorrido_em=t1,
            conn=db_conn,
        )
        assert verificar_passagem_vistoria_db(db_conn, os_id) is True
        assert obter_ordem_servico(os_id, conn=db_conn)["ja_passou_por_vistoria"] is True

        # EM_VISTORIA -> PENDENCIA_DETRAN (REPROVACAO_VISTORIA): vistoria deixa de valer
        avancar_status_os(
            os_id=os_id,
            novo_status=StatusOrdemServico.PENDENCIA_DETRAN,
            usuario_id=admin["id"],
            ocorrido_em=t2,
            motivo_pendencia=MotivoPendenciaOS.REPROVACAO_VISTORIA,
            conn=db_conn,
        )
        assert verificar_passagem_vistoria_db(db_conn, os_id) is False
        detalhe = obter_ordem_servico(os_id, conn=db_conn)
        assert detalhe["ja_passou_por_vistoria"] is False
        assert detalhe["status_atual"] == StatusOrdemServico.PENDENCIA_DETRAN

        # PENDENCIA_DETRAN -> PROTOCOLADO_DETRAN direto: bloqueado
        with pytest.raises(TransicaoInvalidaError, match="[Vv]istoria"):
            avancar_status_os(
                os_id=os_id,
                novo_status=StatusOrdemServico.PROTOCOLADO_DETRAN,
                usuario_id=admin["id"],
                ocorrido_em=t3,
                numero_protocolo_detran="DETRAN-REPROVADA-01",
                conn=db_conn,
            )

        # Desvio por AGUARDANDO_DUA também não reabilita o protocolo
        avancar_status_os(
            os_id=os_id,
            novo_status=StatusOrdemServico.AGUARDANDO_DUA,
            usuario_id=admin["id"],
            ocorrido_em=t3,
            conn=db_conn,
        )
        with pytest.raises(TransicaoInvalidaError, match="[Vv]istoria"):
            avancar_status_os(
                os_id=os_id,
                novo_status=StatusOrdemServico.PROTOCOLADO_DETRAN,
                usuario_id=admin["id"],
                ocorrido_em=t4,
                numero_protocolo_detran="DETRAN-REPROVADA-01",
                conn=db_conn,
            )
        assert (
            obter_ordem_servico(os_id, conn=db_conn)["status_atual"]
            == StatusOrdemServico.AGUARDANDO_DUA
        )

        # Nova passagem por EM_VISTORIA (posterior à reprovação) libera o protocolo
        avancar_status_os(
            os_id=os_id,
            novo_status=StatusOrdemServico.EM_VISTORIA,
            usuario_id=admin["id"],
            ocorrido_em=t5,
            conn=db_conn,
        )
        assert verificar_passagem_vistoria_db(db_conn, os_id) is True
        assert obter_ordem_servico(os_id, conn=db_conn)["ja_passou_por_vistoria"] is True

        avancar_status_os(
            os_id=os_id,
            novo_status=StatusOrdemServico.PROTOCOLADO_DETRAN,
            usuario_id=admin["id"],
            ocorrido_em=t6,
            numero_protocolo_detran="DETRAN-REPROVADA-01",
            conn=db_conn,
        )
        assert (
            obter_ordem_servico(os_id, conn=db_conn)["status_atual"]
            == StatusOrdemServico.PROTOCOLADO_DETRAN
        )

    def test_pendencia_por_outro_motivo_nao_invalida_vistoria_realizada(self, db_conn):
        t0 = datetime(2026, 11, 20, 9, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 20, 10, 0, 0, tzinfo=TZ_RECIFE)
        t2 = datetime(2026, 11, 20, 11, 0, 0, tzinfo=TZ_RECIFE)
        t3 = datetime(2026, 11, 20, 12, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t3)
        admin, os_id = self._abrir_os_com_vistoria_sem_taxa(
            db_conn, semente=100000952, t_abertura=t0
        )

        avancar_status_os(
            os_id=os_id,
            novo_status=StatusOrdemServico.EM_VISTORIA,
            usuario_id=admin["id"],
            ocorrido_em=t1,
            conn=db_conn,
        )
        avancar_status_os(
            os_id=os_id,
            novo_status=StatusOrdemServico.PENDENCIA_DETRAN,
            usuario_id=admin["id"],
            ocorrido_em=t2,
            motivo_pendencia=MotivoPendenciaOS.EXIGENCIA_DETRAN,
            conn=db_conn,
        )
        assert verificar_passagem_vistoria_db(db_conn, os_id) is True
        assert obter_ordem_servico(os_id, conn=db_conn)["ja_passou_por_vistoria"] is True

        avancar_status_os(
            os_id=os_id,
            novo_status=StatusOrdemServico.PROTOCOLADO_DETRAN,
            usuario_id=admin["id"],
            ocorrido_em=t3,
            numero_protocolo_detran="DETRAN-EXIGENCIA-01",
            conn=db_conn,
        )

    def test_vistoria_reprovada_e_refeita_no_mesmo_instante_desempata_por_seq(self, db_conn):
        t0 = datetime(2026, 11, 20, 9, 0, 0, tzinfo=TZ_RECIFE)
        t1 = datetime(2026, 11, 20, 10, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t1)
        admin, os_id = self._abrir_os_com_vistoria_sem_taxa(
            db_conn, semente=100000953, t_abertura=t0
        )

        # Todos os eventos no mesmo ocorrido_em: a ordem canônica é (ocorrido_em, seq)
        avancar_status_os(
            os_id=os_id,
            novo_status=StatusOrdemServico.EM_VISTORIA,
            usuario_id=admin["id"],
            ocorrido_em=t1,
            conn=db_conn,
        )
        avancar_status_os(
            os_id=os_id,
            novo_status=StatusOrdemServico.PENDENCIA_DETRAN,
            usuario_id=admin["id"],
            ocorrido_em=t1,
            motivo_pendencia=MotivoPendenciaOS.REPROVACAO_VISTORIA,
            conn=db_conn,
        )
        assert verificar_passagem_vistoria_db(db_conn, os_id) is False

        avancar_status_os(
            os_id=os_id,
            novo_status=StatusOrdemServico.EM_VISTORIA,
            usuario_id=admin["id"],
            ocorrido_em=t1,
            conn=db_conn,
        )
        assert verificar_passagem_vistoria_db(db_conn, os_id) is True
        assert obter_ordem_servico(os_id, conn=db_conn)["ja_passou_por_vistoria"] is True
