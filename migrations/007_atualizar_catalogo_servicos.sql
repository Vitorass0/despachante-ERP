-- 007_atualizar_catalogo_servicos.sql
-- Tabela de preços vigente do escritório (honorários e taxa Detran estimada por serviço).
-- Idempotente: UPDATE por nome do serviço; pode ser reaplicado sem efeito colateral.
-- Não altera vendas já contratadas (valores nelas ficam congelados em vendas_contratos).
--
--   Serviço                         Honorário    Taxa Detran est.
--   Transferência de Propriedade    150,00       180,00 (inalterada)
--   Licenciamento Anual (CRLV-e)    150,00       120,00 (inalterada)
--   1º Emplacamento / Registro      120,00       0,00   (taxa recolhida pela concessionária/fabricante)
--   2ª Via de CRV/CRLV              150,00       90,00  (inalterada)
--   Baixa de Gravame                150,00       130,00
--   Comunicação de Venda            150,00       45,00  (inalterada)

UPDATE catalogo_servicos AS c
SET valor_honorario_padrao = v.honorario,
    valor_taxa_detran_estimada = v.taxa
FROM (VALUES
    ('Transferência de Propriedade', 150.00, 180.00),
    ('Licenciamento Anual (CRLV-e)', 150.00, 120.00),
    ('1º Emplacamento / Registro', 120.00, 0.00),
    ('2ª Via de CRV/CRLV', 150.00, 90.00),
    ('Baixa de Gravame', 150.00, 130.00),
    ('Comunicação de Venda', 150.00, 45.00)
) AS v(nome, honorario, taxa)
WHERE c.nome = v.nome;

DO $$
DECLARE
    atualizados INTEGER;
BEGIN
    SELECT COUNT(*) INTO atualizados
    FROM catalogo_servicos
    WHERE (nome, valor_honorario_padrao, valor_taxa_detran_estimada) IN (
        ('Transferência de Propriedade', 150.00, 180.00),
        ('Licenciamento Anual (CRLV-e)', 150.00, 120.00),
        ('1º Emplacamento / Registro', 120.00, 0.00),
        ('2ª Via de CRV/CRLV', 150.00, 90.00),
        ('Baixa de Gravame', 150.00, 130.00),
        ('Comunicação de Venda', 150.00, 45.00)
    );
    IF atualizados <> 6 THEN
        RAISE EXCEPTION 'Migration 007: esperado 6 serviços atualizados no catálogo, obtido %. '
            'Verifique se o seed 006 foi aplicado.', atualizados;
    END IF;
END $$;
