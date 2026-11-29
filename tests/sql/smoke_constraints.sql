-- tests/sql/smoke_constraints.sql
-- Rode no Postgres Docker local DEPOIS das migrations 001-005.
-- Tudo termina em ROLLBACK (não deixa dados). Esperado ao final: "SMOKE OK".

BEGIN;

CREATE FUNCTION pg_temp.deve_falhar(rotulo TEXT, comando TEXT) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
    rejeitado BOOLEAN := FALSE;
BEGIN
    BEGIN
        EXECUTE comando;
    EXCEPTION WHEN OTHERS THEN
        rejeitado := TRUE;
    END;
    IF NOT rejeitado THEN
        RAISE EXCEPTION 'FALHA: "%" deveria ter sido rejeitado pelo banco', rotulo;
    END IF;
    RAISE NOTICE 'ok: % foi rejeitado', rotulo;
END $$;

-- ===== Dados válidos de base =====
INSERT INTO usuarios (id, email, nome, perfil)
VALUES ('00000000-0000-0000-0000-0000000000a1', 'smoke@teste.com', 'Smoke', 'ADMIN');
INSERT INTO clientes (id, tipo_pessoa, cpf_cnpj, nome_razao_social, telefone, criado_por)
VALUES ('00000000-0000-0000-0000-0000000000c1', 'PF', '52998224725', 'Cliente Smoke', '81999990000',
        '00000000-0000-0000-0000-0000000000a1');
INSERT INTO veiculos (id, chassi, marca_modelo, criado_por)
VALUES ('00000000-0000-0000-0000-0000000000b1', '9BWZZZ377VT004251', 'Modelo Smoke',
        '00000000-0000-0000-0000-0000000000a1');
INSERT INTO veiculos (chassi, marca_modelo, criado_por)
VALUES ('9BWZZZ377VT004250', 'Outro Smoke', '00000000-0000-0000-0000-0000000000a1');
INSERT INTO catalogo_servicos (id, nome, valor_honorario_padrao, valor_taxa_detran_estimada, sla_dias_corridos, criado_por)
VALUES ('00000000-0000-0000-0000-0000000000d1', 'Servico Smoke', 100, 50, 5, '00000000-0000-0000-0000-0000000000a1');
INSERT INTO insumos (id, nome, categoria, unidade_medida, localizacao, criado_por)
VALUES ('00000000-0000-0000-0000-0000000000e1', 'Insumo Smoke', 'Papelaria', 'un', 'Armário',
        '00000000-0000-0000-0000-0000000000a1');
INSERT INTO fornecedores (id, nome_fantasia, criado_por)
VALUES ('00000000-0000-0000-0000-0000000000f1', 'Fornecedor Smoke', '00000000-0000-0000-0000-0000000000a1');

INSERT INTO compras (id, compra_avulsa, local_compra_avulsa, data_vencimento, usuario_id, ocorrido_em)
VALUES ('00000000-0000-0000-0000-000000000101', TRUE, 'Papelaria do Centro', CURRENT_DATE,
        '00000000-0000-0000-0000-0000000000a1', NOW());
INSERT INTO itens_compra (compra_id, insumo_id, quantidade, custo_unitario)
VALUES ('00000000-0000-0000-0000-000000000101', '00000000-0000-0000-0000-0000000000e1', 10, 2.5);

-- ===== Cadastros =====
SELECT pg_temp.deve_falhar('CPF de PF com 14 dígitos', $q$
    INSERT INTO clientes (tipo_pessoa, cpf_cnpj, nome_razao_social, telefone, criado_por)
    VALUES ('PF', '12345678901234', 'X', '1', '00000000-0000-0000-0000-0000000000a1') $q$);
SELECT pg_temp.deve_falhar('placa fora do padrão regex (1234567)', $q$
    INSERT INTO veiculos (chassi, placa, marca_modelo, criado_por)
    VALUES ('9BWZZZ377VT004999', '1234567', 'X', '00000000-0000-0000-0000-0000000000a1') $q$);
