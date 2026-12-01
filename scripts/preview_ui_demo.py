from __future__ import annotations

import runpy
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import streamlit as st

from src.core.clock import agora
from src.domain.enums import (
    FormaPagamento,
    MotivoPendenciaOS,
    NaturezaTitulo,
    OrigemTitulo,
    SituacaoTitulo,
    StatusCompra,
    StatusOrdemServico,
    StatusVenda,
    TipoMovimentacaoEstoque,
    TipoTitulo,
)
from src.services import (
    cadastros_service,
    compras_service,
    estoque_service,
    financeiro_service,
    operacional_service,
    vendas_service,
)
from src.ui.components import esc, render_cabecalho_pagina, render_pill_html
from src.ui.styles import aplicar_tema_enterprise

_PAGES_DIR = Path(__file__).resolve().parents[1] / "src" / "ui" / "pages"
_ESTADO_DEMO: dict[str, Any] = {}


def _executar_pagina(arquivo: str) -> None:
    runpy.run_path(str(_PAGES_DIR / arquivo), run_name="__main__")


def _pg_visao_geral() -> None:
    _executar_pagina("01_visao_geral.py")


def _pg_cadastros() -> None:
    _executar_pagina("02_cadastros.py")


def _pg_compras() -> None:
    _executar_pagina("03_compras.py")


def _pg_estoque() -> None:
    _executar_pagina("04_estoque.py")


def _pg_vendas_agenda() -> None:
    _executar_pagina("05_vendas_agenda.py")


def _pg_operacional() -> None:
    _executar_pagina("06_operacional_detran.py")


def _pg_financeiro() -> None:
    _executar_pagina("07_financeiro.py")


