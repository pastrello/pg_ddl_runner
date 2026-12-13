# Download, instalação e atualização — PG DDL Runner

Versão disponível na branch `main`: **0.5.3-rc8**. O projeto usa Python e não exige instalação global de pacotes Python. **A branch `main` é a fonte de código atual; não há promessa de binário ou ZIP de release versionado.** O botão `Code → Download ZIP` baixa um snapshot da `main`.

## Pré-requisitos

- Python **3.10 ou superior** (preferencialmente 3.12), com `venv` e `pip`.
- Acesso ao PyPI (ou repositório/cache de pacotes autorizado) para instalar `psycopg[binary]>=3.2,<4`.
- Acesso de rede ao PostgreSQL e credenciais com os privilégios necessários, caso vá consultar/aplicar um DDL.
- Para clonar/atualizar por linha de comando: **Git**. Não é necessário para usar o ZIP.

O `install.sh` e o `install-windows.cmd` criam ou reutilizam um ambiente virtual **local** `.venv`. Não instalam um serviço nem modificam o PostgreSQL. Não execute instaladores de origem desconhecida; revise os scripts obtidos do repositório oficial.

## Linux (Rocky Linux, AlmaLinux, Ubuntu e similares)

### Opção A — instalar a partir do Git (recomendado)

```bash
git clone https://github.com/pastrello/pg_ddl_runner.git
cd pg_ddl_runner
bash ./install.sh
./pgddl --version
./pgddl -h
```

O instalador procura `python3.12`, `python3.11`, `python3.10` e `python3` (nessa ordem), exigindo Python >= 3.10. Se necessário, selecione explicitamente:

```bash
PYTHON_BIN=python3.12 bash ./install.sh
```

Em Rocky Linux, instale antes um Python compatível com `venv` e `pip` pelos repositórios aprovados no ambiente; **não substitua o Python do sistema**. O instalador do PG DDL Runner não exige root.

### Opção B — baixar o ZIP da branch main

1. Acesse **[pastrello/pg_ddl_runner](https://github.com/pastrello/pg_ddl_runner)**.
2. Selecione **Code → Download ZIP** (ou [baixe o snapshot da main](https://github.com/pastrello/pg_ddl_runner/archive/refs/heads/main.zip)).
3. Extraia o arquivo e abra o terminal dentro da pasta extraída.
4. Execute `bash ./install.sh`, depois `./pgddl --version`.

> O ZIP da `main` acompanha as alterações futuras do repositório; ele **não** identifica uma release imutável. Para instalação reproduzível, registre o SHA do commit utilizado.

## Windows 10/11 e Windows Server

Instale Python **3.10+ x64** com `pip`/`venv`. Baixe o código via **Code → Download ZIP** no repositório ou use `git clone`. Extraia em uma pasta do seu perfil (por exemplo `C:\\pg-ddl-runner`) e, em um PowerShell **aberto nessa pasta**, execute:

```powershell
.\install-windows.cmd
.\pgddl.cmd --version
.\pgddl.cmd -h
```

Não exige privilégios administrativos para instalar na pasta do usuário. A pasta `.venv` é específica da máquina: **não a copie** entre computadores. Para autenticação, prefira `%APPDATA%\postgresql\pgpass.conf` ou `PGPASSFILE`; nunca coloque senhas no repositório.

Consulte **[WINDOWS.md](WINDOWS.md)** para instruções de rede, autenticação e diagnóstico. Um executável `.exe` não é requisito: a instalação Python é o caminho documentado, enquanto os artefatos de GitHub Actions dependem de uma execução concluída com sucesso.

## Primeiro uso: verificar sem alterar o banco

Substitua caminho, host, porta e banco pelos do **seu ambiente**:

```bash
./pgddl plan /caminho/atualizacao.ddl
./pgddl dry-run -H localhost -p 15777 -U postgres -d erp /caminho/atualizacao.ddl
./pgddl dry-run --verbose -H localhost -p 15777 -U postgres -d erp /caminho/atualizacao.ddl
```

No Windows, substitua `./pgddl` por `.\pgddl.cmd` e use caminhos Windows. **`plan` é offline; `dry-run` lê o catálogo sem aplicar o DDL.**

O `dry-run` avisa se `CREATE`/`ADD COLUMN` encontram objetos existentes; **mesmo objetos equivalentes bloqueiam `apply`**. Não elimine esses avisos com `DROP`, `IF NOT EXISTS` ou `ack` em massa.

### Aplicação controlada (somente após homologação)

```bash
./pgddl apply -H localhost -p 15777 -U postgres -d erp \
  --max-steps 1 /caminho/atualizacao.ddl
```

**`apply` executa DDL real**, mesmo com `--max-steps 1`. Faça backup/snapshot validado, teste em clone e revise o resumo de impedimentos antes de aplicar. O runner possui checkpoints por passo, mas **não oferece rollback global**. Para retomar, preserve o **mesmo arquivo DDL sem alterações**, banco, schema e identidade de migração, e consulte `status`. `ack` exige conferência independente e justificativa.

## Atualização de uma instalação Git

**Não atualize enquanto houver um `apply` em andamento.** Entre na pasta do repositório e, antes de atualizar, verifique se há mudanças locais:

```bash
cd pg_ddl_runner
git status --short
git pull --ff-only origin main
bash ./install.sh
./pgddl --version
```

Se houver modificações locais, **não as descarte automaticamente**: revise-as antes de fazer `pull`. No Windows, use `git pull --ff-only origin main`, depois `.\install-windows.cmd` e `.\pgddl.cmd --version`.

Se instalou via ZIP, baixe um novo ZIP e extraia **em outra pasta** antes de executar o instalador; não sobrescreva uma instalação ativa nem copie a `.venv` antiga. Os registros de auditoria/checkpoints no PostgreSQL **não são apagados por atualizar a pasta do programa**.

## Segurança e compatibilidade

- Não execute DDL contra produção sem backup, dry-run, teste em clone e janela aprovada.
- O `standard_conforming_strings` do servidor **não é alterado globalmente**. O runner usa configuração de sessão própria; revise arquivos DDL que dependam da interpretação legada de barras invertidas.
- Dependências de views comuns suportadas usam `rebuild-views` por padrão; views materializadas populadas e casos não comprováveis bloqueiam a operação.
- Os relatórios, logs e backups de views podem conter SQL e metadados internos. Restrinja as permissões das pastas.
- Ao pedir ajuda no **webchat** ou no **Codex**, informe a versão (`./pgddl --version`), o SHA do commit (instalação Git), o comando utilizado e o trecho relevante do log **sem credenciais**. O GitHub `main` é a fonte comum para ambos.

Para exemplos avançados, consulte [README.md](README.md) e [SOLUCAO-DE-PROBLEMAS.md](SOLUCAO-DE-PROBLEMAS.md).
