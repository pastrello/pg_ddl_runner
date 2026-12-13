# PG DDL Runner no Windows — 0.5.3-rc8 (main)

O mesmo executor PostgreSQL da versão Linux agora dispõe de instalador e lançador para Windows 10/11 e Windows Server (ambiente Python 3.10+ x64). **Os checkpoints, hashes, identificadores e comandos SQL são os mesmos**, pois a execução ocorre no PostgreSQL; o sistema operacional do cliente não os modifica. Suporte Windows em fase de validação: testes offline disponíveis, ainda não homologado contra PostgreSQL a partir de um host Windows.

**Para baixar e instalar o pacote atual**, comece pelo guia
[INSTALACAO.md](INSTALACAO.md). Use `Code → Download ZIP` na
[main do GitHub](https://github.com/pastrello/pg_ddl_runner), extraia numa
pasta gravável e execute `.\\install-windows.cmd`. A versão instalada pode
ser confirmada com `.\\pgddl.cmd --version`.

**Atenção à política atual:** `CREATE`/`ADD COLUMN` de objeto existente
bloqueia o `apply`, mesmo quando equivalente. A opção histórica
`--index-name-conflict-policy rename-verified` foi removida; `ack` é
manual, justificado e não deve ser usado em massa.

## Política de views na 0.5.3-rc8

No `apply`, `--dependency-policy rebuild-views` é **padrão**. Views comuns
suportadas são recriadas transacionalmente; `--dependency-policy stop` força
apenas o diagnóstico. Views materializadas **não populadas**, sem índices ou
metadados especiais, podem ser recriadas com `WITH NO DATA`, exibindo
`AGUARDE: recriando VIEW MATERIALIZADA ...`; materializadas populadas
**bloqueiam antes de DROP**, para não recalcular/substituir dados armazenados.
`--view-interface-policy strict` permanece padrão para mudanças na interface.

## Instalação sem administrador

1. Instale **Python 3.10 ou superior** para Windows, com `venv`, `pip` e acesso à internet (ou cache local das dependências). O instalador utiliza `py -3` ou `python` no PATH. Recomenda-se Python 3.12 x64.
2. Descompacte o ZIP em uma pasta de usuário local, por exemplo `C:\pg-ddl-runner`. Evite diretórios protegidos, pastas públicas/compartilhadas e caminhos UNC.
3. Abra PowerShell ou Prompt de Comando nessa pasta e execute:

```powershell
.\install-windows.cmd
.\pgddl.cmd --version
.\pgddl.cmd -h
```

O instalador cria `.venv\Scripts\python.exe` e instala `psycopg[binary]` apenas nesse ambiente virtual. Não instala serviço, não modifica PostgreSQL, não exige privilégios administrativos e não altera o PATH global. Para usar em outro computador, execute o instalador novamente nessa máquina; **não copie** o diretório `.venv` entre sistemas.

## Conexão ao PostgreSQL

No Windows normalmente se usa **TCP**, não o socket Unix nem autenticação `peer`. O usuário PostgreSQL precisa de autorização no `pg_hba.conf` e conectividade ao host por uma rede confiável ou VPN. Não publique a porta PostgreSQL indiscriminadamente na internet.

Configure a credencial pelo mecanismo oficial libpq: o arquivo `%APPDATA%\postgresql\pgpass.conf` (ou a variável `PGPASSFILE`), com as permissões restritas ao seu usuário. Evite fornecer senha como argumento de linha de comando ou registrar credenciais no repositório.

```powershell
.\pgddl.cmd plan "C:\dados\atualizacao.ddl"
.\pgddl.cmd dry-run "C:\dados\atualizacao.ddl" -H 10.10.10.20 -p 15777 -d erp -U postgres
.\pgddl.cmd status "C:\dados\atualizacao.ddl" -H 10.10.10.20 -p 15777 -d erp -U postgres
.\pgddl.cmd report "C:\dados\atualizacao.ddl" -H 10.10.10.20 -p 15777 -d erp -U postgres --validate
```

`plan`, `-h` e `--version` são operações offline. `dry-run`, `status`, `report` e `validate` consultam o banco, mas não aplicam o DDL do fornecedor. `apply` **modifica o banco**; `ack` modifica o histórico; valide antes a instância alvo. Para atualizar com segurança em ambiente de teste:

```powershell
.\pgddl.cmd apply "C:\dados\atualizacao.ddl" -H 10.10.10.20 -p 15777 -d erp -U postgres --max-steps 1
```

Sem `--yes`, `apply` pede confirmação do nome do banco quando executado interativamente. Na 0.5.3-rc7 a reconstrução de views suportadas é **padrão**; materializadas sem dados e sem metadados complexos também podem ser recriadas. Materializadas populadas continuam bloqueadas por segurança. Valide a mudança no banco de testes.

## Diretórios de trabalho

O novo padrão no Windows é `%LOCALAPPDATA%\PGDDL\`:

```text
%LOCALAPPDATA%\PGDDL\
  logs\
  reports\
  views\
```

Para personalizar o diretório **nesta sessão** do PowerShell:

```powershell
$env:PGDDL_STATE_HOME = 'D:\pgddl-state'
```

Opções como `--report-dir`, `--backup-dir` e `--log` continuam disponíveis e prevalecem quando fornecidas. No Linux, permanecem os caminhos anteriores `~/.local/state/pgddl/` ou `XDG_STATE_HOME/pgddl/`.

Os nomes de arquivos datados são ajustados automaticamente: no Windows, `21-11-2026_18-59` (sem `:`); no Linux, o formato anterior `21-11-2026_18:59` é preservado. **O conteúdo dos backups de views, os hashes do DDL e os checkpoints não são reformatados.**

No Windows, as permissões POSIX `0600`/`0700` não garantem proteção por ACL NTFS. Use pastas dentro do seu perfil, com ACLs restritas; evite compartilhar ou publicar relatórios, logs ou backups, pois podem conter SQL, nomes internos e metadados.

## Testes locais

```powershell
.\.venv\Scripts\python.exe -m unittest discover -p 'test_*.py' -v
.\pgddl.cmd -h
.\pgddl.cmd apply -h
```

Não execute `integration_lab.py` ou `integration_views.py` em uma base real: ambos alteram o banco e são apropriados apenas para um banco totalmente descartável, previamente revisado.

## Executável autônomo (.exe) opcional

Na aba **Actions** do GitHub existe o workflow manual `Windows — testes e EXE`. Ele instala Python e dependências em uma máquina Windows do GitHub, roda os testes e tenta empacotar `pgddl.exe` com PyInstaller. O EXE é publicado como artefato daquela execução, **somente quando o workflow for acionado e concluído com sucesso**. Até que haja um resultado aprovado, use `install-windows.cmd` e `pgddl.cmd` como caminho suportado para testes.

## Diagnóstico de problemas

- `py` ou `python` ausente: instale Python 3.10+ x64 com venv e pip; verifique `py -3 --version` ou `python --version`.
- Falha no `pip install`: verificar proxy, acesso ao PyPI, certificado TLS e versões de Python/Windows.
- `connection refused`/timeout: confirmar IP, VPN, firewall, porta `-p` e serviço PostgreSQL.
- `no pg_hba.conf entry`: configurar autenticação no servidor **sem abrir a rede indevidamente**.
- `password authentication failed`: corrigir credencial libpq; não passe senha no comando nem envie arquivo de senhas ao suporte.
- Para interromper: Ctrl+C; consulte `status` antes de repetir `apply`. Não há rollback global. A retomada depende do mesmo arquivo, esquema, usuário e ID.
- Na 0.5.1, o relatório HTML é **manual** (subcomando `report`); o relatório automático continua fora do escopo desta versão consolidada.

### Exceção restrita de interface VARCHAR na view (fix1)

No Windows, use a mesma opção explícita: `--allow-view-varchar-bound public.movprodd13.mprd_piscofinsenttransacao` em `apply`, com `--dependency-policy rebuild-views`. O padrão continua estrito.

### Análise automática de UNION ALL (experimental)

Disponível também no Windows a opção `--view-interface-policy verified-union`
com `--dependency-policy rebuild-views`; exemplo:

```powershell
.\pgddl.cmd apply "C:\dados\atualizacao.ddl" `
  -H localhost -p 5333 -U postgres -d erp `
  --dependency-policy rebuild-views `
  --view-interface-policy verified-union --max-steps 1
```

O padrão é `strict`. A detecção exige `SELECT` direto de tabelas comuns
qualificadas por schema e ramos `UNION ALL` simples; não pode garantir a
compatibilidade de aplicações com a nova interface `VARCHAR(N)`. Faça teste em
clone e revise a auditoria. Sem homologação nativa Windows/PG15 neste pacote.

A variante `union2` admite aliases de tabela e o marcador final de origem
`'nome_tabela'::text AS optional` em views mensais, mediante prova estrita;
interfaces e checkpoints têm as mesmas regras do Linux.

### Índices existentes equivalentes (`0.5.1-index1`)

O Windows aceita a mesma política da CLI Linux. Exemplo:

```cmd
pgddl.cmd apply -H localhost -p 5333 -U postgres -d erp --dependency-policy rebuild-views --view-interface-policy verified-union --max-steps 1 comandos-golf-508.ddl
```

A partir da 0.5.3-rc3, a verificação é interna. Veja `RELEASE-NOTES-INDEX1.md` para o histórico; índices divergentes não recebem checkpoint, e o reconhecimento automático aparece separado do `ack` manual no relatório.

## Histórico de políticas da versão 0.5.2 (não utilizar na 0.5.3-rc8)

A política `--index-name-conflict-policy rename-verified` existiu na 0.5.2,
mas **não está disponível na versão atual**. Na 0.5.3-rc8, `CREATE` ou
`ADD COLUMN` que encontra objeto existente bloqueia o `apply`, sem
reconhecimento ou renomeação automática. Consulte
[INSTALACAO.md](INSTALACAO.md) e [SOLUCAO-DE-PROBLEMAS.md](SOLUCAO-DE-PROBLEMAS.md).
A integração com servidor PostgreSQL a partir de host Windows continua
dependente de homologação no ambiente final.
