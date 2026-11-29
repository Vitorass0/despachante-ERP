-- 005_triggers_rls_security.sql

-- 1) Imutabilidade real dos 3 ledgers (UPDATE, DELETE e TRUNCATE bloqueados)
CREATE FUNCTION fn_bloquear_mutacao_append_only() RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'Operação % proibida em %: registros históricos são imutáveis (append-only).', TG_OP, TG_TABLE_NAME;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_imutavel_mov_estoque
    BEFORE UPDATE OR DELETE ON movimentacoes_estoque
    FOR EACH ROW EXECUTE FUNCTION fn_bloquear_mutacao_append_only();
CREATE TRIGGER trg_imutavel_hist_os
    BEFORE UPDATE OR DELETE ON historico_status_os
    FOR EACH ROW EXECUTE FUNCTION fn_bloquear_mutacao_append_only();
CREATE TRIGGER trg_imutavel_baixas_fin
    BEFORE UPDATE OR DELETE ON baixas_financeiras
    FOR EACH ROW EXECUTE FUNCTION fn_bloquear_mutacao_append_only();

CREATE TRIGGER trg_truncate_mov_estoque
    BEFORE TRUNCATE ON movimentacoes_estoque
    FOR EACH STATEMENT EXECUTE FUNCTION fn_bloquear_mutacao_append_only();
CREATE TRIGGER trg_truncate_hist_os
    BEFORE TRUNCATE ON historico_status_os
    FOR EACH STATEMENT EXECUTE FUNCTION fn_bloquear_mutacao_append_only();
CREATE TRIGGER trg_truncate_baixas_fin
    BEFORE TRUNCATE ON baixas_financeiras
    FOR EACH STATEMENT EXECUTE FUNCTION fn_bloquear_mutacao_append_only();

-- 2) Bloqueio da Data API (PostgREST) do Supabase
DO $$
DECLARE
    t TEXT;
    r TEXT;
BEGIN
    FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t);
    END LOOP;

    FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA public FROM %I', r);
            EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM %I', r);
        END IF;
    END LOOP;
END $$;
