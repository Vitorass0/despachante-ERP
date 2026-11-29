from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest

from src.core.clock import TZ_RECIFE, reset_clock_provider, set_clock_provider
from src.core.exceptions import (
    EntidadeNaoEncontradaError,
    PermissaoNegadaError,
    RegraNegocioError,
)
from src.services.cadastros_service import (
    alterar_status_cliente,
    alterar_status_fornecedor,
    alterar_status_insumo,
    alterar_status_servico,
    alterar_status_veiculo,
    atualizar_cliente,
    atualizar_fornecedor,
    atualizar_insumo,
    atualizar_servico,
    atualizar_veiculo,
    criar_cliente,
    criar_fornecedor,
    criar_insumo,
    criar_servico,
    criar_veiculo,
    definir_materiais_servico,
    listar_clientes,
    listar_fornecedores,
    listar_insumos,
    listar_materiais_servico,
    listar_servicos,
    listar_veiculos,
    obter_cliente,
    obter_veiculo,
)


@pytest.fixture(autouse=True)
def _restaurar_relogio():
    yield
    reset_clock_provider()


def _inserir_usuario(conn, *, perfil: str = "ADMIN", ativo: bool = True) -> dict:
    email = f"cadastros.{perfil.lower()}.{uuid4().hex[:8]}@ufape.edu.br"
    return conn.execute(
        """
        INSERT INTO usuarios (email, nome, perfil, ativo)
        VALUES (%s, %s, %s, %s)
        RETURNING id, email, nome, perfil, ativo
        """,
        (email, f"Usuário {perfil}", perfil, ativo),
    ).fetchone()


class TestClientesIntegracao:
    def test_criar_listar_editar_e_inativar_cliente_com_auditoria(self, db_conn):
        t1 = datetime(2026, 11, 29, 10, 0, 0, tzinfo=TZ_RECIFE)
        t2 = datetime(2026, 11, 29, 11, 30, 0, tzinfo=TZ_RECIFE)
        operador = _inserir_usuario(db_conn, perfil="OPERADOR")

        set_clock_provider(lambda: t1)
        cliente_id = criar_cliente(
            tipo_pessoa="PF",
            cpf_cnpj="529.982.247-25",
            nome_razao_social="  Maria Clara Silva  ",
            telefone="(81) 99999-1111",
            email="  Maria.Silva@GMAIL.COM ",
            cnh=" 01234567890 ",
            usuario_id=operador["id"],
            conn=db_conn,
        )

        salvo = obter_cliente(cliente_id, conn=db_conn)
        assert salvo["cpf_cnpj"] == "52998224725"
        assert salvo["nome_razao_social"] == "Maria Clara Silva"
        assert salvo["email"] == "maria.silva@gmail.com"
        assert salvo["cnh"] == "01234567890"
        assert salvo["ativo"] is True
        assert salvo["criado_por"] == operador["id"]
        assert salvo["atualizado_por"] is None
        assert salvo["atualizado_em"] is None

        # Busca rápida encontra tanto pelo nome quanto pelo CPF com máscara
        assert any(c["id"] == cliente_id for c in listar_clientes(busca="clara", conn=db_conn))
        assert any(c["id"] == cliente_id for c in listar_clientes(busca="529.982", conn=db_conn))

        set_clock_provider(lambda: t2)
        atualizado = atualizar_cliente(
            cliente_id,
            telefone="(81) 98888-2222",
            email=None,
            usuario_id=operador["id"],
            conn=db_conn,
        )
        assert atualizado["telefone"] == "(81) 98888-2222"
        assert atualizado["email"] is None
        assert atualizado["cnh"] == "01234567890"
        assert atualizado["atualizado_por"] == operador["id"]
        assert atualizado["atualizado_em"] == t2

        # Soft delete remove de listar_clientes(apenas_ativos=True)
        inativado = alterar_status_cliente(
            cliente_id,
            ativo=False,
            usuario_id=operador["id"],
            conn=db_conn,
        )
        assert inativado["ativo"] is False
        assert inativado["atualizado_por"] == operador["id"]
        assert inativado["atualizado_em"] == t2

        ativos = listar_clientes(apenas_ativos=True, conn=db_conn)
        todos = listar_clientes(apenas_ativos=False, conn=db_conn)
        assert all(c["id"] != cliente_id for c in ativos)
        assert any(c["id"] == cliente_id and c["ativo"] is False for c in todos)

        reativado = alterar_status_cliente(
            cliente_id,
            ativo=True,
            usuario_id=operador["id"],
            conn=db_conn,
        )
        assert reativado["ativo"] is True
        assert any(c["id"] == cliente_id for c in listar_clientes(apenas_ativos=True, conn=db_conn))

    def test_cliente_cpf_duplicado_lanca_regra_negocio_amigavel(self, db_conn):
        operador = _inserir_usuario(db_conn, perfil="OPERADOR")
        criar_cliente(
            tipo_pessoa="PF",
            cpf_cnpj="529.982.247-25",
            nome_razao_social="Cliente Um",
            telefone="81999990001",
            usuario_id=operador["id"],
            conn=db_conn,
        )

        with pytest.raises(RegraNegocioError, match="CPF/CNPJ"):
            criar_cliente(
                tipo_pessoa="PF",
                cpf_cnpj="52998224725",
                nome_razao_social="Cliente Duplicado",
                telefone="81999990002",
                usuario_id=operador["id"],
                conn=db_conn,
            )

    def test_cliente_pj_valido_e_ator_inativo_bloqueado(self, db_conn):
        admin = _inserir_usuario(db_conn, perfil="ADMIN", ativo=True)
        inativo = _inserir_usuario(db_conn, perfil="OPERADOR", ativo=False)

        pj_id = criar_cliente(
            tipo_pessoa="PJ",
            cpf_cnpj="11.222.333/0001-81",
            nome_razao_social="Locadora Recife LTDA",
            telefone="8133334444",
            usuario_id=admin["id"],
            conn=db_conn,
        )
        assert obter_cliente(pj_id, conn=db_conn)["cpf_cnpj"] == "11222333000181"

        with pytest.raises(PermissaoNegadaError):
            criar_cliente(
                tipo_pessoa="PF",
                cpf_cnpj="111.444.777-35",
                nome_razao_social="Bloqueado",
                telefone="81999990000",
                usuario_id=inativo["id"],
                conn=db_conn,
            )


