from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from src.core.clock import TZ_RECIFE, reset_clock_provider, set_clock_provider
from src.domain.enums import (
    FormaPagamento,
    NaturezaTitulo,
    OrigemTitulo,
    PapelCliente,
    SituacaoTitulo,
    StatusOrdemServico,
    TipoTitulo,
    TurnoAgenda,
)
from src.services.cadastros_service import (
    criar_cliente,
    criar_fornecedor,
    criar_insumo,
    criar_servico,
    criar_veiculo,
    definir_materiais_servico,
)
from src.services.compras_service import registrar_e_confirmar_compra
from src.services.estoque_service import listar_posicao_estoque
from src.services.financeiro_service import (
    listar_baixas_titulo,
    listar_extrato_baixas,
    listar_titulos,
    obter_resumo_fluxo_caixa,
    registrar_baixa,
)
from src.services.operacional_service import (
    avancar_status_os,
    listar_ordens_servico,
    registrar_repasse_dua,
)
from src.services.vendas_service import contratar_venda, criar_orcamento, criar_ou_atualizar_vaga


@pytest.fixture(autouse=True)
def _restaurar_relogio():
    yield
    reset_clock_provider()


def _inserir_usuario(conn, *, perfil: str = "ADMIN") -> dict:
    email = f"fluxo.{perfil.lower()}.{uuid4().hex[:8]}@ufape.edu.br"
    return conn.execute(
        """
        INSERT INTO usuarios (email, nome, perfil, ativo)
        VALUES (%s, %s, %s, TRUE)
        RETURNING id, email, nome, perfil, ativo
        """,
        (email, f"Usuário Fluxo {perfil}", perfil),
    ).fetchone()


def _hoje_recife_banco(conn) -> date:
    row = conn.execute("SELECT (NOW() AT TIME ZONE 'America/Recife')::date AS hoje").fetchone()
    return row["hoje"]


def _gerar_cpf_valido(semente: int) -> str:
    base = f"{semente:09d}"[-9:]
    if len(set(base)) == 1:
        base = "123456789"
    soma1 = sum(int(d) * p for d, p in zip(base, range(10, 1, -1), strict=True))
    dv1 = 0 if soma1 % 11 < 2 else 11 - (soma1 % 11)
    soma2 = sum(int(d) * p for d, p in zip(base + str(dv1), range(11, 1, -1), strict=True))
    dv2 = 0 if soma2 % 11 < 2 else 11 - (soma2 % 11)
    return f"{base}{dv1}{dv2}"


