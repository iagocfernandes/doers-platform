#!/usr/bin/env bash
# Roda os testes SQL de supabase/tests/ num PostgreSQL vazio e descartável.
# Aplica o subconjunto de Auth de teste, as migrations em ordem e cada teste.
# A conexão vem das variáveis padrão do psql (PGHOST, PGPORT, PGUSER, PGDATABASE).
# Nunca aponte para o Supabase hospedado: o shim cria schema e papéis de teste.
set -euo pipefail
cd "$(dirname "$0")/.."

case "${PGHOST:-}" in
  *supabase.co*|*supabase.com*) echo "Recusado: PGHOST aponta para o Supabase hospedado." >&2; exit 2 ;;
esac

# Só erros aparecem: as consultas dos testes vão para /dev/null.
run() { psql -X -q -v ON_ERROR_STOP=1 -o /dev/null "$@"; }

run -f scripts/rls-local-auth.sql
for migration in supabase/migrations/*.sql; do
  echo "migration: $migration"
  run -f "$migration"
done
for test in supabase/tests/*.sql; do
  echo "teste: $test"
  run -f "$test"
done
echo "Testes SQL passaram."