def _inicializar_dados_demo() -> dict[str, Any]:
    if _ESTADO_DEMO:
        return _ESTADO_DEMO

    agora_dt = agora()
    hoje = agora_dt.date()
    ontem = hoje - timedelta(days=1)
    amanha = hoje + timedelta(days=1)
    em_dois_dias = hoje + timedelta(days=2)
    inicio_semana = hoje - timedelta(days=hoje.weekday())

    uid_admin = UUID("00000000-0000-0000-0000-000000000001")
    uid_op = UUID("00000000-0000-0000-0000-000000000002")

    c1_id, c2_id, c3_id = uuid4(), uuid4(), uuid4()
    v1_id, v2_id, v3_id = uuid4(), uuid4(), uuid4()
    i1_id, i2_id, i3_id = uuid4(), uuid4(), uuid4()
    f1_id, f2_id = uuid4(), uuid4()
    s1_id, s2_id, s3_id = uuid4(), uuid4(), uuid4()
    os1_id, os2_id, os3_id = uuid4(), uuid4(), uuid4()
    vd1_id, vd2_id, vd3_id = uuid4(), uuid4(), uuid4()
    cp1_id, cp2_id = uuid4(), uuid4()
    t1_id, t2_id, t3_id, t4_id, t5_id = uuid4(), uuid4(), uuid4(), uuid4(), uuid4()

    clientes = [
        {
            "id": c1_id,
            "tipo_pessoa": "PF",
            "cpf_cnpj": "52998224725",
            "nome_razao_social": "Mariana Cavalcanti Albuquerque",
            "telefone": "(81) 99812-4410",
            "email": "mariana.albuquerque@exemplo.com.br",
            "cnh": "04829173650",
            "ativo": True,
            "atualizado_em": agora_dt - timedelta(hours=3),
        },
        {
            "id": c2_id,
            "tipo_pessoa": "PJ",
            "cpf_cnpj": "11222333000181",
            "nome_razao_social": "TransRecife Logística e Frota Ltda",
            "telefone": "(81) 3423-8800",
            "email": "frota@transrecife.com.br",
            "cnh": None,
            "ativo": True,
            "atualizado_em": agora_dt - timedelta(days=1),
        },
        {
            "id": c3_id,
            "tipo_pessoa": "PF",
            "cpf_cnpj": "11144477735",
            "nome_razao_social": "Eduardo Henrique Bezerra",
            "telefone": "(81) 99640-1190",
            "email": "eduardo.bezerra@exemplo.com.br",
            "cnh": "07192837461",
            "ativo": True,
            "atualizado_em": agora_dt - timedelta(days=2),
        },
    ]

    veiculos = [
        {
            "id": v1_id,
            "chassi": "9BWZZZ377VT004251",
            "placa": "PEQ1A23",
            "renavam": "01234567890",
            "marca_modelo": "VW Polo Comfortline 200 TSI",
            "ano_modelo": 2025,
            "cor": "Branco Cristal",
            "ativo": True,
            "atualizado_em": agora_dt - timedelta(hours=4),
        },
        {
            "id": v2_id,
            "chassi": "9BD358A1NPY000777",
            "placa": None,
            "renavam": None,
            "marca_modelo": "Toyota Hilux SRX 2.8 4x4 (0 km)",
            "ano_modelo": 2026,
            "cor": "Prata Metálico",
            "ativo": True,
            "atualizado_em": agora_dt - timedelta(hours=8),
        },
        {
            "id": v3_id,
            "chassi": "9BHBG51CAJP000333",
            "placa": "PEX8F90",
            "renavam": "09876543211",
            "marca_modelo": "Hyundai Creta Platinum 1.0 TGDI",
            "ano_modelo": 2024,
            "cor": "Cinza Silk",
            "ativo": True,
            "atualizado_em": agora_dt - timedelta(days=1),
        },
    ]

    insumos = [
        {
            "id": i1_id,
            "nome": "Pasta Processo Plastificada Detran-PE",
            "categoria": "Expediente",
            "unidade_medida": "un",
            "localizacao": "Armário A1 · Prateleira 2",
            "saldo_atual": Decimal("14.00"),
            "estoque_minimo": Decimal("25.00"),
            "custo_medio_atual": Decimal("3.2000"),
            "ativo": True,
            "estoque_critico": True,
            "valor_estoque": Decimal("44.80"),
            "atualizado_em": agora_dt - timedelta(hours=2),
        },
        {
            "id": i2_id,
            "nome": "Envelope Segurança Documental A4",
            "categoria": "Papelaria",
            "unidade_medida": "un",
            "localizacao": "Armário A1 · Prateleira 3",
            "saldo_atual": Decimal("180.00"),
            "estoque_minimo": Decimal("50.00"),
            "custo_medio_atual": Decimal("1.1500"),
            "ativo": True,
            "estoque_critico": False,
            "valor_estoque": Decimal("207.00"),
            "atualizado_em": agora_dt - timedelta(days=1),
        },
        {
            "id": i3_id,
            "nome": "Cartucho Toner Laser Corporativo",
            "categoria": "Informática",
            "unidade_medida": "un",
            "localizacao": "Armário B2 · Gaveta 1",
            "saldo_atual": Decimal("1.00"),
            "estoque_minimo": Decimal("2.00"),
            "custo_medio_atual": Decimal("145.0000"),
            "ativo": True,
            "estoque_critico": True,
            "valor_estoque": Decimal("145.00"),
            "atualizado_em": agora_dt - timedelta(days=3),
        },
    ]

    fornecedores = [
        {
            "id": f1_id,
            "nome_fantasia": "Atacadão Papelaria Boa Vista",
            "cnpj_cpf": "11444777000161",
            "telefone": "(81) 3221-4500",
            "categoria": "Papelaria & Expediente",
            "ativo": True,
            "atualizado_em": agora_dt - timedelta(days=4),
        },
        {
            "id": f2_id,
            "nome_fantasia": "Recife Suprimentos de Impressão",
            "cnpj_cpf": "11222333000181",
            "telefone": "(81) 3038-1900",
            "categoria": "Informática",
            "ativo": True,
            "atualizado_em": agora_dt - timedelta(days=7),
        },
    ]

    servicos = [
        {
            "id": s1_id,
            "nome": "Transferência de Propriedade + Vistoria",
            "descricao": (
                "Transferência completa junto ao Detran-PE com acompanhamento de vistoria."
            ),
            "valor_honorario_padrao": Decimal("380.00"),
            "valor_taxa_detran_estimada": Decimal("248.60"),
            "sla_dias_corridos": 5,
            "exige_vistoria": True,
            "total_materiais": 2,
            "ativo": True,
        },
        {
            "id": s2_id,
            "nome": "1º Emplacamento / Registro 0 km",
            "descricao": "Emissão de CRLV-e inicial, guia DUA e estampagem Mercosul.",
            "valor_honorario_padrao": Decimal("450.00"),
            "valor_taxa_detran_estimada": Decimal("392.15"),
            "sla_dias_corridos": 4,
            "exige_vistoria": False,
            "total_materiais": 2,
            "ativo": True,
        },
        {
            "id": s3_id,
            "nome": " Segunda Via CRV / Baixa de Gravame".strip(),
            "descricao": "Regularização de alienação fiduciária e atualização cadastral.",
            "valor_honorario_padrao": Decimal("290.00"),
            "valor_taxa_detran_estimada": Decimal("189.40"),
            "sla_dias_corridos": 6,
            "exige_vistoria": True,
            "total_materiais": 1,
            "ativo": True,
        },
    ]

    vagas = []
    ocupacoes_demo = [
        (0, "MANHA", 6, 6),
        (0, "TARDE", 6, 4),
        (1, "MANHA", 6, 5),
        (1, "TARDE", 6, 2),
        (2, "MANHA", 6, 3),
        (2, "TARDE", 6, 1),
        (3, "MANHA", 6, 2),
        (3, "TARDE", 6, 0),
        (4, "MANHA", 5, 4),
        (4, "TARDE", 5, 2),
        (5, "MANHA", 4, 1),
    ]
    for offset, turno, cap, ocup in ocupacoes_demo:
        dt_vaga = inicio_semana + timedelta(days=offset)
        vagas.append(
            {
                "id": uuid4(),
                "data_atendimento": dt_vaga,
                "turno": turno,
                "capacidade_maxima": cap,
                "vagas_ocupadas": ocup,
                "vagas_livres": cap - ocup,
            }
        )

    ordens = [
        {
            "id": os1_id,
            "venda_id": vd1_id,
            "numero_protocolo_detran": None,
            "status_atual": StatusOrdemServico.AGUARDANDO_DUA.value,
            "motivo_pendencia": None,
            "valor_dua_real": None,
            "data_prazo_sla": ontem,
            "data_conclusao": None,
            "insumos_baixados": True,
            "dua_repassada": False,
            "responsavel_id": uid_op,
            "observacoes": "Vistoria aprovada na sede Olinda; aguardando compensação PIX da DUA.",
            "ocorrido_em": agora_dt - timedelta(days=3),
            "registrado_em": agora_dt - timedelta(days=3),
            "codigo_venda": 408,
            "papel_cliente": "COMPRADOR",
            "valor_honorarios": Decimal("380.00"),
            "valor_taxas_detran": Decimal("248.60"),
            "valor_desconto": Decimal("30.00"),
            "valor_total": Decimal("598.60"),
            "status_venda": "CONTRATADO",
            "cliente_id": c1_id,
            "cliente_nome": "Mariana Cavalcanti Albuquerque",
            "cliente_cpf_cnpj": "52998224725",
            "cliente_telefone": "(81) 99812-4410",
            "veiculo_id": v1_id,
            "veiculo_marca_modelo": "VW Polo Comfortline 200 TSI",
            "veiculo_placa": "PEQ1A23",
            "veiculo_chassi": "9BWZZZ377VT004251",
            "veiculo_renavam": "01234567890",
            "servico_id": s1_id,
            "servico_nome": "Transferência de Propriedade + Vistoria",
            "servico_sla_dias": 5,
            "servico_exige_vistoria": True,
            "agenda_data": hoje,
            "agenda_turno": "MANHA",
            "responsavel_nome": "Lucas Andrade (Operação)",
            "sla_atrasado": True,
            "ja_passou_por_vistoria": True,
        },
        {
            "id": os2_id,
            "venda_id": vd2_id,
            "numero_protocolo_detran": "PE-2026-084912",
            "status_atual": StatusOrdemServico.PENDENCIA_DETRAN.value,
            "motivo_pendencia": MotivoPendenciaOS.EXIGENCIA_DETRAN.value,
            "valor_dua_real": Decimal("392.15"),
            "data_prazo_sla": hoje,
            "data_conclusao": None,
            "insumos_baixados": True,
            "dua_repassada": True,
            "responsavel_id": uid_admin,
            "observacoes": "Detran solicitou reconhecimento complementar na procuração societária.",
            "ocorrido_em": agora_dt - timedelta(days=2),
            "registrado_em": agora_dt - timedelta(days=2),
            "codigo_venda": 409,
            "papel_cliente": "PROPRIETARIO",
            "valor_honorarios": Decimal("450.00"),
            "valor_taxas_detran": Decimal("392.15"),
            "valor_desconto": Decimal("0.00"),
            "valor_total": Decimal("842.15"),
            "status_venda": "CONTRATADO",
            "cliente_id": c2_id,
            "cliente_nome": "TransRecife Logística e Frota Ltda",
            "cliente_cpf_cnpj": "11222333000181",
            "cliente_telefone": "(81) 3423-8800",
            "veiculo_id": v2_id,
            "veiculo_marca_modelo": "Toyota Hilux SRX 2.8 4x4 (0 km)",
            "veiculo_placa": None,
            "veiculo_chassi": "9BD358A1NPY000777",
            "veiculo_renavam": None,
            "servico_id": s2_id,
            "servico_nome": "1º Emplacamento / Registro 0 km",
            "servico_sla_dias": 4,
            "servico_exige_vistoria": False,
            "agenda_data": hoje,
            "agenda_turno": "TARDE",
            "responsavel_nome": "Vítor Silvestre (Admin)",
            "sla_atrasado": False,
            "ja_passou_por_vistoria": False,
        },
        {
            "id": os3_id,
            "venda_id": uuid4(),
            "numero_protocolo_detran": "PE-2026-085104",
            "status_atual": StatusOrdemServico.PROTOCOLADO_DETRAN.value,
            "motivo_pendencia": None,
            "valor_dua_real": Decimal("189.40"),
            "data_prazo_sla": em_dois_dias,
            "data_conclusao": None,
            "insumos_baixados": True,
            "dua_repassada": True,
            "responsavel_id": uid_op,
            "observacoes": "Em conferência final na Ciretran Recife.",
            "ocorrido_em": agora_dt - timedelta(days=1),
            "registrado_em": agora_dt - timedelta(days=1),
            "codigo_venda": 410,
            "papel_cliente": "PROPRIETARIO",
            "valor_honorarios": Decimal("290.00"),
            "valor_taxas_detran": Decimal("189.40"),
            "valor_desconto": Decimal("0.00"),
            "valor_total": Decimal("479.40"),
            "status_venda": "CONTRATADO",
            "cliente_id": c3_id,
            "cliente_nome": "Eduardo Henrique Bezerra",
            "cliente_cpf_cnpj": "11144477735",
            "cliente_telefone": "(81) 99640-1190",
            "veiculo_id": v3_id,
            "veiculo_marca_modelo": "Hyundai Creta Platinum 1.0 TGDI",
            "veiculo_placa": "PEX8F90",
            "veiculo_chassi": "9BHBG51CAJP000333",
            "veiculo_renavam": "09876543211",
            "servico_id": s3_id,
            "servico_nome": "Segunda Via CRV / Baixa de Gravame",
            "servico_sla_dias": 6,
            "servico_exige_vistoria": True,
            "agenda_data": amanha,
            "agenda_turno": "MANHA",
            "responsavel_nome": "Lucas Andrade (Operação)",
            "sla_atrasado": False,
            "ja_passou_por_vistoria": True,
        },
    ]

    titulos = [
        {
            "id": t1_id,
            "tipo": TipoTitulo.RECEITA.value,
            "natureza": NaturezaTitulo.HONORARIO_SERVICO.value,
            "descricao": "Honorários — Transferência VW Polo (Venda #408)",
            "valor_original": Decimal("350.00"),
            "data_vencimento": ontem,
            "origem_tipo": OrigemTitulo.VENDA.value,
            "origem_id": vd1_id,
            "ocorrido_em": agora_dt - timedelta(days=3),
            "cancelado_em": None,
            "motivo_cancelamento": None,
            "total_pago": Decimal("150.00"),
            "saldo_aberto": Decimal("200.00"),
            "situacao": SituacaoTitulo.ABERTO.value,
            "em_atraso": True,
        },
        {
            "id": t2_id,
            "tipo": TipoTitulo.RECEITA.value,
            "natureza": NaturezaTitulo.REPASSE_DUA_ENTRADA.value,
            "descricao": "Provisão Guia DUA — Hilux 0 km (Venda #409)",
            "valor_original": Decimal("392.15"),
            "data_vencimento": hoje,
            "origem_tipo": OrigemTitulo.VENDA.value,
            "origem_id": vd2_id,
            "ocorrido_em": agora_dt - timedelta(days=2),
            "cancelado_em": None,
            "motivo_cancelamento": None,
            "total_pago": Decimal("0.00"),
            "saldo_aberto": Decimal("392.15"),
            "situacao": SituacaoTitulo.ABERTO.value,
            "em_atraso": False,
        },
        {
            "id": t3_id,
            "tipo": TipoTitulo.RECEITA.value,
            "natureza": NaturezaTitulo.HONORARIO_SERVICO.value,
            "descricao": "Honorários — 1º Emplacamento Hilux (Venda #409)",
            "valor_original": Decimal("450.00"),
            "data_vencimento": ontem,
            "origem_tipo": OrigemTitulo.VENDA.value,
            "origem_id": vd2_id,
            "ocorrido_em": agora_dt - timedelta(days=2),
            "cancelado_em": None,
            "motivo_cancelamento": None,
            "total_pago": Decimal("450.00"),
            "saldo_aberto": Decimal("0.00"),
            "situacao": SituacaoTitulo.PAGO.value,
            "em_atraso": False,
        },
        {
            "id": t4_id,
            "tipo": TipoTitulo.DESPESA.value,
            "natureza": NaturezaTitulo.COMPRA_INSUMO.value,
            "descricao": "NF-2841 — Atacadão Papelaria Boa Vista",
            "valor_original": Decimal("310.00"),
            "data_vencimento": hoje,
            "origem_tipo": OrigemTitulo.COMPRA.value,
            "origem_id": cp1_id,
            "ocorrido_em": agora_dt - timedelta(days=4),
            "cancelado_em": None,
            "motivo_cancelamento": None,
            "total_pago": Decimal("0.00"),
            "saldo_aberto": Decimal("310.00"),
            "situacao": SituacaoTitulo.ABERTO.value,
            "em_atraso": False,
        },
        {
            "id": t5_id,
            "tipo": TipoTitulo.DESPESA.value,
            "natureza": NaturezaTitulo.REPASSE_DUA_SAIDA.value,
            "descricao": "Liquidação DUA Detran-PE — Venda #409",
            "valor_original": Decimal("392.15"),
            "data_vencimento": ontem,
            "origem_tipo": OrigemTitulo.ORDEM_SERVICO.value,
            "origem_id": os2_id,
            "ocorrido_em": agora_dt - timedelta(days=1),
            "cancelado_em": None,
            "motivo_cancelamento": None,
            "total_pago": Decimal("392.15"),
            "saldo_aberto": Decimal("0.00"),
            "situacao": SituacaoTitulo.PAGO.value,
            "em_atraso": False,
        },
    ]

    vendas = [
        {
            "id": vd3_id,
            "codigo_venda": 411,
            "cliente_id": c3_id,
            "papel_cliente": "PROPRIETARIO",
            "veiculo_id": v3_id,
            "servico_id": s1_id,
            "agenda_vaga_id": vagas[4]["id"],
            "valor_honorarios": Decimal("380.00"),
            "valor_taxas_detran": Decimal("248.60"),
            "valor_desconto": Decimal("20.00"),
            "valor_total": Decimal("608.60"),
            "valor_honorarios_liquido": Decimal("360.00"),
            "data_vencimento_recebimento": amanha,
            "status_venda": StatusVenda.ORCAMENTO.value,
            "motivo_cancelamento": None,
            "usuario_nome": "Lucas Andrade (Operação)",
            "ocorrido_em": agora_dt - timedelta(hours=2),
            "contratado_em": None,
            "cancelado_em": None,
            "cancelado_por_nome": None,
            "cliente_nome": "Eduardo Henrique Bezerra",
            "cliente_cpf_cnpj": "11144477735",
            "cliente_telefone": "(81) 99640-1190",
            "veiculo_marca_modelo": "Hyundai Creta Platinum 1.0 TGDI",
            "veiculo_placa": "PEX8F90",
            "veiculo_chassi": "9BHBG51CAJP000333",
            "veiculo_renavam": "09876543211",
            "servico_nome": "Transferência de Propriedade + Vistoria",
            "servico_sla_dias": 5,
            "servico_exige_vistoria": True,
            "agenda_data": vagas[4]["data_atendimento"],
            "agenda_turno": "MANHA",
            "os_id": None,
            "os_status_atual": None,
            "os_data_prazo_sla": None,
            "os_numero_protocolo_detran": None,
            "os_dua_repassada": None,
            "os_valor_dua_real": None,
            "total_baixas_vinculadas": Decimal("0.00"),
            "titulos": [],
        },
        {
            "id": vd1_id,
            "codigo_venda": 408,
            "cliente_id": c1_id,
            "papel_cliente": "COMPRADOR",
            "veiculo_id": v1_id,
            "servico_id": s1_id,
            "agenda_vaga_id": vagas[0]["id"],
            "valor_honorarios": Decimal("380.00"),
            "valor_taxas_detran": Decimal("248.60"),
            "valor_desconto": Decimal("30.00"),
            "valor_total": Decimal("598.60"),
            "valor_honorarios_liquido": Decimal("350.00"),
            "data_vencimento_recebimento": ontem,
            "status_venda": StatusVenda.CONTRATADO.value,
            "motivo_cancelamento": None,
            "usuario_nome": "Lucas Andrade (Operação)",
            "ocorrido_em": agora_dt - timedelta(days=3),
            "contratado_em": agora_dt - timedelta(days=3),
            "cancelado_em": None,
            "cancelado_por_nome": None,
            "cliente_nome": "Mariana Cavalcanti Albuquerque",
            "cliente_cpf_cnpj": "52998224725",
            "cliente_telefone": "(81) 99812-4410",
            "veiculo_marca_modelo": "VW Polo Comfortline 200 TSI",
            "veiculo_placa": "PEQ1A23",
            "veiculo_chassi": "9BWZZZ377VT004251",
            "veiculo_renavam": "01234567890",
            "servico_nome": "Transferência de Propriedade + Vistoria",
            "servico_sla_dias": 5,
            "servico_exige_vistoria": True,
            "agenda_data": hoje,
            "agenda_turno": "MANHA",
            "os_id": os1_id,
            "os_status_atual": StatusOrdemServico.AGUARDANDO_DUA.value,
            "os_data_prazo_sla": ontem,
            "os_numero_protocolo_detran": None,
            "os_dua_repassada": False,
            "os_valor_dua_real": None,
            "total_baixas_vinculadas": Decimal("150.00"),
            "titulos": [titulos[0]],
        },
    ]

    compras = [
        {
            "id": cp1_id,
            "fornecedor_id": f1_id,
            "fornecedor_nome": "Atacadão Papelaria Boa Vista",
            "compra_avulsa": False,
            "local_compra_avulsa": None,
            "numero_documento": "NF-2841",
            "pago_a_vista": False,
            "forma_pagamento": None,
            "data_vencimento": hoje,
            "valor_total": Decimal("310.00"),
            "status": StatusCompra.CONFIRMADA.value,
            "observacao": "Reposição mensal de pastas e envelopes timbrados.",
            "usuario_nome": "Vítor Silvestre (Admin)",
            "ocorrido_em": agora_dt - timedelta(days=4),
            "titulo_situacao": "ABERTO",
            "total_pago": Decimal("0.00"),
            "itens": [
                {
                    "insumo_nome": "Envelope Segurança Documental A4",
                    "localizacao": "Armário A1 · Prateleira 3",
                    "unidade_medida": "un",
                    "quantidade": Decimal("200.00"),
                    "custo_unitario": Decimal("1.1500"),
                    "subtotal": Decimal("230.00"),
                },
                {
                    "insumo_nome": "Pasta Processo Plastificada Detran-PE",
                    "localizacao": "Armário A1 · Prateleira 2",
                    "unidade_medida": "un",
                    "quantidade": Decimal("25.00"),
                    "custo_unitario": Decimal("3.2000"),
                    "subtotal": Decimal("80.00"),
                },
            ],
        },
        {
            "id": cp2_id,
            "fornecedor_id": None,
            "fornecedor_nome": None,
            "compra_avulsa": True,
            "local_compra_avulsa": "Kalunga Shopping Recife",
            "numero_documento": "CF-9910",
            "pago_a_vista": True,
            "forma_pagamento": FormaPagamento.PIX.value,
            "data_vencimento": hoje,
            "valor_total": Decimal("145.00"),
            "status": StatusCompra.ABERTA.value,
            "observacao": "Compra emergencial aguardando conferência no almoxarifado.",
            "usuario_nome": "Lucas Andrade (Operação)",
            "ocorrido_em": agora_dt - timedelta(hours=5),
            "titulo_situacao": None,
            "total_pago": Decimal("0.00"),
            "itens": [
                {
                    "insumo_nome": "Cartucho Toner Laser Corporativo",
                    "localizacao": "Armário B2 · Gaveta 1",
                    "unidade_medida": "un",
                    "quantidade": Decimal("1.00"),
                    "custo_unitario": Decimal("145.0000"),
                    "subtotal": Decimal("145.00"),
                }
            ],
        },
    ]

    materiais_kit = [
        {
            "id": uuid4(),
            "servico_id": s1_id,
            "insumo_id": i1_id,
            "insumo_nome": "Pasta Processo Plastificada Detran-PE",
            "unidade_medida": "un",
            "insumo_ativo": True,
            "quantidade_padrao": Decimal("1.00"),
        },
        {
            "id": uuid4(),
            "servico_id": s1_id,
            "insumo_id": i2_id,
            "insumo_nome": "Envelope Segurança Documental A4",
            "unidade_medida": "un",
            "insumo_ativo": True,
            "quantidade_padrao": Decimal("2.00"),
        },
    ]

    extrato_estoque = [
        {
            "seq": 104,
            "insumo_id": i1_id,
            "insumo_nome": "Pasta Processo Plastificada Detran-PE",
            "unidade_medida": "un",
            "tipo": TipoMovimentacaoEstoque.SAIDA_OPERACIONAL.value,
            "quantidade": Decimal("1.00"),
            "custo_unitario_momento": Decimal("3.2000"),
            "saldo_anterior": Decimal("15.00"),
            "saldo_posterior": Decimal("14.00"),
            "origem_tipo": "ORDEM_SERVICO",
            "motivo": "Baixa automática — Venda #408",
            "usuario_nome": "Lucas Andrade (Operação)",
            "ocorrido_em": agora_dt - timedelta(days=2),
        },
        {
            "seq": 103,
            "insumo_id": i2_id,
            "insumo_nome": "Envelope Segurança Documental A4",
            "unidade_medida": "un",
            "tipo": TipoMovimentacaoEstoque.ENTRADA_COMPRA.value,
            "quantidade": Decimal("200.00"),
            "custo_unitario_momento": Decimal("1.1500"),
            "saldo_anterior": Decimal("0.00"),
            "saldo_posterior": Decimal("200.00"),
            "origem_tipo": "COMPRA",
            "motivo": "Entrada NF-2841",
            "usuario_nome": "Vítor Silvestre (Admin)",
            "ocorrido_em": agora_dt - timedelta(days=4),
        },
    ]

    baixas_por_titulo = {
        str(t1_id): [
            {
                "seq": 1,
                "valor_pago": Decimal("150.00"),
                "forma_pagamento": FormaPagamento.PIX.value,
                "observacao": "Sinal de 40% na abertura do processo",
                "usuario_nome": "Lucas Andrade (Operação)",
                "ocorrido_em": agora_dt - timedelta(days=3),
            }
        ],
        str(t3_id): [
            {
                "seq": 2,
                "valor_pago": Decimal("450.00"),
                "forma_pagamento": FormaPagamento.TRANSFERENCIA.value,
                "observacao": "TED corporativa TransRecife",
                "usuario_nome": "Vítor Silvestre (Admin)",
                "ocorrido_em": agora_dt - timedelta(days=2),
            }
        ],
        str(t5_id): [
            {
                "seq": 3,
                "valor_pago": Decimal("392.15"),
                "forma_pagamento": FormaPagamento.BOLETO.value,
                "observacao": "Guia DUA Detran-PE compensada",
                "usuario_nome": "Vítor Silvestre (Admin)",
                "ocorrido_em": agora_dt - timedelta(days=1),
            }
        ],
    }

    _ESTADO_DEMO.update(
        {
            "uid_admin": uid_admin,
            "uid_op": uid_op,
            "clientes": clientes,
            "veiculos": veiculos,
            "insumos": insumos,
            "fornecedores": fornecedores,
            "servicos": servicos,
            "materiais_kit": materiais_kit,
            "vagas": vagas,
            "ordens": ordens,
            "vendas": vendas,
            "compras": compras,
            "titulos": titulos,
            "extrato_estoque": extrato_estoque,
            "baixas_por_titulo": baixas_por_titulo,
        }
    )
    return _ESTADO_DEMO