class TestVeiculosIntegracao:
    def test_cadastrar_dois_veiculos_zero_km_sem_placa_e_sem_renavam(self, db_conn):
        operador = _inserir_usuario(db_conn, perfil="OPERADOR")

        v1 = criar_veiculo(
            chassi="9bw-zzz377 vt004251",
            marca_modelo="VW Polo Track 1.0",
            placa=None,
            renavam=None,
            ano_modelo=2026,
            cor="Branco",
            usuario_id=operador["id"],
            conn=db_conn,
        )
        v2 = criar_veiculo(
            chassi="9bg-zzz377 vt004252",
            marca_modelo="Chevrolet Onix 1.0",
            placa="",
            renavam="",
            ano_modelo=2026,
            cor="Prata",
            usuario_id=operador["id"],
            conn=db_conn,
        )

        veiculo1 = obter_veiculo(v1, conn=db_conn)
        veiculo2 = obter_veiculo(v2, conn=db_conn)
        assert veiculo1["chassi"] == "9BWZZZ377VT004251"
        assert veiculo1["placa"] is None
        assert veiculo1["renavam"] is None
        assert veiculo2["chassi"] == "9BGZZZ377VT004252"
        assert veiculo2["placa"] is None
        assert veiculo2["renavam"] is None

    def test_veiculo_normalizacao_emplacamento_duplicidade_e_soft_delete(self, db_conn):
        t_atual = datetime(2026, 11, 29, 14, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t_atual)
        operador = _inserir_usuario(db_conn, perfil="OPERADOR")

        vid = criar_veiculo(
            chassi="9bw11122233344455",
            marca_modelo="Fiat Argo Drive",
            placa="abc-1d23",
            renavam="012.345.678-90",
            ano_modelo=2025,
            cor="Cinza",
            usuario_id=operador["id"],
            conn=db_conn,
        )
        salvo = obter_veiculo(vid, conn=db_conn)
        assert salvo["placa"] == "ABC1D23"
        assert salvo["renavam"] == "01234567890"
        assert salvo["chassi"] == "9BW11122233344455"

        # Busca tolerante a hífen e minúsculas
        assert any(v["id"] == vid for v in listar_veiculos(busca="abc-1d", conn=db_conn))

        # Duplicidade de chassi, placa e renavam traduzida em RegraNegocioError
        with pytest.raises(RegraNegocioError, match="chassi"):
            criar_veiculo(
                chassi="9BW11122233344455",
                marca_modelo="Outro",
                usuario_id=operador["id"],
                conn=db_conn,
            )
        with pytest.raises(RegraNegocioError, match="placa"):
            criar_veiculo(
                chassi="9BW11122233344456",
                marca_modelo="Outro",
                placa="ABC1D23",
                usuario_id=operador["id"],
                conn=db_conn,
            )
        with pytest.raises(RegraNegocioError, match="Renavam"):
            criar_veiculo(
                chassi="9BW11122233344457",
                marca_modelo="Outro",
                renavam="01234567890",
                usuario_id=operador["id"],
                conn=db_conn,
            )

        atualizado = atualizar_veiculo(
            vid,
            cor="Preto",
            usuario_id=operador["id"],
            conn=db_conn,
        )
        assert atualizado["cor"] == "Preto"
        assert atualizado["atualizado_por"] == operador["id"]
        assert atualizado["atualizado_em"] == t_atual

        alterar_status_veiculo(vid, ativo=False, usuario_id=operador["id"], conn=db_conn)
        assert all(v["id"] != vid for v in listar_veiculos(apenas_ativos=True, conn=db_conn))
        assert any(v["id"] == vid for v in listar_veiculos(apenas_ativos=False, conn=db_conn))


