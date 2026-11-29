-- 001_cadastros_auth.sql
-- Acesso (allowlist Google) e cadastros base. Nunca edite migration já aplicada: crie a 007_...

CREATE TABLE usuarios (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT NOT NULL UNIQUE CHECK (email = lower(email)),
    nome TEXT NOT NULL,
    google_sub TEXT UNIQUE,
    perfil VARCHAR(15) NOT NULL CHECK (perfil IN ('ADMIN', 'OPERADOR')),
    ativo BOOLEAN NOT NULL DEFAULT TRUE,
    ultimo_login_em TIMESTAMPTZ,
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- CPF/CNPJ armazenado somente com dígitos (evita duplicidade por máscara)
CREATE TABLE clientes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tipo_pessoa CHAR(2) NOT NULL CHECK (tipo_pessoa IN ('PF', 'PJ')),
    cpf_cnpj VARCHAR(14) NOT NULL UNIQUE,
    nome_razao_social TEXT NOT NULL,
    telefone VARCHAR(20) NOT NULL,
    email TEXT CHECK (email IS NULL OR email = lower(email)),
    cnh VARCHAR(20),
    ativo BOOLEAN NOT NULL DEFAULT TRUE,
    criado_por UUID NOT NULL REFERENCES usuarios(id),
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    atualizado_por UUID REFERENCES usuarios(id),
    atualizado_em TIMESTAMPTZ,
    CONSTRAINT chk_cliente_cpf_cnpj CHECK (
        (tipo_pessoa = 'PF' AND cpf_cnpj ~ '^\d{11}$')
        OR (tipo_pessoa = 'PJ' AND cpf_cnpj ~ '^\d{14}$')
    )
);

-- Veículo desacoplado de cliente (suporta Transferência e 1º Emplacamento sem placa/renavam)
CREATE TABLE veiculos (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    chassi VARCHAR(25) NOT NULL UNIQUE CHECK (chassi ~ '^[A-Z0-9]{5,25}$'),
    placa VARCHAR(7) CHECK (placa IS NULL OR placa ~ '^[A-Z]{3}[0-9][A-Z0-9][0-9]{2}$'),
    renavam VARCHAR(11) CHECK (renavam IS NULL OR renavam ~ '^\d{9,11}$'),
    marca_modelo TEXT NOT NULL,
    ano_modelo INT CHECK (ano_modelo >= 1950 AND ano_modelo <= 2100),
    cor VARCHAR(30),
    ativo BOOLEAN NOT NULL DEFAULT TRUE,
    criado_por UUID NOT NULL REFERENCES usuarios(id),
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    atualizado_por UUID REFERENCES usuarios(id),
    atualizado_em TIMESTAMPTZ
);
CREATE UNIQUE INDEX uq_veiculos_placa ON veiculos (placa) WHERE placa IS NOT NULL;
CREATE UNIQUE INDEX uq_veiculos_renavam ON veiculos (renavam) WHERE renavam IS NOT NULL;

-- valor_taxa_detran_estimada = bucket de repasses (DUA/taxas), nunca receita do escritório
CREATE TABLE catalogo_servicos (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    nome TEXT NOT NULL UNIQUE,
    descricao TEXT,
    valor_honorario_padrao NUMERIC(12,2) NOT NULL CHECK (valor_honorario_padrao >= 0),
    valor_taxa_detran_estimada NUMERIC(12,2) NOT NULL CHECK (valor_taxa_detran_estimada >= 0),
    sla_dias_corridos INT NOT NULL CHECK (sla_dias_corridos > 0),
    exige_vistoria BOOLEAN NOT NULL DEFAULT TRUE,
    ativo BOOLEAN NOT NULL DEFAULT TRUE,
    criado_por UUID NOT NULL REFERENCES usuarios(id),
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    atualizado_por UUID REFERENCES usuarios(id),
    atualizado_em TIMESTAMPTZ
);

CREATE TABLE fornecedores (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    nome_fantasia TEXT NOT NULL,
    cnpj_cpf VARCHAR(14) UNIQUE CHECK (cnpj_cpf IS NULL OR cnpj_cpf ~ '^(\d{11}|\d{14})$'),
    telefone VARCHAR(20),
    categoria VARCHAR(50),
    ativo BOOLEAN NOT NULL DEFAULT TRUE,
    criado_por UUID NOT NULL REFERENCES usuarios(id),
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    atualizado_por UUID REFERENCES usuarios(id),
    atualizado_em TIMESTAMPTZ
);

-- saldo_atual e custo_medio_atual são desnormalizações intencionais mantidas em transação
CREATE TABLE insumos (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    nome TEXT NOT NULL UNIQUE,
    categoria VARCHAR(50) NOT NULL,
    unidade_medida VARCHAR(15) NOT NULL,
    localizacao VARCHAR(60) NOT NULL,
    saldo_atual NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (saldo_atual >= 0),
    estoque_minimo NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (estoque_minimo >= 0),
    custo_medio_atual NUMERIC(14,4) NOT NULL DEFAULT 0 CHECK (custo_medio_atual >= 0),
    ativo BOOLEAN NOT NULL DEFAULT TRUE,
    criado_por UUID NOT NULL REFERENCES usuarios(id),
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    atualizado_por UUID REFERENCES usuarios(id),
    atualizado_em TIMESTAMPTZ
);

-- Kit padrão de materiais consumidos automaticamente por cada serviço (baixa automática na OS)
CREATE TABLE materiais_do_servico (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    servico_id UUID NOT NULL REFERENCES catalogo_servicos(id),
    insumo_id UUID NOT NULL REFERENCES insumos(id),
    quantidade_padrao NUMERIC(12,2) NOT NULL CHECK (quantidade_padrao > 0),
    UNIQUE (servico_id, insumo_id)
);
CREATE INDEX idx_mat_servico_insumo ON materiais_do_servico (insumo_id);
