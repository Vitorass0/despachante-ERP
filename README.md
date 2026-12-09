# despachante-ERP

[![Supabase Keep-Alive & Healthcheck](https://github.com/Vitorass0/despachante-ERP/actions/workflows/supabase-keepalive.yml/badge.svg)](https://github.com/Vitorass0/despachante-ERP/actions/workflows/supabase-keepalive.yml)

ERP para despachante de documentos veiculares do Detran-PE: cadastros, compras e estoque de insumos, vendas com agenda, esteira operacional da Ordem de Serviço e núcleo financeiro (títulos e baixas), com autenticação Google e controle de acesso por perfil (`ADMIN` / `OPERADOR`).

**Stack:** Python 3.11+, Streamlit, PostgreSQL 15 (Supabase em produção, Docker local para desenvolvimento e testes), `psycopg` 3.

**Aplicação publicada:** [despachante-erp.streamlit.app](https://despachante-erp.streamlit.app) (Streamlit Community Cloud; requer login Google).

## Arquitetura

```
src/ui/        Telas Streamlit (sem SQL)
src/services/  Regras de negócio, permissões e transações (unit_of_work)
src/db/        SQL explícito e parametrizado
src/domain/    Enums, validadores e máquina de estados da OS
src/core/      Relógio (America/Recife), auth, conexão e exceções
migrations/    DDL, triggers/RLS e seeds (001–007)
scripts/       Aplicação local das migrations, carga histórica e healthcheck do Supabase
tests/         unit/, integration/ e sql/ (smoke + sanidade dos KPIs)
docs/          Documentação técnica da 1ª VA e MER (docs/mer/)
.github/       Workflow de keep-alive do banco (db-activation)
```

Documentação completa: [docs/documentacao_tecnica_1va.md](docs/documentacao_tecnica_1va.md).

## Como rodar localmente

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Banco de testes (PostgreSQL 15, porta 5433)
docker compose up -d postgres-test
python scripts/aplicar_migrations_local.py --reset

# Credenciais: copie .streamlit/secrets.toml.example para .streamlit/secrets.toml e preencha
streamlit run app.py
```

## Produção

- **App:** Streamlit Community Cloud. As mesmas chaves de `.streamlit/secrets.toml.example` são coladas em *Settings → Secrets* do app; o `redirect_uri` do login Google deve apontar para o domínio publicado.
- **Banco:** Supabase via Supavisor **Session Pooler** (porta `5432`, com `?sslmode=require`; não usar a porta `6543`).

## Testes e qualidade

```bash
pytest                 # unitários + integração (exige o Postgres do Docker no ar)
ruff check .
```

## Carga histórica (seed)

Gera ~75 dias de dados fictícios usando exclusivamente a camada de services e valida as 10 consultas de `tests/sql/sanity_kpis_2va.sql`.

```bash
python scripts/seed_historico.py --dry-run        # executa tudo e faz ROLLBACK
python scripts/seed_historico.py --reset-local    # recria o schema local e popula
python scripts/seed_historico.py --producao       # banco remoto: somente após validar no Docker
```

## Keep-alive do banco (db-activation)

O workflow [Supabase Keep-Alive & Healthcheck](.github/workflows/supabase-keepalive.yml) roda todo dia às 08:17 (America/Recife) e sob demanda (*Run workflow*), executando [scripts/healthcheck_supabase.py](scripts/healthcheck_supabase.py): um healthcheck **somente leitura** (apenas `SELECT`) que evita a pausa por inatividade do plano Free do Supabase e confere as 16 tabelas com RLS, a view `vw_titulos_status` e contadores agregados.
Requer o secret `DATABASE_URL` (Session Pooler, porta `5432`) em *Settings → Secrets and variables → Actions*; os logs nunca exibem a DSN.

## Convenções

- Fuso único `America/Recife` (`src/core/clock.py`); nenhuma data sem fuso.
- Migrations aplicadas nunca são editadas: mudanças viram um novo arquivo numerado.
- Os três *ledgers* (estoque, histórico de OS, baixas financeiras) são *append-only*.