def test_fluxo_caixa_compra_parcial_venda_com_sinal_e_dua_repassada(db_conn):
    hoje_db = _hoje_recife_banco(db_conn)
    d_compra = hoje_db - timedelta(days=2)
    d_venda = hoje_db - timedelta(days=1)
    d_repasse = hoje_db
    d_venc_futuro = hoje_db + timedelta(days=10)

    t_compra = datetime.combine(d_compra, time(9, 0, 0), tzinfo=TZ_RECIFE)
    t_baixa_compra = datetime.combine(d_compra, time(14, 0, 0), tzinfo=TZ_RECIFE)
    t_venda = datetime.combine(d_venda, time(10, 0, 0), tzinfo=TZ_RECIFE)
    t_sinal = datetime.combine(d_venda, time(15, 30, 0), tzinfo=TZ_RECIFE)
    t_repasse = datetime.combine(d_repasse, time(11, 0, 0), tzinfo=TZ_RECIFE)

    set_clock_provider(lambda: t_repasse)

    admin = _inserir_usuario(db_conn, perfil="ADMIN")

    fornecedor_id = criar_fornecedor(
        nome_fantasia=f"Distribuidora Recife {uuid4().hex[:6]}",
        usuario_id=admin["id"],
        conn=db_conn,
    )
    insumo_id = criar_insumo(
        nome=f"Capa Processo Fluxo {uuid4().hex[:6]}",
        categoria="Papelaria",
        unidade_medida="un",
        localizacao="Armário 1 - Prateleira A",
        estoque_minimo=Decimal("38.00"),
        usuario_id=admin["id"],
        conn=db_conn,
    )
    cliente_id = criar_cliente(
        tipo_pessoa="PF",
        cpf_cnpj=_gerar_cpf_valido(765432109),
        nome_razao_social="Carlos Eduardo Recife",
        telefone="81999887766",
        email="carlos.recife@exemplo.com",
        usuario_id=admin["id"],
        conn=db_conn,
    )
    veiculo_id = criar_veiculo(
        chassi=f"9BWZZZ377{uuid4().hex[:8].upper()}",
        marca_modelo="Toyota Corolla XEi",
        placa="PEK1A23",
        ano_modelo=2025,
        cor="Prata",
        usuario_id=admin["id"],
        conn=db_conn,
    )
    servico_id = criar_servico(
        nome=f"Transferência Fluxo {uuid4().hex[:6]}",
        descricao="Serviço completo Detran-PE",
        valor_honorario_padrao=Decimal("300.00"),
        valor_taxa_detran_estimada=Decimal("180.00"),
        sla_dias_corridos=5,
        exige_vistoria=False,
        usuario_id=admin["id"],
        conn=db_conn,
    )
    definir_materiais_servico(
        servico_id=servico_id,
        materiais=[{"insumo_id": insumo_id, "quantidade_padrao": Decimal("5.00")}],
        usuario_id=admin["id"],
        conn=db_conn,
    )
    vaga_id = criar_ou_atualizar_vaga(
        data_atendimento=hoje_db,
        turno=TurnoAgenda.MANHA,
        capacidade_maxima=4,
        usuario_id=admin["id"],
        conn=db_conn,
    )

    # 1) Compra de R$ 400,00 (40 x R$ 10,00) com baixa parcial de R$ 150,00 (saldo R$ 250,00)
    compra_id = registrar_e_confirmar_compra(
        compra_avulsa=False,
        fornecedor_id=fornecedor_id,
        numero_documento="NF-4001",
        pago_a_vista=False,
        data_vencimento=d_venc_futuro,
        itens=[
            {
                "insumo_id": insumo_id,
                "quantidade": Decimal("40.00"),
                "custo_unitario": Decimal("10.0000"),
            }
        ],
        usuario_id=admin["id"],
        ocorrido_em=t_compra,
        conn=db_conn,
    )
    titulos_compra = listar_titulos(
        origem_tipo=OrigemTitulo.COMPRA,
        origem_id=compra_id,
        conn=db_conn,
    )
    assert len(titulos_compra) == 1
    titulo_compra_id = titulos_compra[0]["id"]
    baixa_compra_id = registrar_baixa(
        titulo_id=titulo_compra_id,
        valor_pago=Decimal("150.00"),
        forma_pagamento=FormaPagamento.TRANSFERENCIA,
        usuario_id=admin["id"],
        ocorrido_em=t_baixa_compra,
        observacao="Parcela inicial fornecedor",
        conn=db_conn,
    )

    # 2) Venda com desconto (honorário líquido R$ 250,00 + DUA estimada R$ 180,00)
    venda_id = criar_orcamento(
        cliente_id=cliente_id,
        papel_cliente=PapelCliente.COMPRADOR,
        veiculo_id=veiculo_id,
        servico_id=servico_id,
        agenda_vaga_id=vaga_id,
        valor_honorarios=Decimal("300.00"),
        valor_taxas_detran=Decimal("180.00"),
        valor_desconto=Decimal("50.00"),
        data_vencimento_recebimento=d_venc_futuro,
        usuario_id=admin["id"],
        ocorrido_em=t_venda,
        conn=db_conn,
    )
    os_id = contratar_venda(
        venda_id=venda_id,
        usuario_id=admin["id"],
        ocorrido_em=t_venda,
        conn=db_conn,
    )

    titulos_venda = listar_titulos(
        origem_tipo=OrigemTitulo.VENDA,
        origem_id=venda_id,
        conn=db_conn,
    )
    titulo_hon = next(t for t in titulos_venda if t["natureza"] == NaturezaTitulo.HONORARIO_SERVICO)
    titulo_dua_in = next(
        t for t in titulos_venda if t["natureza"] == NaturezaTitulo.REPASSE_DUA_ENTRADA
    )

    # Sinal recebido nos honorários (R$ 100,00 de R$ 250,00) + entrada integral DUA (R$ 180,00)
    baixa_hon_id = registrar_baixa(
        titulo_id=titulo_hon["id"],
        valor_pago=Decimal("100.00"),
        forma_pagamento=FormaPagamento.PIX,
        usuario_id=admin["id"],
        ocorrido_em=t_sinal,
        observacao="Sinal inicial honorários",
        conn=db_conn,
    )
    baixa_dua_in_id = registrar_baixa(
        titulo_id=titulo_dua_in["id"],
        valor_pago=Decimal("180.00"),
        forma_pagamento=FormaPagamento.PIX,
        usuario_id=admin["id"],
        ocorrido_em=t_sinal,
        observacao="Reembolso prévio DUA pelo cliente",
        conn=db_conn,
    )

    # 3) Avança OS (baixa 5 un -> saldo 35 <= mínimo 38 = crítico) e repassa DUA R$ 195,00
    avancar_status_os(
        os_id=os_id,
        novo_status=StatusOrdemServico.AGUARDANDO_DUA,
        usuario_id=admin["id"],
        ocorrido_em=t_repasse,
        conn=db_conn,
    )
    titulo_dua_out_id = registrar_repasse_dua(
        os_id=os_id,
        valor_dua_real=Decimal("195.00"),
        forma_pagamento=FormaPagamento.BOLETO,
        usuario_id=admin["id"],
        ocorrido_em=t_repasse,
        conn=db_conn,
    )
    baixas_dua_out = listar_baixas_titulo(titulo_dua_out_id, conn=db_conn)
    assert len(baixas_dua_out) == 1
    baixa_dua_out_id = baixas_dua_out[0]["id"]

    resumo = obter_resumo_fluxo_caixa(d_compra, d_repasse, conn=db_conn)

    # Honorários separados de repasses DUA e compras de insumos
    assert resumo["honorarios_recebidos"] == Decimal("100.00")
    assert resumo["honorarios_a_receber"] == Decimal("150.00")
    assert resumo["repasse_dua_entradas"] == Decimal("180.00")
    assert resumo["repasse_dua_saidas"] == Decimal("195.00")
    assert resumo["variacao_dua_realizada"] == Decimal("-15.00")
    assert resumo["repasse_dua_a_receber"] == Decimal("0.00")
    assert resumo["repasse_dua_a_pagar"] == Decimal("0.00")
    assert resumo["compras_insumos_pagas"] == Decimal("150.00")
    assert resumo["compras_insumos_a_pagar"] == Decimal("250.00")

    # Saldo realizado = soma baixas receita - soma baixas despesa
    assert resumo["total_receitas_realizadas"] == Decimal("280.00")
    assert resumo["total_despesas_realizadas"] == Decimal("345.00")
    assert resumo["saldo_realizado"] == Decimal("-65.00")

    # Saldo projetado = saldo realizado + total a receber - total a pagar
    assert resumo["total_a_receber"] == Decimal("150.00")
    assert resumo["total_a_pagar"] == Decimal("250.00")
    assert resumo["saldo_projetado"] == Decimal("-165.00")
    assert resumo["qtd_titulos_abertos_receber"] == 1
    assert resumo["qtd_titulos_abertos_pagar"] == 1

    # Extrato cronológico no período reconcilia exatamente com receitas e despesas realizadas
    extrato = listar_extrato_baixas(d_compra, d_repasse, conn=db_conn)
    assert [b["id"] for b in extrato] == [
        baixa_compra_id,
        baixa_hon_id,
        baixa_dua_in_id,
        baixa_dua_out_id,
    ]
    soma_receitas_extrato = sum(
        (b["valor_pago"] for b in extrato if b["tipo"] == TipoTitulo.RECEITA),
        Decimal("0.00"),
    )
    soma_despesas_extrato = sum(
        (b["valor_pago"] for b in extrato if b["tipo"] == TipoTitulo.DESPESA),
        Decimal("0.00"),
    )
    assert soma_receitas_extrato == resumo["total_receitas_realizadas"]
    assert soma_despesas_extrato == resumo["total_despesas_realizadas"]
    assert soma_receitas_extrato - soma_despesas_extrato == resumo["saldo_realizado"]

    # Consistência com painel operacional e estoque crítico
    criticos = listar_posicao_estoque(apenas_criticos=True, conn=db_conn)
    assert any(
        item["id"] == insumo_id and item["saldo_atual"] == Decimal("35.00") for item in criticos
    )
    ordens = listar_ordens_servico(conn=db_conn)
    assert any(
        o["id"] == os_id
        and o["status_atual"] == StatusOrdemServico.AGUARDANDO_DUA
        and o["dua_repassada"] is True
        for o in ordens
    )