class TestFornecedoresEInsumosIntegracao:
    def test_crud_fornecedor_com_e_sem_documento(self, db_conn):
        operador = _inserir_usuario(db_conn, perfil="OPERADOR")

        f1 = criar_fornecedor(
            nome_fantasia="Papelaria Boa Viagem",
            cnpj_cpf="11.222.333/0001-81",
            telefone="8130001000",
            categoria="Papelaria",
            usuario_id=operador["id"],
            conn=db_conn,
        )
        f2 = criar_fornecedor(
            nome_fantasia="Gráfica do Centro",
            cnpj_cpf=None,
            usuario_id=operador["id"],
            conn=db_conn,
        )
        assert f1 != f2

        with pytest.raises(RegraNegocioError, match="CPF/CNPJ"):
            criar_fornecedor(
                nome_fantasia="Duplicado",
                cnpj_cpf="11222333000181",
                usuario_id=operador["id"],
                conn=db_conn,
            )

        atualizado = atualizar_fornecedor(
            f2,
            categoria="Impressão",
            telefone="81999998888",
            usuario_id=operador["id"],
            conn=db_conn,
        )
        assert atualizado["categoria"] == "Impressão"
        assert atualizado["telefone"] == "81999998888"

        alterar_status_fornecedor(f1, ativo=False, usuario_id=operador["id"], conn=db_conn)
        assert all(f["id"] != f1 for f in listar_fornecedores(apenas_ativos=True, conn=db_conn))
        assert any(f["id"] == f1 for f in listar_fornecedores(apenas_ativos=False, conn=db_conn))

    def test_crud_insumo_preserva_saldo_e_custo_zerados(self, db_conn):
        operador = _inserir_usuario(db_conn, perfil="OPERADOR")
        nome_unico = f"Etiqueta Detran {uuid4().hex[:6]}"

        ins_id = criar_insumo(
            nome=nome_unico,
            categoria="Identificação",
            unidade_medida="un",
            localizacao="Gaveta 2",
            estoque_minimo=Decimal("25"),
            usuario_id=operador["id"],
            conn=db_conn,
        )

        with pytest.raises(RegraNegocioError, match="insumo"):
            criar_insumo(
                nome=nome_unico,
                categoria="Identificação",
                unidade_medida="un",
                localizacao="Gaveta 3",
                usuario_id=operador["id"],
                conn=db_conn,
            )

        editado = atualizar_insumo(
            ins_id,
            localizacao="Armário 3 - Prateleira B",
            estoque_minimo=Decimal("30.50"),
            usuario_id=operador["id"],
            conn=db_conn,
        )
        assert editado["localizacao"] == "Armário 3 - Prateleira B"
        assert editado["estoque_minimo"] == Decimal("30.50")
        assert editado["saldo_atual"] == Decimal("0.00")
        assert editado["custo_medio_atual"] == Decimal("0.0000")

        alterar_status_insumo(ins_id, ativo=False, usuario_id=operador["id"], conn=db_conn)
        assert all(i["id"] != ins_id for i in listar_insumos(apenas_ativos=True, conn=db_conn))
        assert any(i["id"] == ins_id for i in listar_insumos(apenas_ativos=False, conn=db_conn))


