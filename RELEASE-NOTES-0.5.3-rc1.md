# PG DDL Runner 0.5.3-rc1 — candidata para laboratório

## Objetivo

Reconhecer `ALTER TABLE ... ADD COLUMN` quando a coluna já existe e é
**estruturalmente equivalente**, sem converter, apagar ou sobrescrever dados.
Preservar e testar o comparador já existente de índices (`--existing-index-policy verify`).

## Segurança

- `--existing-column-policy stop` continua padrão.
- `verify` é opt-in: somente `ADD COLUMN` simples, sem DEFAULT, NOT NULL, COLLATE,
  referências, expressões ou outras cláusulas adicionais.
- Se a coluna não existe, executa-se o DDL original sem alterações.
- Se existe, compara tipo normalizado (incluindo tamanho/precisão), NULL, DEFAULT,
  geração, identity, herança, collation, storage, metadados de missing values,
  opções e restrições ligadas à coluna, incluindo índice UNIQUE/EXCLUDE sem
  `pg_constraint`. Diferença => erro; nenhuma correção automática.
- Verificação e checkpoint dentro da **mesma transação com pré-lock**.
- Índices usam a verificação rigorosa da 0.5.2; diferenças de tabela, colunas,
  unicidade, opclass, collation, validade, opções e método interrompem. `rename-verified`
  é política separada e opt-in.
- SHA256 do arquivo DDL, hash dos comandos, identidade da migração e checkpoint
  por comando permanecem inalterados.
- `ALTER COLUMN TYPE` explícito no DDL **não é interceptado** pela nova política;
  precisa de auditoria de dados, particularmente estreitamento de VARCHAR,
  NUMERIC e TIMESTAMP. Não há promessa de proteção global contra todo SQL
  potencialmente destrutivo do fornecedor.

## Validação

- 102 testes unitários e de regressão locais aprovados (incluindo 89 da 0.5.2).
- Parser estático: 3.813 ADD COLUMN do DDL Golf 5.08 (5.046 comandos) e 1.246
  ADD COLUMN do ERP Paraná (2.025 comandos) reconhecidos.
- Sem conexão a um servidor PostgreSQL nesta validação: antes de promoção para
  `main`, testar em clone de PG 15/16, incluindo caminho de tabela bloqueada,
  desconexão, diferenças, checkpoint e relatório.