SELECT pg_temp.deve_falhar('e-mail com maiúsculas', $q$
    INSERT INTO usuarios (email, nome, perfil) VALUES ('MAIUSCULO@X.COM', 'x', 'ADMIN') $q$);

-- ===== Compras e estoque =====
SELECT pg_temp.deve_falhar('compra avulsa com fornecedor', $q$
    INSERT INTO compras (compra_avulsa, local_compra_avulsa, fornecedor_id, data_vencimento, usuario_id, ocorrido_em)
    VALUES (TRUE, 'Loja', '00000000-0000-0000-0000-0000000000f1', CURRENT_DATE,
            '00000000-0000-0000-0000-0000000000a1', NOW()) $q$);
SELECT pg_temp.deve_falhar('compra com fornecedor e local_compra_avulsa preenchido', $q$
    INSERT INTO compras (compra_avulsa, local_compra_avulsa, fornecedor_id, data_vencimento, usuario_id, ocorrido_em)
    VALUES (FALSE, 'Loja', '00000000-0000-0000-0000-0000000000f1', CURRENT_DATE,
            '00000000-0000-0000-0000-0000000000a1', NOW()) $q$);
SELECT pg_temp.deve_falhar('insumo duplicado na mesma compra', $q$
    INSERT INTO itens_compra (compra_id, insumo_id, quantidade, custo_unitario)
    VALUES ('00000000-0000-0000-0000-000000000101', '00000000-0000-0000-0000-0000000000e1', 5, 2.5) $q$);
SELECT pg_temp.deve_falhar('compra à vista sem forma de pagamento', $q$
    INSERT INTO compras (fornecedor_id, pago_a_vista, data_vencimento, usuario_id, ocorrido_em)
    VALUES ('00000000-0000-0000-0000-0000000000f1', TRUE, CURRENT_DATE,
            '00000000-0000-0000-0000-0000000000a1', NOW()) $q$);
SELECT pg_temp.deve_falhar('movimentação com aritmética de saldo errada', $q$
    INSERT INTO movimentacoes_estoque (insumo_id, tipo, quantidade, custo_unitario_momento, saldo_anterior,
        saldo_posterior, origem_tipo, origem_id, usuario_id, ocorrido_em)
    VALUES ('00000000-0000-0000-0000-0000000000e1', 'ENTRADA_COMPRA', 10, 2.5, 0, 99, 'COMPRA',
            '00000000-0000-0000-0000-000000000101', '00000000-0000-0000-0000-0000000000a1', NOW()) $q$);
SELECT pg_temp.deve_falhar('ajuste de inventário sem motivo', $q$
    INSERT INTO movimentacoes_estoque (insumo_id, tipo, quantidade, custo_unitario_momento, saldo_anterior,
        saldo_posterior, origem_tipo, usuario_id, ocorrido_em)
    VALUES ('00000000-0000-0000-0000-0000000000e1', 'AJUSTE_ENTRADA', 1, 2.5, 0, 1, 'MANUAL',
            '00000000-0000-0000-0000-0000000000a1', NOW()) $q$);
SELECT pg_temp.deve_falhar('saída operacional com origem MANUAL', $q$
    INSERT INTO movimentacoes_estoque (insumo_id, tipo, quantidade, custo_unitario_momento, saldo_anterior,
        saldo_posterior, origem_tipo, usuario_id, ocorrido_em)
    VALUES ('00000000-0000-0000-0000-0000000000e1', 'SAIDA_OPERACIONAL', 1, 2.5, 5, 4, 'MANUAL',
            '00000000-0000-0000-0000-0000000000a1', NOW()) $q$);

INSERT INTO movimentacoes_estoque (insumo_id, tipo, quantidade, custo_unitario_momento, saldo_anterior,
    saldo_posterior, origem_tipo, origem_id, usuario_id, ocorrido_em)
VALUES ('00000000-0000-0000-0000-0000000000e1', 'ENTRADA_COMPRA', 10, 2.5, 0, 10, 'COMPRA',
        '00000000-0000-0000-0000-000000000101', '00000000-0000-0000-0000-0000000000a1', NOW());

