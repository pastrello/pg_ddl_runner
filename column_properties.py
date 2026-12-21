"""Análise conservadora de ALTER COLUMN [SET|DROP] NULL/DEFAULT (rc9).

Apenas SQL simples, sem IF EXISTS nem ações compostas. O dry-run consulta
catálogo: NUNCA lê tuplas da aplicação para provar ausência de NULLs.
"""
import re
from dataclasses import dataclass

IDENT = r'(?:\"(?:[^\"]|\"\")+\"|[\w]+)'
REL = IDENT + r'(?:\s*\.\s*' + IDENT + r')?'

ACTIONS = ('SET NOT NULL', 'DROP NOT NULL', 'DROP DEFAULT')
KINDS = frozenset(f'ALTER TABLE ALTER COLUMN {action}' for action in ACTIONS)
_PATTERN = re.compile(
    rf'ALTER\s+TABLE\s+(?P<only>ONLY\s+)?(?P<table>{REL})\s+'
    rf'ALTER\s+(?:COLUMN\s+)?(?P<column>{IDENT})\s+'
    rf'(?P<action>SET\s+NOT\s+NULL|DROP\s+NOT\s+NULL|DROP\s+DEFAULT)\s*',
    re.I | re.S,
)


@dataclass(frozen=True)
class PropertyChange:
    column: str
    action: str


def parse(sql):
    """Retorna ação apenas para um comando completo exatamente suportado."""
    match = _PATTERN.fullmatch(sql)
    if match is None:
        return None
    raw = match['column']
    col = raw[1:-1].replace('""', '"') if raw.startswith('"') else raw.lower()
    action = ' '.join(match['action'].upper().split())
    return PropertyChange(col, action)


def inspect(conn, info, columns, planned_cols, table_name, change):
    """Emite (código, detalhe, aviso) a partir de uma fotografia do catálogo.

    A tabela não precisa existir no snapshot se for criada num passo anterior
    do mesmo arquivo. Nesses casos não inventar estrutura futura.
    """
    cname, action = change.column, change.action
    current = columns.get(cname)
    if info and info[1] in ('r', 'p', 'f') and current is None and (table_name, cname) not in planned_cols:
        return [('COLUNA_ALVO_AUSENTE', f'{cname}: coluna não existe no catálogo atual; {action} pode falhar', True)]
    if current is None:
        return [('ALTER_PROPRIEDADE_NAO_COMPROVADA',
                 f'{cname}: {action}; coluna/tabela prevista em passos anteriores; dry-run não simula alterações', True)]
    _, notnull, hasdefault = current
    status = f'{cname}: atual NOT NULL={bool(notnull)}, DEFAULT={"presente" if hasdefault else "ausente"}; pedido={action}; ACCESS EXCLUSIVE'
    if action == 'SET NOT NULL':
        return [('ALTER_SET_NOT_NULL_REVISAR', status +
                '; valores NULL NÃO verificados no dry-run; PostgreSQL poderá varrer dados e falhar se houver NULL', True)]
    if action == 'DROP NOT NULL':
        # Colunas integrantes de PRIMARY KEY não podem perder NOT NULL em PG13.
        # Consulta restrita ao catálogo; não executa ALTER nem lê dados da tabela.
        pk = conn.execute('''SELECT EXISTS(
            SELECT 1 FROM pg_catalog.pg_attribute a
            JOIN pg_catalog.pg_constraint c
              ON c.conrelid=a.attrelid AND c.contype='p'
            WHERE a.attrelid=%s AND a.attname=%s AND a.attnum=ANY(c.conkey)
        )''', (info[0], cname)).fetchone()[0] if info else False
        if pk:
            return [('ALTER_DROP_NOT_NULL_PK', status +
                     '; coluna pertence à chave primária: DROP NOT NULL não será permitido', True)]
        return [('ALTER_DROP_NOT_NULL_REVISAR', status +
                 '; passará a aceitar NULL salvo outras restrições; dados existentes não mudam', True)]
    return [('ALTER_DROP_DEFAULT_REVISAR', status +
             '; não altera valores existentes, mas muda INSERTs futuros se havia DEFAULT', True)]
