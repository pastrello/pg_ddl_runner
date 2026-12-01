"""Operator guidance shown after recoverable diagnostics; never changes execution."""


def error_guidance(sqlstate, phase='ddl', message=''):
    """Human-readable evidence and safe next step, without unverified assertions."""
    code = sqlstate or '-'
    message = message.lower()
    if code == '23505':
        return ('O PostgreSQL encontrou valores duplicados ao impor unicidade.',
                'Verifique os valores repetidos na tabela. Em um laboratório, se o índice não puder ser UNIQUE, execute um índice não único separadamente e use ack com justificativa depois de conferir o resultado. Não rebaixe UNIQUE automaticamente.')
    if code == '42P07':
        return ('Já existe um objeto com esse nome no schema do índice.',
                'Consulte pg_indexes/pg_class para saber a tabela e a definição existentes. --existing-index-policy verify somente reconhece índices equivalentes; --index-name-conflict-policy rename-verified permite criar outro índice com nome alternativo quando o nome é ocupado por índice de outra tabela. Nenhuma dessas opções remove o objeto existente.')
    if code in ('55P03','40P01'):
        return ('A operação esbarrou em um lock ou em um deadlock.',
                'Verifique sessões bloqueadoras, janela de manutenção e tempos limites. Use --lock-policy retry apenas para tentativas seguras de pré-lock; o runner não repete automaticamente DDL cujo resultado seja incerto.')
    if code in ('08003','08006','08000','57P01','57P02','57P03') or ('ssl error' in message and 'eof' in message):
        return ('A conexão caiu ou o backend/servidor foi interrompido.',
                'Antes de retomar, confira o journal do sistema e os logs PostgreSQL; procure reinício, SIGKILL ou OOM. Depois consulte status e o estado real do objeto. Não use ack para encobrir queda de conexão.')
    if code == '42P01':
        return ('O objeto de destino não foi encontrado na sessão.',
                'Confira schema, search_path, nome da tabela e os passos anteriores do DDL; não crie objetos por suposição.')
    if code == '42501':
        return ('O papel conectado não possui a permissão necessária.',
                'Confirme o papel e os privilégios no objeto; evite ampliar permissões sem revisão.')
    if code in ('53100','53200'):
        return ('O PostgreSQL reportou problema de espaço em disco ou memória.',
                'Confira espaço, quota, memória e logs de recursos antes de tentar novamente.')
    if phase == 'commit':
        return ('O resultado do COMMIT não pôde ser confirmado pelo cliente.',
                'Não repita às cegas. Reconecte e consulte status para saber se o passo entrou no histórico.')
    return ('O PostgreSQL recusou o comando ou houve uma falha de execução.',
            'Consulte o SQLSTATE e os logs do PostgreSQL, corrija a causa e retome com o mesmo arquivo DDL. Não edite o arquivo original nem aplique ack sem verificar o estado real.')


def index_conflict_guidance(verdict, rename_enabled=False):
    evidence = verdict.evidence or {}
    existing = evidence.get('existing_sql', '')
    owner = evidence.get('existing_table', '')
    if evidence.get('other_table_name_conflict'):
        return ('O nome do índice está ocupado por índice de outra tabela.' + (f' Tabela: {owner}.' if owner else ''),
                'Não remova o índice existente. ' +
                ('Confira o motivo do bloqueio; um nome alternativo já pode estar ocupado ou ter definição divergente.' if rename_enabled else
                 'Use --index-name-conflict-policy rename-verified junto de --existing-index-policy verify em um clone, para criar índice com nome alternativo na tabela correta, com auditoria.'))
    return ('O objeto existente não é estruturalmente equivalente ao CREATE INDEX solicitado.',
            'Compare a tabela, colunas, ordem, unicidade, método e validade. Não ignore o erro por coincidência do nome. ' +
            ('SQL atual: '+existing if existing else 'Consulte pg_get_indexdef para inspecionar o objeto.'))
