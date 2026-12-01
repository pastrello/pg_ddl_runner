#!/usr/bin/env bash
# Publica o conteúdo auditado do pacote em clone local do repositório oficial.
# Padrão é pré-visualizar; --push confirma commit e push para main.
set -euo pipefail

if [[ $# -lt 1 || $# -gt 2 || ! -d "$1" ]]; then
  echo 'Uso: ./publicar-github.sh /caminho/do/clone/pg_ddl_runner [--push]' >&2
  exit 2
fi
DEST=$(realpath -- "$1")
SOURCE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
PUSH=${2:-}
if [[ -n "$PUSH" && "$PUSH" != '--push' ]]; then
  echo 'Opção inválida; use --push para publicar.' >&2; exit 2
fi
if ! git -C "$DEST" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo 'Destino não é repositório git.' >&2; exit 2
fi
BRANCH=$(git -C "$DEST" branch --show-current)
REMOTE=$(git -C "$DEST" remote get-url origin)
if [[ "$BRANCH" != 'main' || ! "$REMOTE" =~ (^|[:/])pastrello/pg_ddl_runner(\.git)?$ ]]; then
  echo "Destino incorreto ou não está em main: branch=$BRANCH origin=$REMOTE" >&2; exit 2
fi
if [[ -n "$(git -C "$DEST" status --porcelain)" ]]; then
  echo 'Clone com alterações locais. Faça commit/stash e atualize main antes.' >&2; exit 2
fi

# Use exclusivamente arquivos fontes/auditoria/documentação deste pacote.
SOURCES=(
  .gitattributes .gitignore README.md WINDOWS.md HELP.txt publicar-github.sh
  RELEASE-NOTES-0.5.2.md RELEASE-NOTES-INDEX1.md
  RELEASE-NOTES-UNION1.md RELEASE-NOTES-UNION2.md
  DIAGNOSTICO-1167.md DIAGNOSTICO-CONCLUIDO.md DIAGNOSTICO-READONLY.sql
  SOLUCAO-DE-PROBLEMAS.md requirements.txt
  install.sh install-windows.cmd pgddl pgddl.cmd
  pgddl.py viewdeps.py union_validator.py index_verify.py guidance.py audit.py platform_paths.py
  integration_lab.py integration_views.py
  test_audit.py test_help.py test_index_verify.py test_index_rename.py
  test_guidance.py test_pgddl.py test_viewdeps.py test_platform_paths.py test_union_validator.py
)
for f in "${SOURCES[@]}"; do
  [[ -f "$SOURCE/$f" ]] || { echo "Arquivo ausente: $f" >&2; exit 2; }
  cp -- "$SOURCE/$f" "$DEST/$f"
done

git -C "$DEST" add -- "${SOURCES[@]}"
echo '--- Arquivos alterados:'
git -C "$DEST" diff --cached --stat
echo '--- Diff check:'
git -C "$DEST" diff --cached --check
if [[ -z "$PUSH" ]]; then
  echo 'PRÉ-VISUALIZAÇÃO concluída. Revise o diff e execute novamente com --push para enviar.'
  echo 'Atenção: o clone agora contém arquivos locais em stage; não executamos git commit/push.'
  exit 0
fi
if git -C "$DEST" diff --cached --quiet; then
  echo 'Nenhuma diferença a publicar.'
  exit 0
fi
git -C "$DEST" commit -m 'release: PG DDL Runner 0.5.2 - verificacao segura e diagnosticos'
git -C "$DEST" push origin main
echo 'Publicado em https://github.com/pastrello/pg_ddl_runner'