class TestCatalogoServicosEMateriaisIntegracao:
    def test_operador_bloqueado_em_qualquer_escrita_no_catalogo(self, db_conn):
        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        operador = _inserir_usuario(db_conn, perfil="OPERADOR")

        srv_id = criar_servico(
            nome=f"Vistoria Especial {uuid4().hex[:6]}",
            valor_honorario_padrao=Decimal("180.00"),
            valor_taxa_detran_estimada=Decimal("95.00"),
            sla_dias_corridos=4,
            exige_vistoria=True,
            usuario_id=admin["id"],
            conn=db_conn,
        )

        # Operador pode listar, mas nunca criar, editar, inativar ou alterar kit
        assert any(s["id"] == srv_id for s in listar_servicos(apenas_ativos=True, conn=db_conn))

        with pytest.raises(PermissaoNegadaError):
            criar_servico(
                nome="Serviço Proibido",
                valor_honorario_padrao=Decimal("100.00"),
                valor_taxa_detran_estimada=Decimal("50.00"),
                sla_dias_corridos=2,
                usuario_id=operador["id"],
                conn=db_conn,
            )

        with pytest.raises(PermissaoNegadaError):
            atualizar_servico(
                srv_id,
                valor_honorario_padrao=Decimal("999.00"),
                usuario_id=operador["id"],
                conn=db_conn,
            )

        with pytest.raises(PermissaoNegadaError):
            alterar_status_servico(
                srv_id,
                ativo=False,
                usuario_id=operador["id"],
                conn=db_conn,
            )

        with pytest.raises(PermissaoNegadaError):
            definir_materiais_servico(
                srv_id,
                [],
                usuario_id=operador["id"],
                conn=db_conn,
            )

    def test_admin_gerencia_servico_e_kit_materiais_com_atomicidade(self, db_conn):
        t1 = datetime(2026, 11, 29, 15, 0, 0, tzinfo=TZ_RECIFE)
        set_clock_provider(lambda: t1)
        admin = _inserir_usuario(db_conn, perfil="ADMIN")

        ins1 = criar_insumo(
            nome=f"Capa Kit {uuid4().hex[:6]}",
            categoria="Papelaria",
            unidade_medida="un",
            localizacao="Prateleira 1",
            usuario_id=admin["id"],
            conn=db_conn,
        )
        ins2 = criar_insumo(
            nome=f"Folha Kit {uuid4().hex[:6]}",
            categoria="Papelaria",
            unidade_medida="folha",
            localizacao="Prateleira 1",
            usuario_id=admin["id"],
            conn=db_conn,
        )
        ins_inativo = criar_insumo(
            nome=f"Inativo Kit {uuid4().hex[:6]}",
            categoria="Papelaria",
            unidade_medida="un",
            localizacao="Prateleira 1",
            usuario_id=admin["id"],
            conn=db_conn,
        )
        alterar_status_insumo(ins_inativo, ativo=False, usuario_id=admin["id"], conn=db_conn)

        srv_id = criar_servico(
            nome=f"Alteração de Características {uuid4().hex[:6]}",
            descricao="Regularização no Detran-PE",
            valor_honorario_padrao=Decimal("320.00"),
            valor_taxa_detran_estimada=Decimal("210.00"),
            sla_dias_corridos=12,
            exige_vistoria=True,
            usuario_id=admin["id"],
            conn=db_conn,
        )

        kit = definir_materiais_servico(
            srv_id,
            [
                {"insumo_id": ins1, "quantidade_padrao": Decimal("1.00")},
                {"insumo_id": ins2, "quantidade_padrao": Decimal("15.00")},
            ],
            usuario_id=admin["id"],
            conn=db_conn,
        )
        assert len(kit) == 2
        assert {item["insumo_id"]: item["quantidade_padrao"] for item in kit} == {
            ins1: Decimal("1.00"),
            ins2: Decimal("15.00"),
        }

        # Erro ao tentar incluir insumo inativo ou duplicado não corrompe o kit anterior
        with pytest.raises(RegraNegocioError):
            definir_materiais_servico(
                srv_id,
                [
                    {"insumo_id": ins1, "quantidade_padrao": Decimal("2.00")},
                    {"insumo_id": ins_inativo, "quantidade_padrao": Decimal("1.00")},
                ],
                usuario_id=admin["id"],
                conn=db_conn,
            )

        with pytest.raises(RegraNegocioError):
            definir_materiais_servico(
                srv_id,
                [
                    {"insumo_id": ins1, "quantidade_padrao": Decimal("1.00")},
                    {"insumo_id": ins1, "quantidade_padrao": Decimal("2.00")},
                ],
                usuario_id=admin["id"],
                conn=db_conn,
            )

        kit_atual = listar_materiais_servico(srv_id, conn=db_conn)
        assert len(kit_atual) == 2
        assert {item["insumo_id"]: item["quantidade_padrao"] for item in kit_atual} == {
            ins1: Decimal("1.00"),
            ins2: Decimal("15.00"),
        }

        # Edição e soft delete do serviço
        atualizado = atualizar_servico(
            srv_id,
            valor_honorario_padrao=Decimal("350.00"),
            exige_vistoria=False,
            usuario_id=admin["id"],
            conn=db_conn,
        )
        assert atualizado["valor_honorario_padrao"] == Decimal("350.00")
        assert atualizado["exige_vistoria"] is False
        assert atualizado["atualizado_por"] == admin["id"]
        assert atualizado["atualizado_em"] == t1

        alterar_status_servico(srv_id, ativo=False, usuario_id=admin["id"], conn=db_conn)
        assert all(s["id"] != srv_id for s in listar_servicos(apenas_ativos=True, conn=db_conn))
        assert any(s["id"] == srv_id for s in listar_servicos(apenas_ativos=False, conn=db_conn))

    def test_entidade_inexistente_lanca_entidade_nao_encontrada(self, db_conn):
        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        with pytest.raises(EntidadeNaoEncontradaError):
            obter_cliente(uuid4(), conn=db_conn)
        with pytest.raises(EntidadeNaoEncontradaError):
            atualizar_veiculo(uuid4(), cor="Azul", usuario_id=admin["id"], conn=db_conn)

    def test_escrita_limpa_cache_da_ui_apos_commit(self, db_conn):
        operador = _inserir_usuario(db_conn, perfil="OPERADOR")
        with patch("src.services.cadastros_service.st.cache_data.clear") as mock_clear:
            criar_cliente(
                tipo_pessoa="PF",
                cpf_cnpj="123.456.789-09",
                nome_razao_social="Cache Teste",
                telefone="81999997777",
                usuario_id=operador["id"],
                conn=db_conn,
            )
            mock_clear.assert_called_once_with()

    def test_materiais_invalidos_e_limpeza_ano_modelo_veiculo(self, db_conn):
        admin = _inserir_usuario(db_conn, perfil="ADMIN")
        vid = criar_veiculo(
            chassi="9BWZZZ377VT008888",
            marca_modelo="Fiat Mobi",
            ano_modelo=2025,
            usuario_id=admin["id"],
            conn=db_conn,
        )
        atualizado = atualizar_veiculo(
            vid,
            ano_modelo=None,
            usuario_id=admin["id"],
            conn=db_conn,
        )
        assert atualizado["ano_modelo"] is None

        srv_id = criar_servico(
            nome=f"Serviço Limpeza {uuid4().hex[:6]}",
            valor_honorario_padrao=Decimal("100.00"),
            valor_taxa_detran_estimada=Decimal("50.00"),
            sla_dias_corridos=3,
            usuario_id=admin["id"],
            conn=db_conn,
        )
        with pytest.raises(RegraNegocioError, match="materiais"):
            definir_materiais_servico(
                srv_id,
                None,  # type: ignore[arg-type]
                usuario_id=admin["id"],
                conn=db_conn,
            )
