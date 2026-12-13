# PG DDL Runner 0.5.3-rc8 — suporte a ANALYSE / ANALYZE

## Correção
- O DDL ERP 5.09.10 utiliza `Analyse progrprecos;`, aceito pelo PostgreSQL 13, antes rejeitado na etapa de parsing.
- Aceita as duas grafias somente na forma simples `ANALYSE nome;` ou `ANALYZE nome;`, inclusive schema e identificadores com aspas. Sintaxe adicional permanece bloqueada.
- `dry-run`: somente leitura, não executa `ANALYZE`; confirma o alvo e examina conflitos de lock.
- `apply`: executa literalmente `Analyse ...` ou `ANALYZE ...`, com checkpoint após execução, respeitando ordem do DDL e tratamento atual de erros/avisos.
- Modo de lock `SHARE UPDATE EXCLUSIVE` representado corretamente no diagnóstico e no pré-lock, onde aplicável.
- Mantém defaults de `rebuild-views` e política de parar em todos os `CREATE`/`ADD COLUMN` existentes, sem exceção.

## Limites e testes
- Parser não aceita `ANALYZE VERBOSE`, listas de tabelas ou de colunas nesta release candidata.
- Dados e metadados da instância PostgreSQL de produção não foram modificados.
- O operador relatou conclusão satisfatória dos testes de `apply` e `ack` em clone PostgreSQL 13.23 (12/12/2026). A promoção do código para `main` mantém o identificador `0.5.3-rc8`; nenhuma tag estável é criada neste ciclo.

## CREATE VIEW `UNION ALL` do novo DDL
- Encontrados mais 27 comandos `CREATE VIEW` não suportados na RC7; adicionada gramática estrita de múltiplos `SELECT * FROM <tabela>` unidos por `UNION ALL`.
- `apply` impede criação de view já existente (mesmo nome ocupado por tabela, índice ou outra relação) e preserva checkpoint; não há `OR REPLACE`.
- `dry-run` destaca `CREATE VIEW` preexistente como bloqueio.
- Todo o DDL ERP 5.09.10 (4.735 comandos) é interpretado pelo parser; isso **não é homologação de execução**.

## Consolidação na branch main — 13/12/2026
- Preservado todo o código da RC8, incluindo `ANALYSE`, `CREATE VIEW` restrito,
  bloqueio obrigatório de `CREATE` existente, reconstrução transacional de views
  e o resumo operacional de impedimentos do dry-run.
- Corrigido `publicar-github.sh`: publicação somente de arquivos do pacote,
  teste antes do push, comparação de HEAD com `origin/main` e sem forçar branch.
- 141 testes unitários aprovados novamente em ambiente local.
- Compatibilidade: o processo usa `standard_conforming_strings=on` na sessão
  sem alterar o servidor (`off` no ambiente ERP); o DDL 5.09.10 não contém `\`.
- Uma futura release estável exigirá sua própria decisão de tag/versão.
