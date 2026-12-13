"""Operator guidance shown after recoverable diagnostics; never changes execution."""


def error_guidance(sqlstate, phase='ddl', message='', kind=None):
    """Human-readable evidence and safe next step, without unverified assertions."""
    code = sqlstate or '-'
    message = message.lower()
    if code == '23505':
        return ('O PostgreSQL encontrou valores duplicados ao impor unicidade.',
                'Verifique os valores repetidos na tabela. Em um laboratório, se o índice não puder ser UNIQUE, execute um índice não único separadamente e use ack com justificativa depois de conferir o resultado. Não rebaixe UNIQUE automaticamente.')
    if code == '42701':
        return ('A coluna solicitada já existe; isso NÃO comprova que seu tipo e suas restrições são equivalentes.',
                'Consulte pg_attribute/pg_attrdef/pg_constraint e verifique tipo, precisão, NOT NULL, DEFAULT e restrições. ' 
                'A verificação automática interna reconhece apenas ADD COLUMN simples e comprovadamente equivalente. ' 
                'Diferenças são fatais para o reconhecimento automático: nenhum ALTER TYPE ou redução de tamanho é efetuado. ' 
                'Não use ack sem verificação independente.')
    if code == '42P07' and kind == 'CREATE TABLE':
        return ('Já existe uma relação com o nome da tabela solicitada.',
                'Não use DROP TABLE ou IF NOT EXISTS para contornar. Confira colunas, ordem, tipos, NOT NULL, DEFAULT, constraints e índices. Mesmo tabelas equivalentes bloqueiam a criação; confira a origem do banco e os checkpoints.')
    if code == '42P07' and kind == 'CREATE SEQUENCE':
        return ('Já existe uma relação com o nome da sequência solicitada.',
                'Não reinicie ou substitua a sequência automaticamente: consulte pg_class/pg_sequence e dependências; confirme o estado antes de qualquer ack manual.')
    if code == '42P07':
        return ('Já existe um objeto com esse nome no schema do índice.',
                'Consulte pg_indexes/pg_class para saber a tabela e a definição existentes. Mesmo um índice equivalente bloqueia o CREATE. Nenhum nome é alterado automaticamente e o objeto existente é preservado.')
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
    existing = evidence.get('existing_sql','')
    owner = evidence.get('existing_table','')
    if evidence.get('other_table_name_conflict'):
        return ('Nome de índice ocupado por outra tabela.' + (f' Tabela: {owner}.' if owner else ''),
                'Não renomeie nem remova índices automaticamente. Revise o DDL e a estrutura do banco.')
    return ('Já existe um objeto com o nome do índice solicitado.',
            'CREATE INDEX é bloqueado mesmo com estrutura equivalente; não há bypass automático. '
            + ('SQL atual: '+existing if existing else 'Consulte pg_get_indexdef para inspecionar.'))
