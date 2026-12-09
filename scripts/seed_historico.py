from __future__ import annotations

import argparse
import heapq
import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.core.clock import TZ_RECIFE, reset_clock_provider, set_clock_provider  # noqa: E402
from src.core.database import get_database_url  # noqa: E402
from src.domain.enums import (  # noqa: E402
    FormaPagamento,
    MotivoCancelamentoVenda,
    MotivoPendenciaOS,
    NaturezaTitulo,
    OrigemTitulo,
    PapelCliente,
    StatusOrdemServico,
    TipoMovimentacaoEstoque,
    TipoPessoa,
    TipoTitulo,
    TurnoAgenda,
)
from src.services import (  # noqa: E402
    cadastros_service,
    compras_service,
    estoque_service,
    financeiro_service,
    operacional_service,
    vendas_service,
)

DEFAULT_LOCAL_DATABASE_URL = "postgresql://postgres:postgres@localhost:5433/erp_test"
HOSTS_LOCAIS = {"localhost", "127.0.0.1", "::1", "postgres", "postgres-test"}
SANITY_SQL_DEFAULT_PATH = ROOT_DIR / "tests" / "sql" / "sanity_kpis_2va.sql"
EMAIL_SEED_ADMIN = "seed@sistema.local"
JANELA_DIAS_HISTORICO = 75


@dataclass(frozen=True)
class ResumoSeed:
    usuario_id: UUID
    data_inicio: date
    data_fim: date
    eventos_executados: int
    total_clientes: int
    total_veiculos: int
    total_fornecedores: int
    total_vagas_agenda: int
    total_compras: int
    total_vendas: int
    total_os: int


class AgendadorCronologico:
    """Fila de prioridade determinística que executa eventos em linha do tempo monotônica."""

    def __init__(self, *, limite_maximo: datetime | None = None) -> None:
        self._fila: list[tuple[datetime, int, str, Callable[[], Any]]] = []
        self._sequencia: int = 0
        self._ultimo_executado: datetime | None = None
        self._limite_maximo = limite_maximo

    def agendar(
        self,
        ocorrido_em: datetime,
        descricao: str,
        acao: Callable[[], Any],
    ) -> None:
        if ocorrido_em.tzinfo is None or ocorrido_em.utcoffset() is None:
            raise ValueError(f"Timestamp sem fuso horário no evento {descricao!r}.")
        instante_recife = ocorrido_em.astimezone(TZ_RECIFE)
        if self._limite_maximo is not None and instante_recife > self._limite_maximo:
            raise ValueError(
                f"Evento {descricao!r} ({instante_recife.isoformat()}) ultrapassa o "
                f"limite histórico ({self._limite_maximo.isoformat()})."
            )
        if self._ultimo_executado is not None and instante_recife < self._ultimo_executado:
            raise ValueError(
                f"Violação de monotonicidade ao agendar {descricao!r}: "
                f"{instante_recife.isoformat()} < {self._ultimo_executado.isoformat()}."
            )
        self._sequencia += 1
        heapq.heappush(self._fila, (instante_recife, self._sequencia, descricao, acao))

    def executar_todos(self) -> int:
        executados = 0
        try:
            while self._fila:
                instante, _, descricao, acao = heapq.heappop(self._fila)
                if self._ultimo_executado is not None and instante < self._ultimo_executado:
                    raise ValueError(
                        f"Violação de monotonicidade ao executar {descricao!r}: "
                        f"{instante.isoformat()} < {self._ultimo_executado.isoformat()}."
                    )
                self._ultimo_executado = instante
                set_clock_provider(lambda dt=instante: dt)
                acao()
                executados += 1
        finally:
            reset_clock_provider()
        return executados


def gerar_cpf_valido(indice: int) -> str:
    """Gera CPF 100% fictício e matematicamente válido pelo algoritmo Módulo 11."""
    if indice <= 0:
        raise ValueError("O índice para geração de CPF deve ser positivo.")
    numero_base = (307_419_000 + (indice * 7919)) % 999_999_999
    base = f"{numero_base:09d}"
    if len(set(base)) == 1:
        base = "314159265"
    soma_1 = sum(int(d) * peso for d, peso in zip(base, range(10, 1, -1), strict=True))
    resto_1 = soma_1 % 11
    dv_1 = 0 if resto_1 < 2 else 11 - resto_1

    soma_2 = sum(int(d) * peso for d, peso in zip(f"{base}{dv_1}", range(11, 1, -1), strict=True))
    resto_2 = soma_2 % 11
    dv_2 = 0 if resto_2 < 2 else 11 - resto_2
    return f"{base}{dv_1}{dv_2}"


def gerar_cnpj_valido(indice: int) -> str:
    """Gera CNPJ 100% fictício (matriz 0001) matematicamente válido pelo Módulo 11."""
    if indice <= 0:
        raise ValueError("O índice para geração de CNPJ deve ser positivo.")
    raiz = (42_180_000 + (indice * 6151)) % 99_999_999
    base = f"{raiz:08d}0001"
    pesos_1 = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
    soma_1 = sum(int(d) * p for d, p in zip(base, pesos_1, strict=True))
    resto_1 = soma_1 % 11
    dv_1 = 0 if resto_1 < 2 else 11 - resto_1

    pesos_2 = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
    soma_2 = sum(int(d) * p for d, p in zip(f"{base}{dv_1}", pesos_2, strict=True))
    resto_2 = soma_2 % 11
    dv_2 = 0 if resto_2 < 2 else 11 - resto_2
    return f"{base}{dv_1}{dv_2}"


def gerar_placa_ficticia(indice: int, *, mercosul: bool = True) -> str:
    """Gera placa veicular fictícia no padrão Mercosul (ABC1D23) ou anterior (ABC1234)."""
    prefixos_pe = ("PCA", "PDE", "PEF", "PGH", "PJK", "QYA", "QYC", "QYE", "KFA", "KFD")
    letras_meio = "ABCDEFGHJKLMNPRSTUVWXYZ"
    prefixo = prefixos_pe[indice % len(prefixos_pe)]
    digito_1 = (indice * 3) % 10
    dois_finais = f"{(17 + indice * 7) % 100:02d}"
    if mercosul:
        letra_mercosul = letras_meio[indice % len(letras_meio)]
        return f"{prefixo}{digito_1}{letra_mercosul}{dois_finais}"
    digito_2 = (indice * 5 + 2) % 10
    return f"{prefixo}{digito_1}{digito_2}{dois_finais}"


def gerar_chassi_ficticio(indice: int) -> str:
    """Gera chassi VIN fictício de 17 caracteres alfanuméricos sem I, O ou Q."""
    alfabeto_vin = "ABCDEFGHJKLMNPRSTUVWXYZ0123456789"
    wmi = ("9BW", "9BD", "9BG", "93H", "93Y", "9BR")[indice % 6]
    meio = "".join(
        alfabeto_vin[(indice * (pos + 3) + pos * 7) % len(alfabeto_vin)] for pos in range(6)
    )
    ano_cod = ("N", "P", "R", "S", "T")[indice % 5]
    planta = alfabeto_vin[(indice * 11) % 23]
    serial = f"{100_000 + indice * 137:06d}"[-6:]
    return f"{wmi}{meio}{ano_cod}{planta}{serial}"


def gerar_renavam_ficticio(indice: int) -> str:
    """Gera código Renavam fictício de 11 dígitos numéricos."""
    valor = 10_450_000_000 + (indice * 18_379_123)
    return f"{valor % 99_999_999_999:011d}"


def validar_destino_conexao(dsn: str, *, permitir_producao: bool = False) -> None:
    """Impede execução acidental em banco remoto/Supabase sem confirmação explícita."""
    host = (urlparse(dsn).hostname or "").lower()
    eh_remoto = "supabase" in host or host not in HOSTS_LOCAIS
    if eh_remoto and not permitir_producao:
        raise RuntimeError(
            f"Host remoto detectado ({host!r}). Rode e valide primeiro no PostgreSQL "
            "Docker local antes de executar em produção com a flag --producao."
        )


def carregar_consultas_sanidade_kpis(
    caminho_sql: Path = SANITY_SQL_DEFAULT_PATH,
) -> list[tuple[str, str]]:
    """Extrai os blocos das consultas SQL de sanidade dos 10 KPIs."""
    texto = caminho_sql.read_text(encoding="utf-8")
    partes = texto.split(";")
    consultas: list[tuple[str, str]] = []
    padrao_titulo = re.compile(r"--\s*(KPI\s*\d+\s*[:—\-].+)", re.IGNORECASE)

    for bloco in partes:
        linhas = bloco.strip().splitlines()
        if not linhas:
            continue
        titulo_encontrado: str | None = None
        linhas_sql: list[str] = []
        for linha in linhas:
            stripped = linha.strip()
            if not titulo_encontrado:
                m = padrao_titulo.match(stripped)
                if m:
                    titulo_encontrado = m.group(1).strip()
            if stripped and not stripped.startswith("--"):
                linhas_sql.append(linha)
        if linhas_sql:
            titulo = titulo_encontrado or f"KPI {len(consultas) + 1:02d}"
            consultas.append((titulo, "\n".join(linhas_sql).strip()))

    return consultas


def _obter_usuario_seed(conn: psycopg.Connection) -> UUID:
    row = conn.execute(
        "SELECT id, perfil, ativo FROM usuarios WHERE email = %s",
        (EMAIL_SEED_ADMIN,),
    ).fetchone()
    if row is None:
        raise RuntimeError(
            f"Usuário {EMAIL_SEED_ADMIN!r} não encontrado. "
            "Aplique as migrations 001 a 007 antes de rodar a carga histórica."
        )
    if not row["ativo"] or row["perfil"] != "ADMIN":
        raise RuntimeError(f"Usuário {EMAIL_SEED_ADMIN!r} precisa estar ativo e com perfil ADMIN.")
    return row["id"]


def _listar_dias_uteis(inicio: date, fim: date) -> list[date]:
    dias: list[date] = []
    cursor = inicio
    while cursor <= fim:
        if cursor.weekday() < 5:
            dias.append(cursor)
        cursor += timedelta(days=1)
    return dias


