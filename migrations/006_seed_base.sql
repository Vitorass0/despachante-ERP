-- 006_seed_base.sql
-- Cadastros iniciais: allowlist de usuários, catálogo de serviços, insumos e kits de materiais.
-- Ajuste os valores de honorários/taxas/SLA e os e-mails comentados antes de rodar em produção.

INSERT INTO usuarios (email, nome, perfil) VALUES
    ('vitor.assantos@ufape.edu.br', 'Vítor Silvestre', 'ADMIN'),
    ('seed@sistema.local', 'Carga histórica (seed)', 'ADMIN');

-- Descomente e ajuste o e-mail do professor (ADMIN para testar todas as funcionalidades na avaliação):
-- INSERT INTO usuarios (email, nome, perfil) VALUES ('assuero.ximenes@ufape.edu.br', 'Prof. Assuero Fonseca Ximenes', 'ADMIN');
-- Descomente com uma segunda conta Google sua para demonstrar restrição de acesso (RBAC) na apresentação:
-- INSERT INTO usuarios (email, nome, perfil) VALUES ('sua.segunda.conta@gmail.com', 'Operador Demonstração', 'OPERADOR');

INSERT INTO catalogo_servicos
    (nome, descricao, valor_honorario_padrao, valor_taxa_detran_estimada, sla_dias_corridos, exige_vistoria, criado_por)
SELECT v.nome, v.descricao, v.honorario, v.taxa, v.sla, v.vistoria, u.id
FROM (VALUES
    ('Transferência de Propriedade', 'ATPV-e, vistoria, guia de taxas e protocolo da transferência', 250.00, 180.00, 10, TRUE),
    ('Licenciamento Anual (CRLV-e)', 'Quitação de débitos e emissão do licenciamento anual', 80.00, 120.00, 3, FALSE),
    ('1º Emplacamento / Registro', 'Registro inicial de veículo novo e emplacamento', 220.00, 200.00, 7, FALSE),
    ('2ª Via de CRV/CRLV', 'Emissão de segunda via do documento do veículo', 120.00, 90.00, 5, FALSE),
    ('Baixa de Gravame', 'Baixa de alienação fiduciária junto ao Detran', 150.00, 60.00, 5, FALSE),
    ('Comunicação de Venda', 'Comunicação de venda do veículo ao Detran', 60.00, 45.00, 2, FALSE)
) AS v(nome, descricao, honorario, taxa, sla, vistoria)
CROSS JOIN (SELECT id FROM usuarios WHERE email = 'vitor.assantos@ufape.edu.br') AS u;

-- Papel A4 controlado em "folha" (ex.: 1 resma comprada = 500 folhas; mínimo = 1500 folhas)
INSERT INTO insumos (nome, categoria, unidade_medida, localizacao, estoque_minimo, criado_por)
SELECT v.nome, v.categoria, v.unidade, v.loc, v.minimo, u.id
FROM (VALUES
    ('Capa de processo', 'Papelaria', 'un', 'Armário 1 - Prateleira A', 20.00),
    ('Papel A4 75g', 'Papelaria', 'folha', 'Armário 1 - Prateleira B', 1500.00),
    ('Envelope pardo A4', 'Papelaria', 'un', 'Armário 1 - Prateleira A', 30.00),
    ('Pasta suspensa', 'Papelaria', 'un', 'Armário 2 - Prateleira A', 15.00),
    ('Toner impressora', 'Informática', 'un', 'Armário 2 - Prateleira B', 1.00),
    ('Caneta esferográfica', 'Papelaria', 'un', 'Gaveta 1', 10.00)
) AS v(nome, categoria, unidade, loc, minimo)
CROSS JOIN (SELECT id FROM usuarios WHERE email = 'vitor.assantos@ufape.edu.br') AS u;

-- Kit de materiais consumidos automaticamente por serviço
INSERT INTO materiais_do_servico (servico_id, insumo_id, quantidade_padrao)
SELECT s.id, i.id, r.qtd
FROM (VALUES
    ('Transferência de Propriedade', 'Capa de processo', 1.00),
    ('Transferência de Propriedade', 'Envelope pardo A4', 1.00),
    ('Transferência de Propriedade', 'Pasta suspensa', 1.00),
    ('Transferência de Propriedade', 'Papel A4 75g', 25.00),
    ('Licenciamento Anual (CRLV-e)', 'Papel A4 75g', 5.00),
    ('1º Emplacamento / Registro', 'Capa de processo', 1.00),
    ('1º Emplacamento / Registro', 'Envelope pardo A4', 1.00),
    ('1º Emplacamento / Registro', 'Papel A4 75g', 25.00),
    ('2ª Via de CRV/CRLV', 'Capa de processo', 1.00),
    ('2ª Via de CRV/CRLV', 'Papel A4 75g', 10.00),
    ('Baixa de Gravame', 'Capa de processo', 1.00),
    ('Baixa de Gravame', 'Papel A4 75g', 10.00),
    ('Comunicação de Venda', 'Papel A4 75g', 5.00)
) AS r(servico, insumo, qtd)
JOIN catalogo_servicos s ON s.nome = r.servico
JOIN insumos i ON i.nome = r.insumo;