def _instalar_mocks_demo(db: dict[str, Any]) -> None:
    agora_dt = agora()

    cadastros_service.listar_clientes = lambda apenas_ativos=True, busca=None: [
        c
        for c in db["clientes"]
        if (not apenas_ativos or c["ativo"])
        and (not busca or busca.lower() in c["nome_razao_social"].lower())
    ]
    cadastros_service.listar_veiculos = lambda apenas_ativos=True, busca=None: [
        v
        for v in db["veiculos"]
        if (not apenas_ativos or v["ativo"])
        and (
            not busca
            or busca.lower() in v["marca_modelo"].lower()
            or busca.lower() in (v["placa"] or "").lower()
        )
    ]
    cadastros_service.listar_insumos = lambda apenas_ativos=True, busca=None: [
        i
        for i in db["insumos"]
        if (not apenas_ativos or i["ativo"])
        and (not busca or busca.lower() in i["nome"].lower())
    ]
    cadastros_service.listar_fornecedores = lambda apenas_ativos=True, busca=None: [
        f
        for f in db["fornecedores"]
        if (not apenas_ativos or f["ativo"])
        and (not busca or busca.lower() in f["nome_fantasia"].lower())
    ]
    cadastros_service.listar_servicos = lambda apenas_ativos=True, busca=None: [
        s
        for s in db["servicos"]
        if (not apenas_ativos or s["ativo"])
        and (not busca or busca.lower() in s["nome"].lower())
    ]
    cadastros_service.listar_materiais_servico = lambda servico_id: list(db["materiais_kit"])

    estoque_service.listar_posicao_estoque = (
        lambda apenas_criticos=False, apenas_ativos=True, **kw: [
            i
            for i in db["insumos"]
            if (not apenas_ativos or i["ativo"])
            and (not apenas_criticos or i["estoque_critico"])
        ]
    )
    estoque_service.listar_extrato_estoque = lambda insumo_id=None: [
        m
        for m in db["extrato_estoque"]
        if insumo_id is None or str(m["insumo_id"]) == str(insumo_id)
    ]

    compras_service.listar_compras = lambda status=None, compra_avulsa=None: [
        c
        for c in db["compras"]
        if (status is None or c["status"] == status)
        and (compra_avulsa is None or c["compra_avulsa"] == compra_avulsa)
    ]
    compras_service.obter_compra = lambda compra_id: next(
        (c for c in db["compras"] if str(c["id"]) == str(compra_id)), db["compras"][0]
    )

    vendas_service.listar_vagas = (
        lambda data_inicio=None, data_fim=None, apenas_com_saldo=False: [
            v
            for v in db["vagas"]
            if (data_inicio is None or v["data_atendimento"] >= data_inicio)
            and (data_fim is None or v["data_atendimento"] <= data_fim)
            and (not apenas_com_saldo or v["vagas_livres"] > 0)
        ]
    )
    vendas_service.listar_vendas = lambda status_venda=None, busca=None: [
        v
        for v in db["vendas"]
        if (status_venda is None or v["status_venda"] == status_venda)
        and (
            not busca
            or busca.lower() in v["cliente_nome"].lower()
            or busca in str(v["codigo_venda"])
        )
    ]
    vendas_service.obter_venda = lambda venda_id: next(
        (v for v in db["vendas"] if str(v["id"]) == str(venda_id)), db["vendas"][0]
    )

    def _listar_os(
        status_atual: str | None = None,
        placa_busca: str | None = None,
        cliente_busca: str | None = None,
        apenas_sla_atrasado: bool = False,
    ) -> list[dict[str, Any]]:
        res = list(db["ordens"])
        if status_atual:
            res = [o for o in res if o["status_atual"] == status_atual]
        if placa_busca:
            termo = placa_busca.lower()
            res = [
                o
                for o in res
                if termo in (o.get("veiculo_placa") or "").lower()
                or termo in o["veiculo_chassi"].lower()
                or termo in (o.get("numero_protocolo_detran") or "").lower()
            ]
        if cliente_busca:
            termo = cliente_busca.lower()
            res = [o for o in res if termo in o["cliente_nome"].lower()]
        if apenas_sla_atrasado:
            res = [o for o in res if o.get("sla_atrasado")]
        return res

    def _obter_os(os_id: str) -> dict[str, Any]:
        alvo = next((o for o in db["ordens"] if str(o["id"]) == str(os_id)), db["ordens"][0])
        return {
            **alvo,
            "materiais_kit": list(db["materiais_kit"]),
            "historico": [
                {
                    "ocorrido_em": agora_dt - timedelta(days=3),
                    "status_anterior": None,
                    "status_novo": StatusOrdemServico.AGUARDANDO_DOCUMENTOS.value,
                    "motivo_pendencia": None,
                    "observacao": "OS aberta automaticamente na contratação da venda.",
                    "usuario_nome": "Lucas Andrade (Operação)",
                },
                {
                    "ocorrido_em": agora_dt - timedelta(days=2),
                    "status_anterior": StatusOrdemServico.AGUARDANDO_DOCUMENTOS.value,
                    "status_novo": StatusOrdemServico.EM_VISTORIA.value,
                    "motivo_pendencia": None,
                    "observacao": "Kit de materiais baixado e veículo encaminhado à vistoria.",
                    "usuario_nome": "Lucas Andrade (Operação)",
                },
                {
                    "ocorrido_em": agora_dt - timedelta(days=1),
                    "status_anterior": StatusOrdemServico.EM_VISTORIA.value,
                    "status_novo": alvo["status_atual"],
                    "motivo_pendencia": alvo.get("motivo_pendencia"),
                    "observacao": alvo.get("observacoes"),
                    "usuario_nome": alvo["responsavel_nome"],
                },
            ],
        }

    operacional_service.listar_ordens_servico = _listar_os
    operacional_service.obter_ordem_servico = _obter_os

    financeiro_service.listar_titulos = (
        lambda tipo=None, situacao=None, apenas_atrasados=False, natureza=None, **kw: [
            t
            for t in db["titulos"]
            if (tipo is None or t["tipo"] == tipo)
            and (situacao is None or t["situacao"] == situacao)
            and (not apenas_atrasados or t.get("em_atraso"))
            and (natureza is None or t["natureza"] == natureza)
        ]
    )
    financeiro_service.obter_titulo = lambda titulo_id: next(
        (t for t in db["titulos"] if str(t["id"]) == str(titulo_id)), db["titulos"][0]
    )
    financeiro_service.listar_baixas_titulo = lambda titulo_id: list(
        db["baixas_por_titulo"].get(str(titulo_id), [])
    )
    financeiro_service.obter_resumo_fluxo_caixa = lambda data_inicio, data_fim: {
        "data_inicio": data_inicio,
        "data_fim": data_fim,
        "honorarios_recebidos": Decimal("600.00"),
        "repasse_dua_entradas": Decimal("392.15"),
        "repasse_dua_saidas": Decimal("392.15"),
        "variacao_dua_realizada": Decimal("0.00"),
        "compras_insumos_pagas": Decimal("230.00"),
        "despesas_fixas_pagas": Decimal("0.00"),
        "estornos_reembolsos_pagos": Decimal("0.00"),
        "total_receitas_realizadas": Decimal("992.15"),
        "total_despesas_realizadas": Decimal("622.15"),
        "honorarios_a_receber": Decimal("200.00"),
        "repasse_dua_a_receber": Decimal("392.15"),
        "repasse_dua_a_pagar": Decimal("0.00"),
        "compras_insumos_a_pagar": Decimal("310.00"),
        "despesas_fixas_a_pagar": Decimal("0.00"),
        "estornos_reembolsos_a_pagar": Decimal("0.00"),
        "total_a_receber": Decimal("592.15"),
        "total_a_pagar": Decimal("310.00"),
        "a_receber_vencimento_periodo": Decimal("592.15"),
        "a_pagar_vencimento_periodo": Decimal("310.00"),
        "a_receber_em_atraso": Decimal("200.00"),
        "a_pagar_em_atraso": Decimal("0.00"),
        "saldo_realizado": Decimal("370.00"),
        "saldo_projetado": Decimal("652.15"),
        "saldo_projetado_periodo": Decimal("652.15"),
        "qtd_titulos_abertos_receber": 2,
        "qtd_titulos_abertos_pagar": 1,
        "qtd_titulos_atrasados_receber": 1,
        "qtd_titulos_atrasados_pagar": 0,
    }
    financeiro_service.listar_extrato_baixas = lambda data_inicio=None, data_fim=None, tipo=None: [
        {
            "seq": 1,
            "tipo": TipoTitulo.RECEITA.value,
            "natureza": NaturezaTitulo.HONORARIO_SERVICO.value,
            "titulo_descricao": "Honorários — Transferência VW Polo (Venda #408)",
            "origem_tipo": OrigemTitulo.VENDA.value,
            "forma_pagamento": FormaPagamento.PIX.value,
            "valor_pago": Decimal("150.00"),
            "observacao": "Sinal de 40% na abertura do processo",
            "usuario_nome": "Lucas Andrade (Operação)",
            "ocorrido_em": datetime.now(tz=agora_dt.tzinfo) - timedelta(days=3),
        },
        {
            "seq": 2,
            "tipo": TipoTitulo.RECEITA.value,
            "natureza": NaturezaTitulo.HONORARIO_SERVICO.value,
            "titulo_descricao": "Honorários — 1º Emplacamento Hilux (Venda #409)",
            "origem_tipo": OrigemTitulo.VENDA.value,
            "forma_pagamento": FormaPagamento.TRANSFERENCIA.value,
            "valor_pago": Decimal("450.00"),
            "observacao": "TED corporativa TransRecife",
            "usuario_nome": "Vítor Silvestre (Admin)",
            "ocorrido_em": datetime.now(tz=agora_dt.tzinfo) - timedelta(days=2),
        },
        {
            "seq": 3,
            "tipo": TipoTitulo.DESPESA.value,
            "natureza": NaturezaTitulo.REPASSE_DUA_SAIDA.value,
            "titulo_descricao": "Liquidação DUA Detran-PE — Venda #409",
            "origem_tipo": OrigemTitulo.ORDEM_SERVICO.value,
            "forma_pagamento": FormaPagamento.BOLETO.value,
            "valor_pago": Decimal("392.15"),
            "observacao": "Guia DUA Detran-PE compensada",
            "usuario_nome": "Vítor Silvestre (Admin)",
            "ocorrido_em": datetime.now(tz=agora_dt.tzinfo) - timedelta(days=1),
        },
    ]


