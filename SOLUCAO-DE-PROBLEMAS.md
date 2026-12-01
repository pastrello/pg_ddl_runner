# Guia de solução de problemas — PG DDL Runner 0.5.2

Aplique essas orientações **antes** de usar `ack` ou alterar qualquer estrutura
manualmente. Mensagens do PostgreSQL são evidências, não autorização para bypass.
Conserve o DDL fornecido pelo fabricante **sem edições** e use sempre a mesma
identidade de migração (`--migration-id` se originalmente informado).

## 1. `23505`: erro ao criar índice UNIQUE

**Causa:** há dados duplicados ou outra violação da regra de unicidade.
O runner não substitui automaticamente `UNIQUE` por índice comum: isso muda uma
regra de integridade do negócio.

**Procedimento:** investigue os valores repetidos com SQL somente leitura. Em um
**laboratório**, se tiver autorização funcional para abandonar a unicidade,
crie um índice comum deliberadamente, confira sua estrutura e use `ack` com
justificativa explícita. Em produção, corrija a causa dos dados ou obtenha
aprovação antes de qualquer exceção.

## 2. `42P07`: nome do índice já existe

**Causa:** existe um objeto de mesmo nome no schema — não significa que o índice
seja equivalente.

**Opção A: mesmo índice:** `--existing-index-policy verify` compara método, tabela,
colunas, ordem, unicidade, validade e atributos relevantes. Se equivalente,
registra automaticamente o reconhecimento, sem executar o DDL novamente.

**Opção B: nome pertence a outra tabela:** combine:

```text
--existing-index-policy verify
--index-name-conflict-policy rename-verified
```

O runner criará índice novo na tabela correta com nome determinístico, **sem
modificar o objeto existente**, caso as regras de segurança sejam atendidas.
Se não puder provar a estrutura ou o nome alternativo estiver ocupado por um
objeto diferente, a execução será bloqueada.

**Revisão necessária:** aplicações ou scripts que esperam o nome original do
índice podem exigir ajuste. A equivalência estrutural não comprova
compatibilidade de todos os consumidores.

## 3. View `UNION ALL` divergiu após `ALTER COLUMN TYPE`

**Sintoma:** `DEPENDENCY STOP` com `VARCHAR [typmod=-1] -> VARCHAR(N)`.

`--dependency-policy rebuild-views --view-interface-policy verified-union`
permite apenas normalizações comprovadas entre tabelas de origem de um
`UNION ALL` simples. Views com SQL fora da gramática segura, dependências ou
metadados diferentes continuam exigindo revisão manual. JSONs de diagnóstico
são gravados em diretório privado fora da transação de rollback.

Nunca execute `restore-views.sql` apenas porque uma tentativa de reconstrução
falhou: em condições normais o rollback já preservou as views originais.

## 4. SSL EOF, SIGKILL, reinício ou erro de conexão

**Sintoma:** `consuming input failed: SSL error: unexpected eof while reading`.

**Procedimento:** confira logs do PostgreSQL e do kernel no instante do erro,
procure OOM, `SIGKILL`, falhas de rede ou reinício. Depois consulte o `status`
para verificar o checkpoint real. Não use `ack` e não repita o DDL cegamente:
o estado do COMMIT pode ser desconhecido para o cliente.

## 5. Locks (`55P03`/`40P01`)

**Causa:** timeout de aquisição de lock ou deadlock.

Inspecione sessões bloqueadoras e faça manutenção em janela apropriada.
`--lock-policy retry` cobre somente pré-locks que o runner consegue repetir
seguramente; não repete automaticamente uma transação com resultado incerto.

## 6. `ack` manual

O `ack` marca um passo como reconhecido **sem executar seu SQL**. Só use após
comprovar um efeito equivalente ou aprovar explicitamente a omissão. Isso fica
documentado no histórico e aparece no relatório. Não use para silenciar erros
de conexão, de catálogo, de permissão ou de integridade sem análise.

## 7. Retomada e relatório

```bash
./pgddl status /caminho/atualizacao.ddl -d erp -U postgres --history
./pgddl report /caminho/atualizacao.ddl -d erp -U postgres --validate
./pgddl apply /caminho/atualizacao.ddl -d erp -U postgres --max-steps 1
```

Acrescente host, porta e políticas originalmente selecionados, conforme o
ambiente. Em Windows, use `pgddl.cmd`. `--max-steps 1` limita a um novo passo
confirmado, mas **não é simulação**: o banco pode ser modificado.

**Para escalar o problema:** envie o trecho do log contendo passo, SQLSTATE,
SQL, horário, saída de `status`, definição do objeto (`pg_get_indexdef` ou
`pg_get_viewdef`) e logs do servidor no mesmo período. Não divulgue senhas,
tokens nem dumps com dados pessoais.