SELECT pg_temp.deve_falhar('UPDATE em ledger de estoque', $q$ UPDATE movimentacoes_estoque SET motivo = 'x' $q$);
SELECT pg_temp.deve_falhar('DELETE em ledger de estoque', $q$ DELETE FROM movimentacoes_estoque $q$);
SELECT pg_temp.deve_falhar('TRUNCATE em ledger de estoque', $q$ TRUNCATE movimentacoes_estoque $q$);

UPDATE compras SET status = 'CONFIRMADA', confirmado_em = NOW(), valor_total = 25
WHERE id = '00000000-0000-0000-0000-000000000101';
SELECT pg_temp.deve_falhar('item inserido em compra já confirmada', $q$
    INSERT INTO itens_compra (compra_id, insumo_id, quantidade, custo_unitario)
    VALUES ('00000000-0000-0000-0000-000000000101', '00000000-0000-0000-0000-0000000000e1', 1, 1) $q$);

-- ===== Vendas e OS =====
SELECT pg_temp.deve_falhar('desconto maior que honorários', $q$
    INSERT INTO vendas_contratos (cliente_id, veiculo_id, servico_id, valor_honorarios, valor_taxas_detran,
        valor_desconto, data_vencimento_recebimento, usuario_id, ocorrido_em)
    VALUES ('00000000-0000-0000-0000-0000000000c1', '00000000-0000-0000-0000-0000000000b1',
            '00000000-0000-0000-0000-0000000000d1', 100, 50, 150, CURRENT_DATE,
            '00000000-0000-0000-0000-0000000000a1', NOW()) $q$);

INSERT INTO vendas_contratos (id, cliente_id, papel_cliente, veiculo_id, servico_id, valor_honorarios,
    valor_taxas_detran, valor_desconto, data_vencimento_recebimento, usuario_id, ocorrido_em)
VALUES ('00000000-0000-0000-0000-000000000201', '00000000-0000-0000-0000-0000000000c1', 'COMPRADOR',
        '00000000-0000-0000-0000-0000000000b1', '00000000-0000-0000-0000-0000000000d1', 100, 50, 10,
        CURRENT_DATE, '00000000-0000-0000-0000-0000000000a1', NOW());

SELECT pg_temp.deve_falhar('venda CANCELADA sem motivo', $q$
    UPDATE vendas_contratos SET status_venda = 'CANCELADO', cancelado_em = NOW(),
        cancelado_por = '00000000-0000-0000-0000-0000000000a1'
    WHERE id = '00000000-0000-0000-0000-000000000201' $q$);

UPDATE vendas_contratos SET status_venda = 'CONTRATADO', contratado_em = NOW()
WHERE id = '00000000-0000-0000-0000-000000000201';

INSERT INTO ordens_servico (id, venda_id, status_atual, data_prazo_sla, responsavel_id, ocorrido_em)
VALUES ('00000000-0000-0000-0000-000000000301', '00000000-0000-0000-0000-000000000201',
        'AGUARDANDO_DOCUMENTOS', CURRENT_DATE + 5, '00000000-0000-0000-0000-0000000000a1', NOW());

SELECT pg_temp.deve_falhar('OS em PENDENCIA_DETRAN sem motivo', $q$
    UPDATE ordens_servico SET status_atual = 'PENDENCIA_DETRAN' WHERE id = '00000000-0000-0000-0000-000000000301' $q$);
SELECT pg_temp.deve_falhar('historico_status_os em PENDENCIA_DETRAN sem motivo', $q$
    INSERT INTO historico_status_os (ordem_servico_id, status_anterior, status_novo, usuario_id, ocorrido_em)
    VALUES ('00000000-0000-0000-0000-000000000301', 'AGUARDANDO_DOCUMENTOS', 'PENDENCIA_DETRAN',
            '00000000-0000-0000-0000-0000000000a1', NOW()) $q$);
SELECT pg_temp.deve_falhar('PROTOCOLADO sem número de protocolo', $q$
    UPDATE ordens_servico SET status_atual = 'PROTOCOLADO_DETRAN' WHERE id = '00000000-0000-0000-0000-000000000301' $q$);