def _pagina_portal_login_demo() -> None:
    render_cabecalho_pagina(
        "ERP Despachante Detran-PE",
        "Prévia visual do Portal SSO Google OIDC corporativo (app.py).",
        modulo="DETRAN-PE · PORTAL DE IDENTIDADE SSO",
        pills_extra=[("Acesso Restrito SSO", "brand")],
    )
    st.divider()
    col_info, col_esc = st.columns([1.2, 1])
    with col_info:
        st.info(
            "Faça login com sua conta Google autorizada para acessar o sistema.",
            icon=":material/verified_user:",
        )
        st.button("Entrar com Google", type="primary", icon=":material/login:")
    with col_esc:
        st.markdown(
            '<div class="erp-auth-panel">'
            '<div class="erp-eyebrow">GOVERNANÇA OPERACIONAL</div>'
            '<ul class="erp-auth-list">'
            "<li>Controle de SLA e protocolo na esteira Detran-PE</li>"
            "<li>Separação estrita entre Honorários e Repasses DUA</li>"
            "<li>Ledger auditável de estoque e baixas financeiras</li>"
            "</ul>"
            "</div>",
            unsafe_allow_html=True,
        )


def main() -> None:
    st.set_page_config(
        page_title="Preview UI · ERP Despachante Detran-PE",
        page_icon=":material/directions_car:",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    aplicar_tema_enterprise()
    db = _inicializar_dados_demo()
    _instalar_mocks_demo(db)

    with st.sidebar:
        perfil_sel = st.segmented_control(
            "Simular perfil RBAC",
            options=["ADMIN", "OPERADOR"],
            default="ADMIN",
            key="demo_rbac_perfil",
        ) or "ADMIN"

        usuario_demo = {
            "id": db["uid_admin"] if perfil_sel == "ADMIN" else db["uid_op"],
            "nome": "Vítor Silvestre" if perfil_sel == "ADMIN" else "Lucas Andrade",
            "email": (
                "admin@despachante-pe.com.br"
                if perfil_sel == "ADMIN"
                else "operacao@despachante-pe.com.br"
            ),
            "perfil": perfil_sel,
            "ativo": True,
        }
        st.session_state["usuario_autenticado"] = usuario_demo

        var_perfil = "brand" if perfil_sel == "ADMIN" else "neutral"
        st.markdown(
            '<div class="erp-brand-box">'
            '<div class="erp-brand-kicker">MODO PREVIEW · DADOS EM MEMÓRIA</div>'
            '<div class="erp-brand-title">ERP Despachante</div>'
            "</div>"
            '<div class="erp-user-box">'
            '<div class="erp-user-top">'
            f'<span class="erp-user-name">{esc(usuario_demo["nome"])}</span>'
            f"{render_pill_html(perfil_sel, var_perfil)}"
            "</div>"
            f'<div class="erp-user-email">{esc(usuario_demo["email"])}</div>'
            "</div>",
            unsafe_allow_html=True,
        )

    paginas = {
        "Principal": [
            st.Page(
                _pg_visao_geral,
                title="Visão Geral",
                icon=":material/dashboard:",
                url_path="visao-geral",
                default=True,
            ),
        ],
        "Operação e Cadastros": [
            st.Page(
                _pg_cadastros,
                title="Cadastros",
                icon=":material/badge:",
                url_path="cadastros",
            ),
            st.Page(
                _pg_compras,
                title="Compras",
                icon=":material/shopping_cart:",
                url_path="compras",
            ),
            st.Page(
                _pg_estoque,
                title="Estoque",
                icon=":material/inventory_2:",
                url_path="estoque",
            ),
            st.Page(
                _pg_vendas_agenda,
                title="Vendas e Agenda",
                icon=":material/calendar_month:",
                url_path="vendas-agenda",
            ),
            st.Page(
                _pg_operacional,
                title="Operacional Detran-PE",
                icon=":material/account_balance:",
                url_path="operacional-detran",
            ),
        ],
        "Gestão": [
            st.Page(
                _pg_financeiro,
                title="Financeiro",
                icon=":material/account_balance_wallet:",
                url_path="financeiro",
            ),
        ],
        "Identidade": [
            st.Page(
                _pagina_portal_login_demo,
                title="Portal SSO (Login)",
                icon=":material/login:",
                url_path="portal-sso",
            ),
        ],
    }
    nav = st.navigation(paginas)
    nav.run()


if __name__ == "__main__":
    main()
