# PG DDL Runner 0.5.2 — versão principal publicada

## Escopo consolidado

Esta versão foi publicada na branch `main` e reúne os recursos anteriormente
homologados em laboratório nas variantes
`0.5.1-fix1`, `union1`, `union2` e `index1`, com manutenção do formato de
checkpoint e do SHA-256 do DDL original. O operador informou conclusão do arquivo
Golf de **5.046 comandos** em PostgreSQL 15.20 usando as variantes de laboratório.
A versão **0.5.2 não foi executada nesse servidor** durante a preparação deste pacote.

### Mudanças desta versão

1. `--index-name-conflict-policy rename-verified` (opcional, padrão `stop`):
   quando o nome pedido por um `CREATE [UNIQUE] INDEX` simples já pertence a
   **índice comum de outra tabela**, gera um nome alternativo determinístico
   (`nome_pgddl_<hash>`), dentro do limite de 63 bytes, e executa o mesmo índice
   na tabela correta. Não renomeia nem exclui o índice anterior.
2. Exige simultaneamente `--existing-index-policy verify`. A regra não afrouxa
   unicidade, chaves ou método. SQL complexo e colisões com objetos que não
   sejam índice comum permanecem bloqueados.
3. Verifica a estrutura criada **na mesma transação** antes de registrar o
   checkpoint; nome solicitado, nome efetivo, SQL executado e colisão original
   são auditados em `detail`. Se o nome alternativo já existir, só reconhece
   automaticamente se for estruturalmente equivalente.
4. `status`, `validate` e relatório HTML distinguem índices criados com nome
   alternativo, índices previamente equivalentes e reconhecimentos `ack` manuais.
5. Mensagens de erro orientadas ao operador (`CAUSA PROVÁVEL`, `COMO RESOLVER`,
   `RETOMADA SEGURA`) para duplicidades, colisões de índice, locks, desconexões,
   permissões, objeto ausente e recursos insuficientes, sem tentativa automática
   após resultados transacionais incertos.
6. Guia `SOLUCAO-DE-PROBLEMAS.md` com soluções conservadoras para os incidentes
   reais da migração Golf.

### Exemplo (laboratório)

```bash
./pgddl apply /software/comandos-golf-508.ddl \
  -H localhost -p 5333 -U postgres -d erp \
  --dependency-policy rebuild-views \
  --view-interface-policy verified-union \
  --existing-index-policy verify \
  --index-name-conflict-policy rename-verified \
  --max-steps 1
```

### Restrições de segurança

- Nenhuma das autorizações é habilitada por padrão; `strict` e `stop` continuam os defaults.
- O modo de renomeação só atende índices comuns B-tree com lista simples de colunas;
  não há renomeação de objetos do banco que já existiam.
- O nome alternativo pode ser diferente do exigido por integrações externas; revisar
  rotinas que referenciem índices por nome antes de usar em produção.
- O runner mantém checkpoints por comando; não oferece rollback global.
- Testes locais não substituem PostgreSQL real, integração Windows nem validação do ERP.

### Compatibilidade

Sem nova tabela de histórico; detalhes da alternativa ficam no campo `detail` JSONB
já existente. Checkpoints prévios e o arquivo DDL original permanecem compatíveis.
`install.sh` e `install-windows.cmd` continuam válidos. Python 3.10+; PostgreSQL 13+.

### Publicação no repositório principal

O pacote inclui `publicar-github.sh` para copiar os arquivos-fonte para um
**clone local limpo** de `pastrello/pg_ddl_runner` na branch `main`, verificar o
diff e, mediante `--push` explícito, criar commit e publicar. Confira antes
se a branch local está atualizada; o script não executa `git pull` e não força
push, nem apaga arquivos antigos. Use somente depois dos testes de homologação.