def test_fluxo_caixa_preserva_atraso_com_baixa_parcial_e_respeita_subperiodo(db_conn):
    hoje_db = _hoje_recife_banco(db_conn)
    ontem_db = hoje_db - timedelta(days=1)
    anteontem_db = hoje_db - timedelta(days=2)

    t_anteontem = datetime.combine(anteontem_db, time(10, 0, 0), tzinfo=TZ_RECIFE)
    t_ontem = datetime.combine(ontem_db, time(16, 0, 0), tzinfo=TZ_RECIFE)
    t_hoje = datetime.combine(hoje_db, time(12, 0, 0), tzinfo=TZ_RECIFE)
    set_clock_provider(lambda: t_hoje)

    admin = _inserir_usuario(db_conn, perfil="ADMIN")
    cliente_id = criar_cliente(
        tipo_pessoa="PF",
        cpf_cnpj=_gerar_cpf_valido(876543210),
        nome_razao_social="Maria Atraso Parcial",
        telefone="81988776655",
        usuario_id=admin["id"],
        conn=db_conn,
    )
    veiculo_id = criar_veiculo(
        chassi=f"9BD358A1N{uuid4().hex[:8].upper()}",
        marca_modelo="Fiat Pulse",
        placa=None,
        ano_modelo=2026,
        usuario_id=admin["id"],
        conn=db_conn,
    )
    servico_id = criar_servico(
        nome=f"Emplacamento Atraso {uuid4().hex[:6]}",
        valor_honorario_padrao=Decimal("220.00"),
        valor_taxa_detran_estimada=Decimal("0.00"),
        sla_dias_corridos=1,
        exige_vistoria=False,
        usuario_id=admin["id"],
        conn=db_conn,
    )

    venda_id = criar_orcamento(
        cliente_id=cliente_id,
        papel_cliente=PapelCliente.PROPRIETARIO,
        veiculo_id=veiculo_id,
        servico_id=servico_id,
        valor_honorarios=Decimal("220.00"),
        valor_taxas_detran=Decimal("0.00"),
        valor_desconto=Decimal("0.00"),
        data_vencimento_recebimento=ontem_db,
        usuario_id=admin["id"],
        ocorrido_em=t_anteontem,
        conn=db_conn,
    )
    os_id = contratar_venda(
        venda_id=venda_id,
        usuario_id=admin["id"],
        ocorrido_em=t_anteontem,
        conn=db_conn,
    )

    titulos_venda = listar_titulos(
        origem_tipo=OrigemTitulo.VENDA,
        origem_id=venda_id,
        conn=db_conn,
    )
    assert len(titulos_venda) == 1
    titulo_id = titulos_venda[0]["id"]

    # Pagamento parcial ontem antes do vencimento virar atraso hoje
    registrar_baixa(
        titulo_id=titulo_id,
        valor_pago=Decimal("90.00"),
        forma_pagamento=FormaPagamento.DINHEIRO,
        usuario_id=admin["id"],
        ocorrido_em=t_ontem,
        observacao="Sinal parcial",
        conn=db_conn,
    )

    atrasados = listar_titulos(tipo=TipoTitulo.RECEITA, apenas_atrasados=True, conn=db_conn)
    alvo = next(t for t in atrasados if t["id"] == titulo_id)
    assert alvo["situacao"] == SituacaoTitulo.ABERTO
    assert alvo["total_pago"] == Decimal("90.00")
    assert alvo["saldo_aberto"] == Decimal("130.00")
    assert alvo["em_atraso"] is True

    # Subperíodo de hoje não inclui baixa de ontem no realizado, mas mantém aberto no projetado
    resumo_hoje = obter_resumo_fluxo_caixa(hoje_db, hoje_db, conn=db_conn)
    assert resumo_hoje["honorarios_recebidos"] == Decimal("0.00")
    assert resumo_hoje["saldo_realizado"] == Decimal("0.00")
    assert resumo_hoje["honorarios_a_receber"] == Decimal("130.00")
    assert resumo_hoje["a_receber_em_atraso"] == Decimal("130.00")
    assert resumo_hoje["qtd_titulos_atrasados_receber"] == 1
    assert resumo_hoje["saldo_projetado"] == Decimal("130.00")

    # OS aberta anteontem com SLA=1 dia venceu ontem -> aparece como SLA atrasado
    os_atrasadas = listar_ordens_servico(apenas_sla_atrasado=True, conn=db_conn)
    assert any(o["id"] == os_id and o["sla_atrasado"] is True for o in os_atrasadas)
