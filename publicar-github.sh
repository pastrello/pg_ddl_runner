#!/usr/bin/env bash
# Sincroniza EXATAMENTE os 57 arquivos da candidata RC8 para um clone limpo do GitHub.
# Execucao padrao: apenas preview (stage + git diff --cached); --push e opt-in.
set -euo pipefail

if [[ $# -lt 1 || $# -gt 2 || ! -d "$1" ]]; then
  echo 'Uso: ./publicar-github.sh /caminho/do/clone/pg_ddl_runner [--push]' >&2
  exit 2
fi
SOURCE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
DEST=$(cd -- "$1" && pwd -P)
PUSH=${2:-}
[[ -z "$PUSH" || "$PUSH" == '--push' ]] || { echo 'Opcao desconhecida.' >&2; exit 2; }
[[ "$SOURCE" != "$DEST" ]] || { echo 'Destino deve ser clone externo, nao o pacote.' >&2; exit 2; }
git -C "$DEST" rev-parse --is-inside-work-tree >/dev/null
[[ "$(git -C "$DEST" rev-parse --show-toplevel)" == "$DEST" ]] || { echo 'Destino nao e raiz do clone.' >&2; exit 2; }
[[ "$(git -C "$DEST" branch --show-current)" == main ]] || { echo 'Exige branch main.' >&2; exit 2; }
REMOTE=$(git -C "$DEST" remote get-url origin)
case "$REMOTE" in
  https://github.com/pastrello/pg_ddl_runner|https://github.com/pastrello/pg_ddl_runner.git|git@github.com:pastrello/pg_ddl_runner.git|ssh://git@github.com/pastrello/pg_ddl_runner.git) ;;
  *) echo "Remote origin nao autorizado: $REMOTE" >&2; exit 2 ;;
esac
[[ -z "$(git -C "$DEST" status --porcelain)" ]] || { echo 'Clone tem alteracoes locais; interrompido.' >&2; exit 2; }
git -C "$DEST" fetch --quiet origin main
HEAD=$(git -C "$DEST" rev-parse HEAD)
REMOTE_HEAD=$(git -C "$DEST" rev-parse origin/main)
[[ "$HEAD" == "$REMOTE_HEAD" ]] || { echo "main local diverge do origin/main; git pull --ff-only antes de publicar." >&2; exit 2; }

FILES=(
  .gitattributes
  .gitignore
  DIAGNOSTICO-1167.md
  DIAGNOSTICO-CONCLUIDO.md
  DIAGNOSTICO-READONLY.sql
  HELP.txt
  README.md
  RELEASE-NOTES-0.5.2.md
  RELEASE-NOTES-0.5.3-rc1.md
  RELEASE-NOTES-0.5.3-rc2.md
  RELEASE-NOTES-0.5.3-rc3.md
  RELEASE-NOTES-0.5.3-rc4.md
  RELEASE-NOTES-0.5.3-rc5.md
  RELEASE-NOTES-0.5.3-rc6.md
  RELEASE-NOTES-0.5.3-rc7.md
  RELEASE-NOTES-0.5.3-rc8.md
  RELEASE-NOTES-INDEX1.md
  RELEASE-NOTES-UNION1.md
  RELEASE-NOTES-UNION2.md
  SOLUCAO-DE-PROBLEMAS.md
  WINDOWS.md
  audit.py
  column_verify.py
  creation_guard.py
  dryrun_issues.py
  guidance.py
  index_verify.py
  install-windows.cmd
  install.sh
  integration_lab.py
  integration_views.py
  pgddl
  pgddl.cmd
  pgddl.py
  platform_paths.py
  preflight_existing.py
  publicar-github.sh
  requirements.txt
  table_verify.py
  test_analyze.py
  test_audit.py
  test_column_verify.py
  test_create_view.py
  test_creation_guard.py
  test_dryrun_issues.py
  test_guidance.py
  test_help.py
  test_index_rename.py
  test_index_verify.py
  test_pgddl.py
  test_platform_paths.py
  test_preflight_existing.py
  test_table_verify.py
  test_union_validator.py
  test_viewdeps.py
  union_validator.py
  viewdeps.py
)
for f in "${FILES[@]}"; do
  [[ -f "$SOURCE/$f" ]] || { echo "Arquivo exigido ausente: $SOURCE/$f" >&2; exit 2; }
  cp -- "$SOURCE/$f" "$DEST/$f"
done

# Arquivo .sql de diagnostico integra o pacote, embora .gitignore ignore *.sql.
git -C "$DEST" add --force -- "${FILES[@]}"
git -C "$DEST" diff --cached --check
printf '\n--- Alteracoes propostas ---\n'
git -C "$DEST" diff --cached --stat
printf '\n--- Versao alvo: RC8 (sem criar tag estavel) ---\n'
(cd "$DEST" && python3 -m unittest discover -p 'test_*.py' -q)
if [[ "$PUSH" != '--push' ]]; then
  echo 'PREVIEW concluido; nenhum commit enviado. Para publicar, use --push em clone limpo.'
  echo 'Apos preview, para limpar a area de stage: git -C "$DEST" reset --hard HEAD'
  exit 0
fi
if git -C "$DEST" diff --cached --quiet; then
  echo 'Conteudo identico; nada a publicar.'
  exit 0
fi
# Evita corrida com outro publicador desde o fetch anterior.
git -C "$DEST" fetch --quiet origin main
[[ "$(git -C "$DEST" rev-parse origin/main)" == "$HEAD" ]] || { echo 'origin/main mudou; cancelar envio.' >&2; exit 2; }
git -C "$DEST" commit -m 'release: integrar PG DDL Runner 0.5.3-rc8 na main'
git -C "$DEST" push origin main
printf 'Publicado: https://github.com/pastrello/pg_ddl_runner\n'
