# PG DDL Runner 0.5.3-rc6 — rebuild-views como padrão e progresso de materializadas

- `--dependency-policy rebuild-views` passa a ser o comportamento padrão de `apply`.
  `--dependency-policy stop` continua disponível para exportação e pausa.
- Views comuns suportadas: pré-lock da tabela alvo, captura privada e fsync,
  revalidação do grafo, DROP RESTRICT, DDL, recriação, grants, owner, comentários
  e validação na mesma transação com o checkpoint. Rollback em falha.
- Materialized views **não populadas**: suportadas apenas sem índices, opções,
  configurações especiais, dependências ocultas ou outros metadados incompatíveis.
  Recriação `WITH NO DATA`, preservando o estado `relispopulated=false`, com
  comparação estrutural e permissões após a criação.
- Materialized views **populadas**: bloqueio obrigatório antes de qualquer DROP,
  pois a recriação com dados recalcaria o conteúdo e poderia alterá-lo. Sem
  backup de dados da materializada e sem migração automática dos índices.
- Logs `AGUARDE: recriando VIEW MATERIALIZADA ...` no início, heartbeat a cada
  15 segundos de SQL em andamento, duração e validação no final.
- `--view-interface-policy strict` continua padrão. `verified-union` permanece
  opcional e com prova de origens.
- `CREATE` e `ADD COLUMN` continuam **bloqueados** quando o objeto existe,
  mesmo equivalente (política rc5).
- Nenhuma alteração do schema `_pgddl_runner`, hashes de arquivos ou formato
  de checkpoint. Não publicar como estável sem integração PostgreSQL real.

Validação local: 126 testes unitários aprovados; teste de integração
`integration_views.py` ampliado (apenas banco `pgddl_test` descartável), ainda
não executado nesta máquina por ausência do servidor PostgreSQL e psycopg.