@dataclass(frozen=True)
class _PlanoVendaOS:
    servico_nome: str
    cliente_idx: int
    veiculo_idx: int
    papel: PapelCliente
    dia_orcamento_idx_util: int
    turno_vaga: TurnoAgenda | None
    desconto: Decimal
    variacao_dua: Decimal
    fluxo_destino: str  # CONCLUIDO | CANCELADO | ATIVA_* | ORCAMENTO
    duracao_dias: int
    motivo_pendencia: MotivoPendenciaOS | None
    motivo_cancelamento: MotivoCancelamentoVenda | None
    # PAGO_UNICO | PAGO_PARCIAL_2X | ATRASADO_ABERTO | ATRASADO_PARCIAL
    # | A_VENCER_ABERTO | A_VENCER_PARCIAL | SEM_BAIXA
    perfil_financeiro: str
    forma_pgto: FormaPagamento


def executar_seed_historico(
    conn: psycopg.Connection,
    *,
    data_referencia: date | None = None,
) -> ResumoSeed:
    """
    Popula 75 dias de histórico operacional e financeiro passando exclusivamente
    pelos services do sistema em uma única linha do tempo monotônica crescente.
    """
    usuario_id = _obter_usuario_seed(conn)

    if data_referencia is None:
        hoje = conn.execute(
            "SELECT (NOW() AT TIME ZONE 'America/Recife')::date AS hoje"
        ).fetchone()["hoje"]
    else:
        hoje = data_referencia

    if compras_service.listar_compras(conn=conn) or vendas_service.listar_vendas(conn=conn):
        raise RuntimeError(
            "O banco já possui compras ou vendas registradas. "
            "Para recarregar no ambiente local, recrie o schema com "
            "`python scripts/aplicar_migrations_local.py --reset`."
        )

    ontem = hoje - timedelta(days=1)
    data_inicio = ontem - timedelta(days=JANELA_DIAS_HISTORICO - 1)
    limite_temporal = datetime.combine(ontem, time(22, 0, 0), tzinfo=TZ_RECIFE)

    servicos_por_nome = {
        s["nome"]: s for s in cadastros_service.listar_servicos(apenas_ativos=True, conn=conn)
    }
    insumos_por_nome = {
        i["nome"]: i for i in cadastros_service.listar_insumos(apenas_ativos=True, conn=conn)
    }

    servicos_esperados = (
        "Transferência de Propriedade",
        "1º Emplacamento / Registro",
        "Licenciamento Anual (CRLV-e)",
        "2ª Via de CRV/CRLV",
        "Baixa de Gravame",
        "Comunicação de Venda",
    )
    for nome_srv in servicos_esperados:
        if nome_srv not in servicos_por_nome:
            raise RuntimeError(f"Serviço base {nome_srv!r} ausente no catálogo.")

    insumos_esperados = (
        "Capa de processo",
        "Papel A4 75g",
        "Envelope pardo A4",
        "Pasta suspensa",
        "Toner impressora",
        "Caneta esferográfica",
    )
    for nome_ins in insumos_esperados:
        if nome_ins not in insumos_por_nome:
            raise RuntimeError(f"Insumo base {nome_ins!r} ausente no cadastro.")

    def dt_offset(dias_apos_inicio: int, hora: int, minuto: int, segundo: int = 0) -> datetime:
        dia_alvo = min(data_inicio + timedelta(days=dias_apos_inicio), ontem)
        return datetime.combine(dia_alvo, time(hora, minuto, segundo), tzinfo=TZ_RECIFE)

    dias_uteis = _listar_dias_uteis(data_inicio, ontem)
    if len(dias_uteis) < 40:
        raise RuntimeError("Janela histórica insuficiente de dias úteis.")

    agendador = AgendadorCronologico(limite_maximo=limite_temporal)

    fornecedores_ids: list[UUID] = []
    clientes_ids: list[UUID] = []
    veiculos_usados_ids: list[UUID] = []
    veiculos_zero_km_ids: list[UUID] = []
    vagas_por_chave: dict[tuple[date, TurnoAgenda], UUID] = {}
    ocupacao_planejada: dict[tuple[date, TurnoAgenda], int] = {}
    capacidade_por_chave: dict[tuple[date, TurnoAgenda], int] = {}

    # -------------------------------------------------------------------------
    # 1. Cadastros iniciais e grade de agenda nos dias úteis (Dia 0, 08:00)
    # -------------------------------------------------------------------------
    dados_fornecedores = [
        ("Distribuidora Papelaria Boa Vista Fictícia", "Papelaria", "(81) 3011-0101"),
        ("Suprimentos Gráficos Capibaribe Fictício", "Gráfica e Impressos", "(81) 3011-0202"),
        ("InfoPrint Suprimentos Recife Fictício", "Informática", "(81) 3011-0303"),
        ("Atacado Escritório Agreste Fictício", "Atacado Papelaria", "(81) 3011-0404"),
    ]

    nomes_pf_ficticios = [
        "Lucas Mendonça Fictício",
        "Mariana Cavalcanti Fictícia",
        "Rafael Albuquerque Fictício",
        "Beatriz Monteiro Fictícia",
        "Thiago Barbosa Fictício",
        "Camila Figueiredo Fictícia",
        "Bruno Holanda Fictício",
        "Larissa Tavares Fictícia",
        "Felipe Bezerra Fictício",
        "Amanda Gouveia Fictícia",
        "Gustavo Maciel Fictício",
        "Juliana Valença Fictícia",
        "Diego Carneiro Fictício",
        "Fernanda Lins Fictícia",
        "Rodrigo Siqueira Fictício",
        "Patrícia Nogueira Fictícia",
        "Eduardo Wanderley Fictício",
        "Vanessa Arraes Fictícia",
        "Marcelo Calado Fictício",
        "Aline Maranhão Fictícia",
        "Henrique Bandeira Fictício",
        "Renata Queiroz Fictícia",
    ]
    nomes_pj_ficticios = [
        "Frota Atlântico Locação Veicular Fictícia Ltda",
        "Logística Suape Transportes Fictícios S.A.",
        "Agreste Comercial Distribuidora Fictícia Ltda",
        "Litoral Sul Serviços Automotivos Fictícios Ltda",
        "Expresso Borborema Cargas Fictícias Ltda",
        "Recife Rent a Car Empresarial Fictícia Ltda",
    ]

    modelos_usados = [
        ("Chevrolet Onix 1.0 LT", 2021, "Branca"),
        ("Hyundai HB20 Vision 1.6", 2020, "Prata"),
        ("Volkswagen Polo Track", 2023, "Cinza"),
        ("Fiat Strada Endurance 1.4", 2022, "Branca"),
        ("Toyota Corolla XEi 2.0", 2019, "Preta"),
        ("Jeep Compass Longitude", 2021, "Azul"),
        ("Honda HR-V EXL", 2020, "Prata"),
        ("Renault Kwid Zen 1.0", 2022, "Vermelha"),
        ("Fiat Argo Drive 1.0", 2021, "Cinza"),
        ("Volkswagen Saveiro Robust", 2020, "Branca"),
        ("Nissan Kicks Advance", 2022, "Preta"),
        ("Chevrolet Tracker LTZ", 2023, "Prata"),
        ("Ford Ka SE 1.5", 2019, "Branca"),
        ("Hyundai Creta Action", 2022, "Cinza"),
        ("Toyota Hilux SRV 2.8", 2021, "Prata"),
    ]
    modelos_zero_km = [
        ("BYD Dolphin Mini GS 0km", 2026, "Branca"),
        ("Fiat Fastback Audace 0km", 2026, "Cinza"),
        ("Volkswagen T-Cross Comfortline 0km", 2026, "Prata"),
        ("Chevrolet Montana Premier 0km", 2026, "Azul"),
        ("Toyota Corolla Cross XRE 0km", 2026, "Preta"),
        ("Hyundai Creta Platinum 0km", 2026, "Branca"),
        ("Honda City Touring Hatchback 0km", 2026, "Cinza"),
    ]

    def _setup_cadastros_e_agenda() -> None:
        for idx, (nome_fantasia, categoria, fone) in enumerate(dados_fornecedores, start=1):
            f_id = cadastros_service.criar_fornecedor(
                nome_fantasia=nome_fantasia,
                cnpj_cpf=gerar_cnpj_valido(100 + idx),
                telefone=fone,
                categoria=categoria,
                usuario_id=usuario_id,
                conn=conn,
            )
            fornecedores_ids.append(f_id)

        for idx, nome_pf in enumerate(nomes_pf_ficticios, start=1):
            c_id = cadastros_service.criar_cliente(
                tipo_pessoa=TipoPessoa.PF,
                cpf_cnpj=gerar_cpf_valido(idx),
                nome_razao_social=nome_pf,
                telefone=f"(81) 99100-{1000 + idx:04d}",
                email=f"cliente.pf{idx:02d}@ficticio.local",
                cnh=f"{71000000000 + idx * 97:011d}",
                usuario_id=usuario_id,
                conn=conn,
            )
            clientes_ids.append(c_id)

        for idx, nome_pj in enumerate(nomes_pj_ficticios, start=1):
            c_id = cadastros_service.criar_cliente(
                tipo_pessoa=TipoPessoa.PJ,
                cpf_cnpj=gerar_cnpj_valido(idx),
                nome_razao_social=nome_pj,
                telefone=f"(81) 3200-{2000 + idx:04d}",
                email=f"frota.pj{idx:02d}@ficticio.local",
                cnh=None,
                usuario_id=usuario_id,
                conn=conn,
            )
            clientes_ids.append(c_id)

        for idx in range(1, 31):
            modelo, ano, cor = modelos_usados[(idx - 1) % len(modelos_usados)]
            v_id = cadastros_service.criar_veiculo(
                chassi=gerar_chassi_ficticio(idx),
                placa=gerar_placa_ficticia(idx, mercosul=(idx % 3 != 0)),
                renavam=gerar_renavam_ficticio(idx),
                marca_modelo=modelo,
                ano_modelo=ano,
                cor=cor,
                usuario_id=usuario_id,
                conn=conn,
            )
            veiculos_usados_ids.append(v_id)

        for idx, (modelo_0km, ano_0km, cor_0km) in enumerate(modelos_zero_km, start=1):
            v_id = cadastros_service.criar_veiculo(
                chassi=gerar_chassi_ficticio(200 + idx),
                placa=None,
                renavam=None,
                marca_modelo=modelo_0km,
                ano_modelo=ano_0km,
                cor=cor_0km,
                usuario_id=usuario_id,
                conn=conn,
            )
            veiculos_zero_km_ids.append(v_id)

        for dia_util in dias_uteis:
            cap_manha = 3 if dia_util.weekday() in (0, 1, 4) else 2
            cap_tarde = 2
            for turno, cap in ((TurnoAgenda.MANHA, cap_manha), (TurnoAgenda.TARDE, cap_tarde)):
                vaga_id = vendas_service.criar_ou_atualizar_vaga(
                    data_atendimento=dia_util,
                    turno=turno,
                    capacidade_maxima=cap,
                    usuario_id=usuario_id,
                    conn=conn,
                )
                chave = (dia_util, turno)
                vagas_por_chave[chave] = vaga_id
                ocupacao_planejada[chave] = 0
                capacidade_por_chave[chave] = cap

    agendador.agendar(dt_offset(0, 8, 0), "cadastros_base_e_agenda", _setup_cadastros_e_agenda)

    # -------------------------------------------------------------------------
    # 2. Compras de Insumos (14 compras: fornecedores + avulsas, à vista + prazo,
    #    1 cancelamento sem baixa) + Consumo interno + Ajuste + Despesas fixas
    # -------------------------------------------------------------------------
    def _obter_titulo_unico(origem_tipo: OrigemTitulo, origem_id: UUID) -> dict[str, Any]:
        titulos = financeiro_service.listar_titulos(
            conn=conn,
            origem_tipo=origem_tipo,
            origem_id=origem_id,
        )
        ativos = [t for t in titulos if t["situacao"] != "CANCELADO"]
        if not ativos:
            raise RuntimeError(f"Título ativo não encontrado para {origem_tipo} {origem_id}.")
        return ativos[0]

    def _agendar_compra(
        *,
        dia: int,
        hora: int,
        minuto: int,
        fornecedor_idx: int | None,
        local_avulsa: str | None,
        doc: str,
        a_vista: bool,
        forma: FormaPagamento | None,
        vencimento: date,
        itens_spec: list[tuple[str, str, str]],
        modo_pos_compra: str,
        dia_acao_1: int | None = None,
        dia_acao_2: int | None = None,
    ) -> None:
        ts_compra = dt_offset(dia, hora, minuto)

        def _exec_compra() -> None:
            itens_payload = [
                {
                    "insumo_id": insumos_por_nome[nome_ins]["id"],
                    "quantidade": Decimal(qtd),
                    "custo_unitario": Decimal(custo),
                }
                for nome_ins, qtd, custo in itens_spec
            ]
            compra_id = compras_service.registrar_e_confirmar_compra(
                compra_avulsa=(fornecedor_idx is None),
                fornecedor_id=(
                    fornecedores_ids[fornecedor_idx] if fornecedor_idx is not None else None
                ),
                local_compra_avulsa=local_avulsa,
                numero_documento=doc,
                pago_a_vista=a_vista,
                forma_pagamento=forma,
                data_vencimento=vencimento,
                itens=itens_payload,
                usuario_id=usuario_id,
                ocorrido_em=ts_compra,
                observacao=f"Reposição operacional {doc}",
                conn=conn,
            )

            if modo_pos_compra == "CANCELAR_SEM_BAIXA" and dia_acao_1 is not None:
                ts_cancel = dt_offset(dia_acao_1, 16, 10)
                agendador.agendar(
                    ts_cancel,
                    f"cancelar_compra_{doc}",
                    lambda cid=compra_id, tc=ts_cancel: compras_service.cancelar_compra(
                        compra_id=cid,
                        usuario_id=usuario_id,
                        ocorrido_em=tc,
                        motivo="Lote entregue com gramatura divergente da nota fiscal",
                        conn=conn,
                    ),
                )
            elif modo_pos_compra == "QUITAR_TOTAL" and dia_acao_1 is not None:
                ts_pgto = dt_offset(dia_acao_1, 15, 20)

                def _quitar_total(cid: UUID = compra_id, tp: datetime = ts_pgto) -> None:
                    titulo = _obter_titulo_unico(OrigemTitulo.COMPRA, cid)
                    financeiro_service.registrar_baixa(
                        titulo_id=titulo["id"],
                        valor_pago=titulo["saldo_aberto"],
                        forma_pagamento=FormaPagamento.BOLETO,
                        usuario_id=usuario_id,
                        ocorrido_em=tp,
                        observacao=f"Liquidação integral {doc}",
                        conn=conn,
                    )

                agendador.agendar(ts_pgto, f"baixa_total_compra_{doc}", _quitar_total)
            elif (
                modo_pos_compra == "QUITAR_2_PARCELAS"
                and dia_acao_1 is not None
                and dia_acao_2 is not None
            ):
                ts_p1 = dt_offset(dia_acao_1, 14, 15)
                ts_p2 = dt_offset(dia_acao_2, 16, 0)

                def _pagar_p1(cid: UUID = compra_id, tp1: datetime = ts_p1) -> None:
                    titulo = _obter_titulo_unico(OrigemTitulo.COMPRA, cid)
                    metade = (Decimal(str(titulo["valor_original"])) * Decimal("0.50")).quantize(
                        Decimal("0.01")
                    )
                    financeiro_service.registrar_baixa(
                        titulo_id=titulo["id"],
                        valor_pago=metade,
                        forma_pagamento=FormaPagamento.PIX,
                        usuario_id=usuario_id,
                        ocorrido_em=tp1,
                        observacao=f"1ª parcela (50%) {doc}",
                        conn=conn,
                    )

                def _pagar_p2(cid: UUID = compra_id, tp2: datetime = ts_p2) -> None:
                    titulo = _obter_titulo_unico(OrigemTitulo.COMPRA, cid)
                    financeiro_service.registrar_baixa(
                        titulo_id=titulo["id"],
                        valor_pago=titulo["saldo_aberto"],
                        forma_pagamento=FormaPagamento.TRANSFERENCIA,
                        usuario_id=usuario_id,
                        ocorrido_em=tp2,
                        observacao=f"Quitação saldo remanescente {doc}",
                        conn=conn,
                    )

                agendador.agendar(ts_p1, f"baixa_p1_compra_{doc}", _pagar_p1)
                agendador.agendar(ts_p2, f"baixa_p2_compra_{doc}", _pagar_p2)
            elif modo_pos_compra == "PARCIAL_EM_ABERTO" and dia_acao_1 is not None:
                ts_p1 = dt_offset(dia_acao_1, 14, 40)

                def _pagar_sinal_compra(cid: UUID = compra_id, tp1: datetime = ts_p1) -> None:
                    titulo = _obter_titulo_unico(OrigemTitulo.COMPRA, cid)
                    parcial = (Decimal(str(titulo["valor_original"])) * Decimal("0.40")).quantize(
                        Decimal("0.01")
                    )
                    financeiro_service.registrar_baixa(
                        titulo_id=titulo["id"],
                        valor_pago=parcial,
                        forma_pagamento=FormaPagamento.PIX,
                        usuario_id=usuario_id,
                        ocorrido_em=tp1,
                        observacao=f"Adiantamento parcial {doc}",
                        conn=conn,
                    )

                agendador.agendar(ts_p1, f"baixa_parcial_aberta_{doc}", _pagar_sinal_compra)

        agendador.agendar(ts_compra, f"compra_{doc}", _exec_compra)

    # 14 compras distribuídas ao longo dos 75 dias
    _agendar_compra(
        dia=0,
        hora=8,
        minuto=30,
        fornecedor_idx=0,
        local_avulsa=None,
        doc="NF-2026-1001",
        a_vista=False,
        forma=None,
        vencimento=data_inicio + timedelta(days=15),
        itens_spec=[
            ("Capa de processo", "45.00", "1.8500"),
            ("Papel A4 75g", "2500.00", "0.0520"),
            ("Envelope pardo A4", "50.00", "0.9200"),
            ("Pasta suspensa", "35.00", "3.4000"),
        ],
        modo_pos_compra="QUITAR_2_PARCELAS",
        dia_acao_1=8,
        dia_acao_2=14,
    )
    _agendar_compra(
        dia=1,
        hora=9,
        minuto=10,
        fornecedor_idx=2,
        local_avulsa=None,
        doc="NF-2026-1002",
        a_vista=True,
        forma=FormaPagamento.PIX,
        vencimento=data_inicio + timedelta(days=1),
        itens_spec=[
            ("Toner impressora", "2.00", "89.9000"),
            ("Caneta esferográfica", "25.00", "1.4500"),
        ],
        modo_pos_compra="A_VISTA",
    )
    _agendar_compra(
        dia=6,
        hora=10,
        minuto=15,
        fornecedor_idx=None,
        local_avulsa="Papelaria Rápida Iputinga (Comércio Local)",
        doc="CUPOM-AV-01",
        a_vista=True,
        forma=FormaPagamento.DINHEIRO,
        vencimento=data_inicio + timedelta(days=6),
        itens_spec=[
            ("Capa de processo", "15.00", "2.1000"),
            ("Envelope pardo A4", "20.00", "1.0500"),
        ],
        modo_pos_compra="A_VISTA",
    )
    _agendar_compra(
        dia=12,
        hora=11,
        minuto=0,
        fornecedor_idx=1,
        local_avulsa=None,
        doc="NF-2026-1004-CANC",
        a_vista=False,
        forma=None,
        vencimento=data_inicio + timedelta(days=26),
        itens_spec=[
            ("Papel A4 75g", "500.00", "0.0615"),
        ],
        modo_pos_compra="CANCELAR_SEM_BAIXA",
        dia_acao_1=13,
    )
    _agendar_compra(
        dia=17,
        hora=9,
        minuto=35,
        fornecedor_idx=1,
        local_avulsa=None,
        doc="NF-2026-1005",
        a_vista=False,
        forma=None,
        vencimento=data_inicio + timedelta(days=30),
        itens_spec=[
            ("Papel A4 75g", "1000.00", "0.0545"),
            ("Pasta suspensa", "15.00", "3.5500"),
        ],
        modo_pos_compra="QUITAR_TOTAL",
        dia_acao_1=28,
    )
    _agendar_compra(
        dia=23,
        hora=14,
        minuto=20,
        fornecedor_idx=None,
        local_avulsa="Bazar e Papelaria Caxangá",
        doc="CUPOM-AV-02",
        a_vista=True,
        forma=FormaPagamento.CARTAO_DEBITO,
        vencimento=data_inicio + timedelta(days=23),
        itens_spec=[
            ("Caneta esferográfica", "15.00", "1.6000"),
            ("Envelope pardo A4", "15.00", "0.9800"),
        ],
        modo_pos_compra="A_VISTA",
    )
    _agendar_compra(
        dia=29,
        hora=10,
        minuto=5,
        fornecedor_idx=3,
        local_avulsa=None,
        doc="NF-2026-1007",
        a_vista=False,
        forma=None,
        vencimento=data_inicio + timedelta(days=43),
        itens_spec=[
            ("Capa de processo", "25.00", "1.7800"),
            ("Papel A4 75g", "1000.00", "0.0535"),
        ],
        modo_pos_compra="QUITAR_2_PARCELAS",
        dia_acao_1=37,
        dia_acao_2=42,
    )
    _agendar_compra(
        dia=35,
        hora=15,
        minuto=10,
        fornecedor_idx=None,
        local_avulsa="Suprimentos Express Boa Viagem",
        doc="CUPOM-AV-03",
        a_vista=True,
        forma=FormaPagamento.CARTAO_CREDITO,
        vencimento=data_inicio + timedelta(days=35),
        itens_spec=[
            ("Toner impressora", "1.00", "94.5000"),
        ],
        modo_pos_compra="A_VISTA",
    )
    _agendar_compra(
        dia=41,
        hora=9,
        minuto=25,
        fornecedor_idx=0,
        local_avulsa=None,
        doc="NF-2026-1009",
        a_vista=False,
        forma=None,
        vencimento=data_inicio + timedelta(days=55),
        itens_spec=[
            ("Envelope pardo A4", "25.00", "0.9500"),
            ("Pasta suspensa", "15.00", "3.4800"),
        ],
        modo_pos_compra="QUITAR_TOTAL",
        dia_acao_1=53,
    )
    _agendar_compra(
        dia=47,
        hora=11,
        minuto=30,
        fornecedor_idx=None,
        local_avulsa="Papelaria Universitária Várzea",
        doc="CUPOM-AV-04",
        a_vista=True,
        forma=FormaPagamento.PIX,
        vencimento=data_inicio + timedelta(days=47),
        itens_spec=[
            ("Capa de processo", "20.00", "1.9500"),
        ],
        modo_pos_compra="A_VISTA",
    )
    _agendar_compra(
        dia=53,
        hora=10,
        minuto=45,
        fornecedor_idx=3,
        local_avulsa=None,
        doc="NF-2026-1011",
        a_vista=False,
        forma=None,
        vencimento=data_inicio + timedelta(days=67),
        itens_spec=[
            ("Papel A4 75g", "1000.00", "0.0560"),
        ],
        modo_pos_compra="QUITAR_TOTAL",
        dia_acao_1=66,
    )
    _agendar_compra(
        dia=59,
        hora=14,
        minuto=30,
        fornecedor_idx=2,
        local_avulsa=None,
        doc="NF-2026-1012",
        a_vista=False,
        forma=None,
        vencimento=hoje + timedelta(days=8),
        itens_spec=[
            ("Caneta esferográfica", "10.00", "1.5200"),
            ("Capa de processo", "15.00", "1.8900"),
        ],
        modo_pos_compra="PARCIAL_EM_ABERTO",
        dia_acao_1=70,
    )
    _agendar_compra(
        dia=64,
        hora=9,
        minuto=50,
        fornecedor_idx=None,
        local_avulsa="Atacadão dos Impressos Afogados",
        doc="CUPOM-AV-05",
        a_vista=False,
        forma=None,
        vencimento=hoje + timedelta(days=12),
        itens_spec=[
            ("Envelope pardo A4", "20.00", "0.9700"),
            ("Pasta suspensa", "10.00", "3.6000"),
        ],
        modo_pos_compra="ABERTA_A_VENCER",
    )
    _agendar_compra(
        dia=69,
        hora=11,
        minuto=10,
        fornecedor_idx=0,
        local_avulsa=None,
        doc="NF-2026-1014",
        a_vista=False,
        forma=None,
        vencimento=hoje + timedelta(days=15),
        itens_spec=[
            ("Papel A4 75g", "500.00", "0.0575"),
        ],
        modo_pos_compra="ABERTA_A_VENCER",
    )

    # Consumos internos e ajuste de inventário (deixa Toner em saldo=1.00 <= min=1.00)
    for dia_cons, nome_ins, qtd_cons, motivo_cons in [
        (25, "Toner impressora", "1.00", "Substituição de toner da multifuncional de atendimento"),
        (45, "Caneta esferográfica", "12.00", "Reposição de material nas baias operacionais"),
        (63, "Toner impressora", "1.00", "Troca de toner após impressão de lotes Detran-PE"),
    ]:
        ts_c = dt_offset(dia_cons, 17, 15)
        agendador.agendar(
            ts_c,
            f"consumo_interno_{dia_cons}",
            lambda ni=nome_ins, q=qtd_cons, m=motivo_cons, tc=ts_c: (
                estoque_service.registrar_consumo_interno(
                    insumo_id=insumos_por_nome[ni]["id"],
                    quantidade=Decimal(q),
                    usuario_id=usuario_id,
                    ocorrido_em=tc,
                    motivo=m,
                    conn=conn,
                )
            ),
        )

    ts_ajuste = dt_offset(50, 17, 30)
    agendador.agendar(
        ts_ajuste,
        "ajuste_inventario_papel",
        lambda: estoque_service.registrar_ajuste_inventario(
            insumo_id=insumos_por_nome["Papel A4 75g"]["id"],
            tipo_ajuste=TipoMovimentacaoEstoque.AJUSTE_SAIDA,
            quantidade=Decimal("20.00"),
            motivo="Descarte de folhas danificadas apurado na conferência física mensal",
            usuario_id=usuario_id,
            ocorrido_em=ts_ajuste,
            conn=conn,
        ),
    )

    # Despesas operacionais fixas mensais do escritório (compõem margem líquida mensal)
    for idx_desp, dia_desp in enumerate((5, 35, 65), start=1):
        ts_desp = dt_offset(dia_desp, 8, 45)
        ts_pg_desp = dt_offset(dia_desp + 2, 15, 0)

        def _criar_e_pagar_despesa_fixa(
            n: int = idx_desp,
            td: datetime = ts_desp,
            tpd: datetime = ts_pg_desp,
        ) -> None:
            tid = financeiro_service.criar_titulo_manual(
                tipo=TipoTitulo.DESPESA,
                natureza=NaturezaTitulo.DESPESA_FIXA_OPERACIONAL,
                descricao=f"Energia elétrica e link fibra óptica escritório Recife (Ciclo {n})",
                valor_original=Decimal("380.00"),
                data_vencimento=td.date() + timedelta(days=5),
                usuario_id=usuario_id,
                ocorrido_em=td,
                conn=conn,
            )
            agendador.agendar(
                tpd,
                f"baixa_despesa_fixa_{n}",
                lambda t_id=tid, tp=tpd: financeiro_service.registrar_baixa(
                    titulo_id=t_id,
                    valor_pago=Decimal("380.00"),
                    forma_pagamento=FormaPagamento.BOLETO,
                    usuario_id=usuario_id,
                    ocorrido_em=tp,
                    observacao="Débito fatura concessionária/telecom",
                    conn=conn,
                ),
            )

        agendador.agendar(ts_desp, f"despesa_fixa_{idx_desp}", _criar_e_pagar_despesa_fixa)

    # -------------------------------------------------------------------------
    # 3. Vendas, Agenda, Esteira Operacional Detran-PE e Recebimentos (41 vendas,
    #    39 OS: 30 concluídas, 3 canceladas sem recebimento, 6 em andamento + 2 orçamentos)
    # -------------------------------------------------------------------------
    n_uteis = len(dias_uteis)
    # Índices de dias úteis seguros para OS concluídas (folga >= 14 dias até ontem)
    max_idx_concluida = max(10, n_uteis - 13)

    def _idx_util_proporcional(pos: int, total: int, limite_superior: int) -> int:
        return min(max(1, (pos * limite_superior) // max(total, 1)), limite_superior)

    planos: list[_PlanoVendaOS] = [
        # --- 30 OS CONCLUÍDAS (distribuídas entre todos os 6 serviços) ---
        # 8x Transferência de Propriedade (exige_vistoria=True, SLA=10d)
        _PlanoVendaOS(
            "Transferência de Propriedade",
            0,
            0,
            PapelCliente.COMPRADOR,
            _idx_util_proporcional(1, 30, max_idx_concluida),
            TurnoAgenda.MANHA,
            Decimal("20.00"),
            Decimal("0.00"),
            "CONCLUIDO",
            6,
            None,
            None,
            "PAGO_PARCIAL_2X",
            FormaPagamento.PIX,
        ),
        _PlanoVendaOS(
            "Transferência de Propriedade",
            1,
            1,
            PapelCliente.PROPRIETARIO,
            _idx_util_proporcional(4, 30, max_idx_concluida),
            TurnoAgenda.TARDE,
            Decimal("0.00"),
            Decimal("14.50"),
            "CONCLUIDO",
            8,
            None,
            None,
            "PAGO_UNICO",
            FormaPagamento.CARTAO_CREDITO,
        ),
        _PlanoVendaOS(
            "Transferência de Propriedade",
            22,
            2,
            PapelCliente.PROCURADOR,
            _idx_util_proporcional(7, 30, max_idx_concluida),
            TurnoAgenda.MANHA,
            Decimal("30.00"),
            Decimal("0.00"),
            "CONCLUIDO",
            13,
            MotivoPendenciaOS.REPROVACAO_VISTORIA,
            None,
            "PAGO_PARCIAL_2X",
            FormaPagamento.TRANSFERENCIA,
        ),
        _PlanoVendaOS(
            "Transferência de Propriedade",
            3,
            3,
            PapelCliente.COMPRADOR,
            _idx_util_proporcional(10, 30, max_idx_concluida),
            TurnoAgenda.TARDE,
            Decimal("0.00"),
            Decimal("-6.00"),
            "CONCLUIDO",
            7,
            None,
            None,
            "PAGO_UNICO",
            FormaPagamento.PIX,
        ),
        _PlanoVendaOS(
            "Transferência de Propriedade",
            4,
            4,
            PapelCliente.COMPRADOR,
            _idx_util_proporcional(14, 30, max_idx_concluida),
            TurnoAgenda.MANHA,
            Decimal("25.00"),
            Decimal("0.00"),
            "CONCLUIDO",
            12,
            MotivoPendenciaOS.FALTA_DOCUMENTO_CLIENTE,
            None,
            "ATRASADO_PARCIAL",
            FormaPagamento.PIX,
        ),
        _PlanoVendaOS(
            "Transferência de Propriedade",
            23,
            5,
            PapelCliente.PROPRIETARIO,
            _idx_util_proporcional(18, 30, max_idx_concluida),
            TurnoAgenda.TARDE,
            Decimal("15.00"),
            Decimal("8.20"),
            "CONCLUIDO",
            5,
            None,
            None,
            "PAGO_UNICO",
            FormaPagamento.BOLETO,
        ),
        _PlanoVendaOS(
            "Transferência de Propriedade",
            6,
            6,
            PapelCliente.COMPRADOR,
            _idx_util_proporcional(22, 30, max_idx_concluida),
            TurnoAgenda.MANHA,
            Decimal("0.00"),
            Decimal("0.00"),
            "CONCLUIDO",
            9,
            None,
            None,
            "ATRASADO_ABERTO",
            FormaPagamento.PIX,
        ),
        _PlanoVendaOS(
            "Transferência de Propriedade",
            7,
            7,
            PapelCliente.PROCURADOR,
            _idx_util_proporcional(26, 30, max_idx_concluida),
            TurnoAgenda.TARDE,
            Decimal("20.00"),
            Decimal("0.00"),
            "CONCLUIDO",
            7,
            None,
            None,
            "PAGO_PARCIAL_2X",
            FormaPagamento.CARTAO_DEBITO,
        ),
        # 5x 1º Emplacamento / Registro (veículos 0km sem placa/Renavam, SLA=7d)
        _PlanoVendaOS(
            "1º Emplacamento / Registro",
            8,
            0,
            PapelCliente.PROPRIETARIO,
            _idx_util_proporcional(2, 30, max_idx_concluida),
            TurnoAgenda.MANHA,
            Decimal("20.00"),
            Decimal("0.00"),
            "CONCLUIDO",
            4,
            None,
            None,
            "PAGO_PARCIAL_2X",
            FormaPagamento.PIX,
        ),
        _PlanoVendaOS(
            "1º Emplacamento / Registro",
            24,
            1,
            PapelCliente.PROPRIETARIO,
            _idx_util_proporcional(8, 30, max_idx_concluida),
            TurnoAgenda.TARDE,
            Decimal("0.00"),
            Decimal("18.00"),
            "CONCLUIDO",
            5,
            None,
            None,
            "PAGO_UNICO",
            FormaPagamento.TRANSFERENCIA,
        ),
        _PlanoVendaOS(
            "1º Emplacamento / Registro",
            10,
            2,
            PapelCliente.PROCURADOR,
            _idx_util_proporcional(15, 30, max_idx_concluida),
            TurnoAgenda.MANHA,
            Decimal("15.00"),
            Decimal("0.00"),
            "CONCLUIDO",
            9,
            MotivoPendenciaOS.EXIGENCIA_DETRAN,
            None,
            "PAGO_PARCIAL_2X",
            FormaPagamento.PIX,
        ),
        _PlanoVendaOS(
            "1º Emplacamento / Registro",
            11,
            3,
            PapelCliente.PROPRIETARIO,
            _idx_util_proporcional(21, 30, max_idx_concluida),
            TurnoAgenda.TARDE,
            Decimal("0.00"),
            Decimal("-5.00"),
            "CONCLUIDO",
            6,
            None,
            None,
            "ATRASADO_PARCIAL",
            FormaPagamento.CARTAO_CREDITO,
        ),
        _PlanoVendaOS(
            "1º Emplacamento / Registro",
            25,
            4,
            PapelCliente.PROPRIETARIO,
            _idx_util_proporcional(28, 30, max_idx_concluida),
            TurnoAgenda.MANHA,
            Decimal("10.00"),
            Decimal("0.00"),
            "CONCLUIDO",
            4,
            None,
            None,
            "PAGO_UNICO",
            FormaPagamento.PIX,
        ),
        # 5x Licenciamento Anual (CRLV-e) (SLA=3d)
        _PlanoVendaOS(
            "Licenciamento Anual (CRLV-e)",
            12,
            8,
            PapelCliente.PROPRIETARIO,
            _idx_util_proporcional(3, 30, max_idx_concluida),
            TurnoAgenda.MANHA,
            Decimal("0.00"),
            Decimal("0.00"),
            "CONCLUIDO",
            1,
            None,
            None,
            "PAGO_UNICO",
            FormaPagamento.PIX,
        ),
        _PlanoVendaOS(
            "Licenciamento Anual (CRLV-e)",
            13,
            9,
            PapelCliente.PROPRIETARIO,
            _idx_util_proporcional(9, 30, max_idx_concluida),
            TurnoAgenda.TARDE,
            Decimal("10.00"),
            Decimal("9.40"),
            "CONCLUIDO",
            2,
            None,
            None,
            "PAGO_UNICO",
            FormaPagamento.DINHEIRO,
        ),
        _PlanoVendaOS(
            "Licenciamento Anual (CRLV-e)",
            14,
            10,
            PapelCliente.PROCURADOR,
            _idx_util_proporcional(16, 30, max_idx_concluida),
            TurnoAgenda.MANHA,
            Decimal("0.00"),
            Decimal("0.00"),
            "CONCLUIDO",
            5,
            MotivoPendenciaOS.MULTA_OU_DEBITO_ABERTO,
            None,
            "ATRASADO_ABERTO",
            FormaPagamento.PIX,
        ),
        _PlanoVendaOS(
            "Licenciamento Anual (CRLV-e)",
            26,
            11,
            PapelCliente.PROPRIETARIO,
            _idx_util_proporcional(23, 30, max_idx_concluida),
            TurnoAgenda.TARDE,
            Decimal("5.00"),
            Decimal("0.00"),
            "CONCLUIDO",
            2,
            None,
            None,
            "PAGO_UNICO",
            FormaPagamento.BOLETO,
        ),
        _PlanoVendaOS(
            "Licenciamento Anual (CRLV-e)",
            15,
            12,
            PapelCliente.PROPRIETARIO,
            _idx_util_proporcional(29, 30, max_idx_concluida),
            TurnoAgenda.MANHA,
            Decimal("0.00"),
            Decimal("0.00"),
            "CONCLUIDO",
            3,
            None,
            None,
            "PAGO_UNICO",
            FormaPagamento.PIX,
        ),
        # 4x 2ª Via de CRV/CRLV (SLA=5d)
        _PlanoVendaOS(
            "2ª Via de CRV/CRLV",
            16,
            13,
            PapelCliente.PROPRIETARIO,
            _idx_util_proporcional(5, 30, max_idx_concluida),
            TurnoAgenda.TARDE,
            Decimal("0.00"),
            Decimal("0.00"),
            "CONCLUIDO",
            3,
            None,
            None,
            "PAGO_UNICO",
            FormaPagamento.CARTAO_DEBITO,
        ),
        _PlanoVendaOS(
            "2ª Via de CRV/CRLV",
            17,
            14,
            PapelCliente.PROPRIETARIO,
            _idx_util_proporcional(12, 30, max_idx_concluida),
            TurnoAgenda.MANHA,
            Decimal("10.00"),
            Decimal("6.50"),
            "CONCLUIDO",
            4,
            None,
            None,
            "PAGO_PARCIAL_2X",
            FormaPagamento.PIX,
        ),
        _PlanoVendaOS(
            "2ª Via de CRV/CRLV",
            18,
            15,
            PapelCliente.PROCURADOR,
            _idx_util_proporcional(19, 30, max_idx_concluida),
            TurnoAgenda.TARDE,
            Decimal("0.00"),
            Decimal("0.00"),
            "CONCLUIDO",
            7,
            MotivoPendenciaOS.FALTA_DOCUMENTO_CLIENTE,
            None,
            "PAGO_UNICO",
            FormaPagamento.PIX,
        ),
        _PlanoVendaOS(
            "2ª Via de CRV/CRLV",
            19,
            16,
            PapelCliente.PROPRIETARIO,
            _idx_util_proporcional(25, 30, max_idx_concluida),
            TurnoAgenda.MANHA,
            Decimal("15.00"),
            Decimal("0.00"),
            "CONCLUIDO",
            3,
            None,
            None,
            "ATRASADO_ABERTO",
            FormaPagamento.BOLETO,
        ),
        # 4x Baixa de Gravame (SLA=5d)
        _PlanoVendaOS(
            "Baixa de Gravame",
            20,
            17,
            PapelCliente.PROPRIETARIO,
            _idx_util_proporcional(6, 30, max_idx_concluida),
            TurnoAgenda.MANHA,
            Decimal("15.00"),
            Decimal("0.00"),
            "CONCLUIDO",
            3,
            None,
            None,
            "PAGO_UNICO",
            FormaPagamento.PIX,
        ),
        _PlanoVendaOS(
            "Baixa de Gravame",
            21,
            18,
            PapelCliente.PROPRIETARIO,
            _idx_util_proporcional(13, 30, max_idx_concluida),
            TurnoAgenda.TARDE,
            Decimal("0.00"),
            Decimal("4.80"),
            "CONCLUIDO",
            4,
            None,
            None,
            "PAGO_PARCIAL_2X",
            FormaPagamento.CARTAO_CREDITO,
        ),
        _PlanoVendaOS(
            "Baixa de Gravame",
            27,
            19,
            PapelCliente.PROCURADOR,
            _idx_util_proporcional(20, 30, max_idx_concluida),
            TurnoAgenda.MANHA,
            Decimal("10.00"),
            Decimal("0.00"),
            "CONCLUIDO",
            7,
            MotivoPendenciaOS.SISTEMA_DETRAN_INDISPONIVEL,
            None,
            "PAGO_UNICO",
            FormaPagamento.TRANSFERENCIA,
        ),
        _PlanoVendaOS(
            "Baixa de Gravame",
            2,
            20,
            PapelCliente.PROPRIETARIO,
            _idx_util_proporcional(27, 30, max_idx_concluida),
            TurnoAgenda.TARDE,
            Decimal("0.00"),
            Decimal("0.00"),
            "CONCLUIDO",
            4,
            None,
            None,
            "PAGO_UNICO",
            FormaPagamento.PIX,
        ),
        # 4x Comunicação de Venda (SLA=2d)
        _PlanoVendaOS(
            "Comunicação de Venda",
            5,
            21,
            PapelCliente.VENDEDOR,
            _idx_util_proporcional(5, 30, max_idx_concluida),
            TurnoAgenda.MANHA,
            Decimal("0.00"),
            Decimal("0.00"),
            "CONCLUIDO",
            1,
            None,
            None,
            "PAGO_UNICO",
            FormaPagamento.PIX,
        ),
        _PlanoVendaOS(
            "Comunicação de Venda",
            9,
            22,
            PapelCliente.VENDEDOR,
            _idx_util_proporcional(11, 30, max_idx_concluida),
            TurnoAgenda.TARDE,
            Decimal("5.00"),
            Decimal("0.00"),
            "CONCLUIDO",
            2,
            None,
            None,
            "PAGO_UNICO",
            FormaPagamento.DINHEIRO,
        ),
        _PlanoVendaOS(
            "Comunicação de Venda",
            12,
            23,
            PapelCliente.VENDEDOR,
            _idx_util_proporcional(17, 30, max_idx_concluida),
            TurnoAgenda.MANHA,
            Decimal("0.00"),
            Decimal("3.00"),
            "CONCLUIDO",
            4,
            MotivoPendenciaOS.MULTA_OU_DEBITO_ABERTO,
            None,
            "PAGO_UNICO",
            FormaPagamento.PIX,
        ),
        _PlanoVendaOS(
            "Comunicação de Venda",
            15,
            24,
            PapelCliente.VENDEDOR,
            _idx_util_proporcional(24, 30, max_idx_concluida),
            TurnoAgenda.TARDE,
            Decimal("0.00"),
            Decimal("0.00"),
            "CONCLUIDO",
            1,
            None,
            None,
            "PAGO_UNICO",
            FormaPagamento.CARTAO_DEBITO,
        ),
        # --- 3 CANCELAMENTOS DE OS CONTRATADA SEM RECEBIMENTO ---
        _PlanoVendaOS(
            "Transferência de Propriedade",
            18,
            25,
            PapelCliente.COMPRADOR,
            8,
            TurnoAgenda.MANHA,
            Decimal("0.00"),
            Decimal("0.00"),
            "CANCELADO_DOC",
            1,
            None,
            MotivoCancelamentoVenda.DESISTENCIA_CLIENTE,
            "SEM_BAIXA",
            FormaPagamento.PIX,
        ),
        _PlanoVendaOS(
            "Baixa de Gravame",
            19,
            26,
            PapelCliente.PROPRIETARIO,
            18,
            TurnoAgenda.TARDE,
            Decimal("0.00"),
            Decimal("0.00"),
            "CANCELADO_APOS_BAIXA_KIT",
            2,
            None,
            MotivoCancelamentoVenda.DOCUMENTACAO_IRREGULAR,
            "SEM_BAIXA",
            FormaPagamento.PIX,
        ),
        _PlanoVendaOS(
            "2ª Via de CRV/CRLV",
            20,
            27,
            PapelCliente.PROPRIETARIO,
            26,
            TurnoAgenda.MANHA,
            Decimal("10.00"),
            Decimal("0.00"),
            "CANCELADO_DOC",
            1,
            None,
            MotivoCancelamentoVenda.DESISTENCIA_CLIENTE,
            "SEM_BAIXA",
            FormaPagamento.PIX,
        ),
        # --- 6 OS ATIVAS EM ANDAMENTO (nos últimos dias úteis da janela) ---
        _PlanoVendaOS(
            "1º Emplacamento / Registro",
            22,
            5,
            PapelCliente.PROPRIETARIO,
            n_uteis - 2,
            TurnoAgenda.MANHA,
            Decimal("15.00"),
            Decimal("0.00"),
            "ATIVA_AGUARDANDO_DOCUMENTOS",
            0,
            None,
            None,
            "A_VENCER_PARCIAL",
            FormaPagamento.PIX,
        ),
        _PlanoVendaOS(
            "Licenciamento Anual (CRLV-e)",
            1,
            28,
            PapelCliente.PROPRIETARIO,
            n_uteis - 3,
            TurnoAgenda.TARDE,
            Decimal("0.00"),
            Decimal("0.00"),
            "ATIVA_AGUARDANDO_DUA",
            1,
            None,
            None,
            "A_VENCER_ABERTO",
            FormaPagamento.PIX,
        ),
        _PlanoVendaOS(
            "Transferência de Propriedade",
            2,
            29,
            PapelCliente.COMPRADOR,
            n_uteis - 4,
            TurnoAgenda.MANHA,
            Decimal("20.00"),
            Decimal("0.00"),
            "ATIVA_EM_VISTORIA",
            2,
            None,
            None,
            "A_VENCER_PARCIAL",
            FormaPagamento.PIX,
        ),
        _PlanoVendaOS(
            "1º Emplacamento / Registro",
            23,
            6,
            PapelCliente.PROPRIETARIO,
            n_uteis - 4,
            TurnoAgenda.TARDE,
            Decimal("0.00"),
            Decimal("10.00"),
            "ATIVA_PROTOCOLADO",
            2,
            None,
            None,
            "A_VENCER_ABERTO",
            FormaPagamento.TRANSFERENCIA,
        ),
        _PlanoVendaOS(
            "Transferência de Propriedade",
            4,
            0,
            PapelCliente.COMPRADOR,
            n_uteis - 6,
            TurnoAgenda.MANHA,
            Decimal("10.00"),
            Decimal("0.00"),
            "ATIVA_PENDENCIA",
            3,
            MotivoPendenciaOS.FALTA_DOCUMENTO_CLIENTE,
            None,
            "ATRASADO_ABERTO",
            FormaPagamento.PIX,
        ),
        _PlanoVendaOS(
            "Comunicação de Venda",
            5,
            1,
            PapelCliente.VENDEDOR,
            n_uteis - 5,
            TurnoAgenda.TARDE,
            Decimal("0.00"),
            Decimal("0.00"),
            "ATIVA_PROTOCOLADO",
            2,
            None,
            None,
            "A_VENCER_ABERTO",
            FormaPagamento.PIX,
        ),
        # --- 2 ORÇAMENTOS EM ABERTO ---
        _PlanoVendaOS(
            "Transferência de Propriedade",
            7,
            2,
            PapelCliente.COMPRADOR,
            n_uteis - 1,
            TurnoAgenda.MANHA,
            Decimal("25.00"),
            Decimal("0.00"),
            "ORCAMENTO",
            0,
            None,
            None,
            "SEM_BAIXA",
            FormaPagamento.PIX,
        ),
        _PlanoVendaOS(
            "Licenciamento Anual (CRLV-e)",
            8,
            3,
            PapelCliente.PROPRIETARIO,
            n_uteis - 1,
            TurnoAgenda.TARDE,
            Decimal("0.00"),
            Decimal("0.00"),
            "ORCAMENTO",
            0,
            None,
            None,
            "SEM_BAIXA",
            FormaPagamento.PIX,
        ),
    ]

    def _alocar_vaga_disponivel(idx_util_base: int, turno_pref: TurnoAgenda) -> UUID | None:
        for desloc in range(0, 6):
            idx_cand = idx_util_base + desloc
            if idx_cand >= len(dias_uteis):
                break
            dia_cand = dias_uteis[idx_cand]
            for turno_cand in (
                turno_pref,
                TurnoAgenda.TARDE if turno_pref == TurnoAgenda.MANHA else TurnoAgenda.MANHA,
            ):
                chave = (dia_cand, turno_cand)
                if ocupacao_planejada.get(chave, 0) < capacidade_por_chave.get(chave, 0):
                    ocupacao_planejada[chave] += 1
                    return vagas_por_chave[chave]
        return None

    for seq_venda, plano in enumerate(planos, start=1):
        dia_base = dias_uteis[min(max(0, plano.dia_orcamento_idx_util), len(dias_uteis) - 1)]
        minuto_base = (seq_venda * 7) % 50
        ts_orc = datetime.combine(dia_base, time(9, minuto_base), tzinfo=TZ_RECIFE)

        def _executar_plano_venda(
            p: _PlanoVendaOS = plano,
            num_seq: int = seq_venda,
            t_orc: datetime = ts_orc,
        ) -> None:
            srv = servicos_por_nome[p.servico_nome]
            eh_zero_km = p.servico_nome == "1º Emplacamento / Registro"
            veiculo_id = (
                veiculos_zero_km_ids[p.veiculo_idx % len(veiculos_zero_km_ids)]
                if eh_zero_km
                else veiculos_usados_ids[p.veiculo_idx % len(veiculos_usados_ids)]
            )
            cliente_id = clientes_ids[p.cliente_idx % len(clientes_ids)]

            vaga_id: UUID | None = None
            if p.turno_vaga is not None and p.fluxo_destino != "ORCAMENTO":
                vaga_id = _alocar_vaga_disponivel(p.dia_orcamento_idx_util, p.turno_vaga)

            if p.perfil_financeiro in ("ATRASADO_ABERTO", "ATRASADO_PARCIAL"):
                venc_receb = min(t_orc.date() + timedelta(days=3), ontem - timedelta(days=2))
            elif p.perfil_financeiro in ("A_VENCER_ABERTO", "A_VENCER_PARCIAL"):
                venc_receb = hoje + timedelta(days=7 + (num_seq % 10))
            else:
                venc_receb = min(t_orc.date() + timedelta(days=5), ontem)

            hon = Decimal(str(srv["valor_honorario_padrao"]))
            taxa = Decimal(str(srv["valor_taxa_detran_estimada"]))

            venda_id = vendas_service.criar_orcamento(
                cliente_id=cliente_id,
                papel_cliente=p.papel,
                veiculo_id=veiculo_id,
                servico_id=srv["id"],
                agenda_vaga_id=vaga_id,
                valor_honorarios=hon,
                valor_taxas_detran=taxa,
                valor_desconto=p.desconto,
                data_vencimento_recebimento=venc_receb,
                usuario_id=usuario_id,
                ocorrido_em=t_orc,
                conn=conn,
            )

            if p.fluxo_destino == "ORCAMENTO":
                return

            ts_cont = t_orc + timedelta(minutes=45)

            def _contratar_e_conduzir(
                vid: UUID = venda_id,
                tc: datetime = ts_cont,
                srv_row: dict[str, Any] = srv,
            ) -> None:
                os_id = vendas_service.contratar_venda(
                    venda_id=vid,
                    usuario_id=usuario_id,
                    ocorrido_em=tc,
                    conn=conn,
                )

                # Fluxos de cancelamento sem recebimento
                if p.fluxo_destino == "CANCELADO_DOC":
                    ts_canc = min(tc + timedelta(days=1, hours=2), limite_temporal)
                    agendador.agendar(
                        ts_canc,
                        f"cancelar_venda_doc_{num_seq}",
                        lambda v_id=vid, t_x=ts_canc: vendas_service.cancelar_venda_ou_os(
                            venda_id=v_id,
                            motivo_cancelamento=(
                                p.motivo_cancelamento or MotivoCancelamentoVenda.DESISTENCIA_CLIENTE
                            ),
                            usuario_id=usuario_id,
                            ocorrido_em=t_x,
                            conn=conn,
                        ),
                    )
                    return

                if p.fluxo_destino == "CANCELADO_APOS_BAIXA_KIT":
                    ts_dua_etapa = min(tc + timedelta(hours=4), limite_temporal)
                    ts_canc = min(tc + timedelta(days=2, hours=1), limite_temporal)
                    agendador.agendar(
                        ts_dua_etapa,
                        f"os_aguardando_dua_antes_canc_{num_seq}",
                        lambda oid=os_id, t_s=ts_dua_etapa: operacional_service.avancar_status_os(
                            os_id=oid,
                            novo_status=StatusOrdemServico.AGUARDANDO_DUA,
                            usuario_id=usuario_id,
                            ocorrido_em=t_s,
                            observacao="Triagem concluída; aguardando pagamento de taxas",
                            conn=conn,
                        ),
                    )
                    agendador.agendar(
                        ts_canc,
                        f"cancelar_venda_pos_kit_{num_seq}",
                        lambda v_id=vid, t_x=ts_canc: vendas_service.cancelar_venda_ou_os(
                            venda_id=v_id,
                            motivo_cancelamento=(
                                p.motivo_cancelamento
                                or MotivoCancelamentoVenda.DOCUMENTACAO_IRREGULAR
                            ),
                            usuario_id=usuario_id,
                            ocorrido_em=t_x,
                            conn=conn,
                        ),
                    )
                    return

                # Agendamento de recebimentos de clientes conforme perfil financeiro
                def _programar_recebimentos(ts_final_ref: datetime) -> None:
                    if p.perfil_financeiro in ("SEM_BAIXA", "ATRASADO_ABERTO", "A_VENCER_ABERTO"):
                        return

                    ts_sinal = min(tc + timedelta(hours=2), limite_temporal)

                    if p.perfil_financeiro == "PAGO_UNICO":
                        ts_quit = min(ts_final_ref + timedelta(minutes=30), limite_temporal)

                        def _quitar_tudo_cliente(v_id: UUID = vid, tq: datetime = ts_quit) -> None:
                            titulos = financeiro_service.listar_titulos(
                                conn=conn,
                                origem_tipo=OrigemTitulo.VENDA,
                                origem_id=v_id,
                            )
                            for tit in titulos:
                                if tit["situacao"] == "ABERTO" and tit["saldo_aberto"] > 0:
                                    financeiro_service.registrar_baixa(
                                        titulo_id=tit["id"],
                                        valor_pago=tit["saldo_aberto"],
                                        forma_pagamento=p.forma_pgto,
                                        usuario_id=usuario_id,
                                        ocorrido_em=tq,
                                        observacao="Recebimento integral do contrato",
                                        conn=conn,
                                    )

                        agendador.agendar(
                            ts_quit, f"receb_unico_venda_{num_seq}", _quitar_tudo_cliente
                        )

                    elif p.perfil_financeiro == "PAGO_PARCIAL_2X":
                        ts_quit = min(
                            max(
                                ts_final_ref + timedelta(minutes=25), ts_sinal + timedelta(hours=4)
                            ),
                            limite_temporal,
                        )

                        def _pagar_sinal_50(v_id: UUID = vid, ts1: datetime = ts_sinal) -> None:
                            titulos = financeiro_service.listar_titulos(
                                conn=conn,
                                origem_tipo=OrigemTitulo.VENDA,
                                origem_id=v_id,
                            )
                            for tit in titulos:
                                if tit["natureza"] == NaturezaTitulo.HONORARIO_SERVICO.value:
                                    metade = (
                                        Decimal(str(tit["valor_original"])) * Decimal("0.50")
                                    ).quantize(Decimal("0.01"))
                                    financeiro_service.registrar_baixa(
                                        titulo_id=tit["id"],
                                        valor_pago=metade,
                                        forma_pagamento=FormaPagamento.PIX,
                                        usuario_id=usuario_id,
                                        ocorrido_em=ts1,
                                        observacao="Sinal de 50% na contratação",
                                        conn=conn,
                                    )
                                elif tit["natureza"] == NaturezaTitulo.REPASSE_DUA_ENTRADA.value:
                                    financeiro_service.registrar_baixa(
                                        titulo_id=tit["id"],
                                        valor_pago=tit["saldo_aberto"],
                                        forma_pagamento=FormaPagamento.PIX,
                                        usuario_id=usuario_id,
                                        ocorrido_em=ts1,
                                        observacao="Antecipação integral da guia DUA pelo cliente",
                                        conn=conn,
                                    )

                        def _quitar_restante_50(v_id: UUID = vid, ts2: datetime = ts_quit) -> None:
                            titulos = financeiro_service.listar_titulos(
                                conn=conn,
                                origem_tipo=OrigemTitulo.VENDA,
                                origem_id=v_id,
                            )
                            for tit in titulos:
                                if tit["situacao"] == "ABERTO" and tit["saldo_aberto"] > 0:
                                    financeiro_service.registrar_baixa(
                                        titulo_id=tit["id"],
                                        valor_pago=tit["saldo_aberto"],
                                        forma_pagamento=p.forma_pgto,
                                        usuario_id=usuario_id,
                                        ocorrido_em=ts2,
                                        observacao="Quitação final na entrega do documento",
                                        conn=conn,
                                    )

                        agendador.agendar(ts_sinal, f"sinal_50_venda_{num_seq}", _pagar_sinal_50)
                        agendador.agendar(
                            ts_quit, f"quitacao_50_venda_{num_seq}", _quitar_restante_50
                        )

                    elif p.perfil_financeiro in ("ATRASADO_PARCIAL", "A_VENCER_PARCIAL"):

                        def _pagar_sinal_parcial(
                            v_id: UUID = vid, ts1: datetime = ts_sinal
                        ) -> None:
                            titulos = financeiro_service.listar_titulos(
                                conn=conn,
                                origem_tipo=OrigemTitulo.VENDA,
                                origem_id=v_id,
                            )
                            for tit in titulos:
                                if tit["natureza"] == NaturezaTitulo.HONORARIO_SERVICO.value:
                                    sinal = (
                                        Decimal(str(tit["valor_original"])) * Decimal("0.40")
                                    ).quantize(Decimal("0.01"))
                                    financeiro_service.registrar_baixa(
                                        titulo_id=tit["id"],
                                        valor_pago=sinal,
                                        forma_pagamento=FormaPagamento.PIX,
                                        usuario_id=usuario_id,
                                        ocorrido_em=ts1,
                                        observacao="Entrada parcial de 40% dos honorários",
                                        conn=conn,
                                    )

                        agendador.agendar(
                            ts_sinal, f"sinal_parcial_aberto_{num_seq}", _pagar_sinal_parcial
                        )

                if p.fluxo_destino == "ATIVA_AGUARDANDO_DOCUMENTOS":
                    _programar_recebimentos(tc)
                    return

                # Passo 1: AGUARDANDO_DOCUMENTOS -> AGUARDANDO_DUA (baixa automática do kit)
                ts_ag_dua = min(tc + timedelta(hours=3), limite_temporal)
                agendador.agendar(
                    ts_ag_dua,
                    f"os_aguardando_dua_{num_seq}",
                    lambda oid=os_id, t1=ts_ag_dua: operacional_service.avancar_status_os(
                        os_id=oid,
                        novo_status=StatusOrdemServico.AGUARDANDO_DUA,
                        usuario_id=usuario_id,
                        ocorrido_em=t1,
                        observacao="Conferência documental aprovada e kit separado",
                        conn=conn,
                    ),
                )

                if p.fluxo_destino == "ATIVA_AGUARDANDO_DUA":
                    _programar_recebimentos(ts_ag_dua)
                    return

                # Passo 2: Repasse da guia DUA ao Detran-PE (somente se o serviço tem taxa;
                # ex.: 1º Emplacamento tem taxa R$ 0,00 e não gera guia DUA nem título de repasse)
                taxa_estimada = Decimal(str(srv_row["valor_taxa_detran_estimada"]))
                if taxa_estimada > Decimal("0.00"):
                    valor_dua_real = taxa_estimada + p.variacao_dua
                    ts_repasse = min(ts_ag_dua + timedelta(hours=5), limite_temporal)
                    agendador.agendar(
                        ts_repasse,
                        f"os_repasse_dua_{num_seq}",
                        lambda oid=os_id, v_dua=valor_dua_real, tr=ts_repasse: (
                            operacional_service.registrar_repasse_dua(
                                os_id=oid,
                                valor_dua_real=v_dua,
                                forma_pagamento=FormaPagamento.PIX,
                                usuario_id=usuario_id,
                                ocorrido_em=tr,
                                conn=conn,
                            )
                        ),
                    )
                    cursor_ts = ts_repasse
                else:
                    cursor_ts = ts_ag_dua
                exige_vistoria = bool(srv_row["exige_vistoria"])

                # Passo 3 (condicional): EM_VISTORIA quando o serviço exige vistoria
                if exige_vistoria:
                    cursor_ts = min(cursor_ts + timedelta(hours=18), limite_temporal)
                    ts_vist = cursor_ts
                    agendador.agendar(
                        ts_vist,
                        f"os_vistoria_{num_seq}",
                        lambda oid=os_id, tv=ts_vist: operacional_service.avancar_status_os(
                            os_id=oid,
                            novo_status=StatusOrdemServico.EM_VISTORIA,
                            usuario_id=usuario_id,
                            ocorrido_em=tv,
                            observacao="Veículo encaminhado para vistoria credenciada Detran-PE",
                            conn=conn,
                        ),
                    )
                    if p.fluxo_destino == "ATIVA_EM_VISTORIA":
                        _programar_recebimentos(ts_vist)
                        return

                # Passo 4: PROTOCOLADO_DETRAN
                protocolo = f"DETRAN-PE-2026-{10000 + num_seq:05d}"
                cursor_ts = min(cursor_ts + timedelta(hours=20), limite_temporal)
                ts_prot = cursor_ts
                agendador.agendar(
                    ts_prot,
                    f"os_protocolo_{num_seq}",
                    lambda oid=os_id, tp=ts_prot, prot=protocolo: (
                        operacional_service.avancar_status_os(
                            os_id=oid,
                            novo_status=StatusOrdemServico.PROTOCOLADO_DETRAN,
                            numero_protocolo_detran=prot,
                            usuario_id=usuario_id,
                            ocorrido_em=tp,
                            observacao="Processo protocolado junto ao Detran-PE",
                            conn=conn,
                        )
                    ),
                )

                if p.fluxo_destino == "ATIVA_PROTOCOLADO":
                    _programar_recebimentos(ts_prot)
                    return

                # Passo 5 (opcional): PENDENCIA_DETRAN -> retorno para PROTOCOLADO_DETRAN
                if p.motivo_pendencia is not None:
                    cursor_ts = min(cursor_ts + timedelta(days=1, hours=4), limite_temporal)
                    ts_pend = cursor_ts
                    agendador.agendar(
                        ts_pend,
                        f"os_pendencia_{num_seq}",
                        lambda oid=os_id, tpe=ts_pend, mp=p.motivo_pendencia: (
                            operacional_service.avancar_status_os(
                                os_id=oid,
                                novo_status=StatusOrdemServico.PENDENCIA_DETRAN,
                                motivo_pendencia=mp,
                                usuario_id=usuario_id,
                                ocorrido_em=tpe,
                                observacao="Exigência apontada na análise do Detran-PE",
                                conn=conn,
                            )
                        ),
                    )
                    if p.fluxo_destino == "ATIVA_PENDENCIA":
                        _programar_recebimentos(ts_pend)
                        return

                    # Vistoria reprovada só deixa de bloquear o protocolo após nova vistoria.
                    if exige_vistoria and p.motivo_pendencia == (
                        MotivoPendenciaOS.REPROVACAO_VISTORIA
                    ):
                        cursor_ts = min(cursor_ts + timedelta(days=1), limite_temporal)
                        ts_revist = cursor_ts
                        agendador.agendar(
                            ts_revist,
                            f"os_revistoria_{num_seq}",
                            lambda oid=os_id, trv=ts_revist: (
                                operacional_service.avancar_status_os(
                                    os_id=oid,
                                    novo_status=StatusOrdemServico.EM_VISTORIA,
                                    usuario_id=usuario_id,
                                    ocorrido_em=trv,
                                    observacao="Veículo reapresentado para nova vistoria",
                                    conn=conn,
                                )
                            ),
                        )
                        cursor_ts = min(cursor_ts + timedelta(days=1, hours=2), limite_temporal)
                    else:
                        cursor_ts = min(cursor_ts + timedelta(days=2, hours=2), limite_temporal)
                    ts_reprot = cursor_ts
                    agendador.agendar(
                        ts_reprot,
                        f"os_reprotocolo_{num_seq}",
                        lambda oid=os_id, trp=ts_reprot, prot=protocolo: (
                            operacional_service.avancar_status_os(
                                os_id=oid,
                                novo_status=StatusOrdemServico.PROTOCOLADO_DETRAN,
                                numero_protocolo_detran=prot,
                                usuario_id=usuario_id,
                                ocorrido_em=trp,
                                observacao="Pendência sanada e processo reapresentado",
                                conn=conn,
                            )
                        ),
                    )

                # Passo 6: CONCLUIDO respeitando a duração alvo planejada
                alvo_conclusao = datetime.combine(
                    min(tc.date() + timedelta(days=max(1, p.duracao_dias)), ontem),
                    time(16, (num_seq * 11) % 55),
                    tzinfo=TZ_RECIFE,
                )
                ts_concl = min(
                    max(alvo_conclusao, cursor_ts + timedelta(hours=3)),
                    limite_temporal,
                )
                agendador.agendar(
                    ts_concl,
                    f"os_conclusao_{num_seq}",
                    lambda oid=os_id, tco=ts_concl: operacional_service.avancar_status_os(
                        os_id=oid,
                        novo_status=StatusOrdemServico.CONCLUIDO,
                        usuario_id=usuario_id,
                        ocorrido_em=tco,
                        observacao="Documento emitido e disponibilizado ao cliente",
                        conn=conn,
                    ),
                )
                _programar_recebimentos(ts_concl)

            agendador.agendar(ts_cont, f"contratar_venda_{num_seq}", _contratar_e_conduzir)

        agendador.agendar(ts_orc, f"orcamento_venda_{seq_venda}", _executar_plano_venda)

    total_eventos = agendador.executar_todos()

    totais = conn.execute(
        """
        SELECT
            (SELECT COUNT(*) FROM clientes) AS total_clientes,
            (SELECT COUNT(*) FROM veiculos) AS total_veiculos,
            (SELECT COUNT(*) FROM fornecedores) AS total_fornecedores,
            (SELECT COUNT(*) FROM agenda_vagas) AS total_vagas_agenda,
            (SELECT COUNT(*) FROM compras) AS total_compras,
            (SELECT COUNT(*) FROM vendas_contratos) AS total_vendas,
            (SELECT COUNT(*) FROM ordens_servico) AS total_os
        """
    ).fetchone()

    return ResumoSeed(
        usuario_id=usuario_id,
        data_inicio=data_inicio,
        data_fim=ontem,
        eventos_executados=total_eventos,
        total_clientes=int(totais["total_clientes"]),
        total_veiculos=int(totais["total_veiculos"]),
        total_fornecedores=int(totais["total_fornecedores"]),
        total_vagas_agenda=int(totais["total_vagas_agenda"]),
        total_compras=int(totais["total_compras"]),
        total_vendas=int(totais["total_vendas"]),
        total_os=int(totais["total_os"]),
    )


def _resolver_dsn_cli(dsn_arg: str | None, *, usar_producao: bool) -> str:
    if dsn_arg:
        return dsn_arg.strip()
    if usar_producao:
        return get_database_url()
    return (os.getenv("TEST_DATABASE_URL") or DEFAULT_LOCAL_DATABASE_URL).strip()


def _imprimir_validacao_kpis(conn: psycopg.Connection, caminho_sql: Path) -> None:
    consultas = carregar_consultas_sanidade_kpis(caminho_sql)
    print(f"\nValidando {len(consultas)} consultas de sanidade dos KPIs ({caminho_sql.name}):")
    for idx, (titulo, sql) in enumerate(consultas, start=1):
        linhas = conn.execute(sql).fetchall()
        if not linhas:
            raise RuntimeError(f"Consulta vazia no {titulo}")
        print(f"  [{idx:02d}/10] {titulo} -> {len(linhas)} linha(s) retornada(s)")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Popula massa histórica realista (75 dias) chamando exclusivamente "
            "a camada de services do ERP Despachante Detran-PE."
        )
    )
    parser.add_argument(
        "--dsn",
        help="DSN PostgreSQL explícita (padrão: TEST_DATABASE_URL / Docker local 5433).",
    )
    parser.add_argument(
        "--producao",
        action="store_true",
        help="Autoriza execução no banco remoto configurado em DATABASE_URL / secrets.toml.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Executa toda a carga e validação dos 10 KPIs em transação com ROLLBACK ao final.",
    )
    parser.add_argument(
        "--sem-validar-kpis",
        action="store_true",
        help="Pula a execução automática de tests/sql/sanity_kpis_2va.sql após o seed.",
    )
    parser.add_argument(
        "--reset-local",
        action="store_true",
        help=(
            "Recria o schema local (migrations 001-007 + smoke) antes do seed "
            "(bloqueado em produção)."
        ),
    )
    args = parser.parse_args()

    if args.reset_local and args.producao:
        raise RuntimeError("A flag --reset-local é proibida em conjunto com --producao.")

    dsn = _resolver_dsn_cli(args.dsn, usar_producao=args.producao)
    validar_destino_conexao(dsn, permitir_producao=args.producao)

    if args.reset_local:
        validar_destino_conexao(dsn, permitir_producao=False)
        from scripts.aplicar_migrations_local import aplicar_e_validar

        aplicar_e_validar(dsn=dsn, reset=True)

    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        conn.execute("SET TIME ZONE 'America/Recife'")
        conn.commit()

        with conn.transaction(force_rollback=args.dry_run):
            resumo = executar_seed_historico(conn)
            print(
                f"Carga histórica concluída ({resumo.data_inicio} a {resumo.data_fim}) | "
                f"Eventos: {resumo.eventos_executados} | "
                f"Clientes: {resumo.total_clientes} | Veículos: {resumo.total_veiculos} | "
                f"Fornecedores: {resumo.total_fornecedores} | Vagas: {resumo.total_vagas_agenda} | "
                f"Compras: {resumo.total_compras} | Vendas: {resumo.total_vendas} | "
                f"OS: {resumo.total_os}"
            )
            if not args.sem_validar_kpis and SANITY_SQL_DEFAULT_PATH.exists():
                _imprimir_validacao_kpis(conn, SANITY_SQL_DEFAULT_PATH)
            if args.dry_run:
                print("Modo --dry-run ativo: transação revertida (ROLLBACK) com sucesso.")


if __name__ == "__main__":
    main()