SELECT pg_temp.deve_falhar('dua_repassada sem valor_dua_real', $q$
    UPDATE ordens_servico SET dua_repassada = TRUE WHERE id = '00000000-0000-0000-0000-000000000301' $q$);
SELECT pg_temp.deve_falhar('CONCLUIDO sem data_conclusao', $q$
    UPDATE ordens_servico SET status_atual = 'CONCLUIDO', numero_protocolo_detran = 'P1'
    WHERE id = '00000000-0000-0000-0000-000000000301' $q$);

-- ===== Financeiro =====
INSERT INTO titulos_financeiros (id, tipo, natureza, descricao, valor_original, data_vencimento, origem_tipo,
    origem_id, usuario_id, ocorrido_em)
VALUES ('00000000-0000-0000-0000-000000000401', 'RECEITA', 'HONORARIO_SERVICO', 'Smoke', 100, CURRENT_DATE,
        'VENDA', '00000000-0000-0000-0000-000000000201', '00000000-0000-0000-0000-0000000000a1', NOW());

SELECT pg_temp.deve_falhar('título ativo duplicado para a mesma origem e natureza', $q$
    INSERT INTO titulos_financeiros (tipo, natureza, descricao, valor_original, data_vencimento, origem_tipo,
        origem_id, usuario_id, ocorrido_em)
    VALUES ('RECEITA', 'HONORARIO_SERVICO', 'Dup', 100, CURRENT_DATE, 'VENDA',
            '00000000-0000-0000-0000-000000000201', '00000000-0000-0000-0000-0000000000a1', NOW()) $q$);
SELECT pg_temp.deve_falhar('RECEITA com natureza COMPRA_INSUMO', $q$
    INSERT INTO titulos_financeiros (tipo, natureza, descricao, valor_original, data_vencimento, origem_tipo,
        usuario_id, ocorrido_em)
    VALUES ('RECEITA', 'COMPRA_INSUMO', 'X', 10, CURRENT_DATE, 'MANUAL',
            '00000000-0000-0000-0000-0000000000a1', NOW()) $q$);

INSERT INTO baixas_financeiras (titulo_id, valor_pago, forma_pagamento, usuario_id, ocorrido_em)
VALUES ('00000000-0000-0000-0000-000000000401', 60, 'PIX', '00000000-0000-0000-0000-0000000000a1', NOW());

SELECT pg_temp.deve_falhar('baixa acima do saldo (60 + 50 > 100)', $q$
    INSERT INTO baixas_financeiras (titulo_id, valor_pago, forma_pagamento, usuario_id, ocorrido_em)
    VALUES ('00000000-0000-0000-0000-000000000401', 50, 'PIX', '00000000-0000-0000-0000-0000000000a1', NOW()) $q$);
SELECT pg_temp.deve_falhar('UPDATE em baixa financeira', $q$ UPDATE baixas_financeiras SET valor_pago = 1 $q$);

UPDATE titulos_financeiros SET cancelado_em = NOW(), cancelado_por = '00000000-0000-0000-0000-0000000000a1'
WHERE id = '00000000-0000-0000-0000-000000000401';
SELECT pg_temp.deve_falhar('baixa em título cancelado', $q$
    INSERT INTO baixas_financeiras (titulo_id, valor_pago, forma_pagamento, usuario_id, ocorrido_em)
    VALUES ('00000000-0000-0000-0000-000000000401', 10, 'PIX', '00000000-0000-0000-0000-0000000000a1', NOW()) $q$);

DO $$
DECLARE
    v_situacao TEXT;
    v_saldo NUMERIC;
BEGIN
    SELECT situacao, saldo_aberto INTO v_situacao, v_saldo
    FROM vw_titulos_status WHERE id = '00000000-0000-0000-0000-000000000401';
    IF v_situacao <> 'CANCELADO' OR v_saldo <> 0 THEN
        RAISE EXCEPTION 'FALHA: view vw_titulos_status devolveu situacao=% saldo=%', v_situacao, v_saldo;
    END IF;
    RAISE NOTICE 'ok: vw_titulos_status (cancelado => saldo_aberto 0)';
    RAISE NOTICE 'SMOKE OK';
END $$;

ROLLBACK;
