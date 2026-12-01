"""Fail-closed proof for a narrow PostgreSQL deparsed UNION ALL view shape.

This is NOT a general SQL parser. It accepts only complete SELECT lists of
unmodified relation.column references, one schema-qualified base table per
branch, optional simple table aliases and an optional final text source tag,
and UNION ALL between branches. Anything else is unsupported.
Catalog checks run after the original DDL, in its uncommitted transaction.
"""
from dataclasses import dataclass
import re


class UnionProofError(ValueError):
    """A view is outside the proven-safe subset or failed provenance checks."""


_TOKEN = re.compile(r"""\s*(?:("(?:""|[^"])*"|[A-Za-z_][A-Za-z_0-9$]*)|('(?:''|[^'])*')|(::|[.,;]))""", re.ASCII)


@dataclass(frozen=True)
class UnionBranch:
    schema: str
    table: str
    columns: tuple[str, ...]
    source_tag: str | None = None


def _tokens(definition):
    if not isinstance(definition, str) or len(definition) > 1_000_000:
        raise UnionProofError('definição inválida ou muito extensa')
    pos = 0
    result = []
    while pos < len(definition):
        # Avoid O(n^2) copies of the remaining SQL for wide UNION ALL views.
        if definition[pos].isspace():
            pos += 1
            continue
        match = _TOKEN.match(definition, pos)
        if not match:
            raise UnionProofError('SQL fora da gramática restrita de UNION ALL simples')
        pos = match.end()
        if match.group(1):
            value = match.group(1)
            if value.startswith('"'):
                result.append((value[1:-1].replace('""', '"'), True))
            else:
                result.append((value.lower(), False))
        elif match.group(2):
            result.append((match.group(2)[1:-1].replace("''", "'"), 'string'))
        else:
            result.append((match.group(3), False))
        if len(result) > 250_000:
            raise UnionProofError('quantidade de tokens excessiva')
    return result


def parse_simple_union_all(definition):
    """Parse a tightly restricted PostgreSQL-deparsed UNION ALL.

    Accepts direct alias.column references, a single schema-qualified source
    table per branch, optional table alias, and optionally ONE last expression
    of the exact form '<source table>'::text AS optional. No other expressions,
    casts, JOINs, subqueries, WHERE clauses, or loose/unqualified SQL.
    Entire input must be consumed and both data and source tags are checked.
    """
    tokens = _tokens(definition)
    pos = 0

    def take():
        nonlocal pos
        if pos >= len(tokens):
            raise UnionProofError('definição incompleta')
        item = tokens[pos]
        pos += 1
        return item

    def symbol(expected):
        if take() != (expected, False):
            raise UnionProofError('estrutura SQL inesperada')

    def keyword(word):
        if take() != (word.lower(), False):
            raise UnionProofError(f'esperado {word} em UNION ALL simples')

    forbidden_aliases = {
        'select', 'from', 'union', 'all', 'where', 'join', 'on',
        'group', 'by', 'order', 'having', 'limit', 'offset', 'fetch',
        'distinct', 'inner', 'left', 'right', 'outer', 'full', 'cross',
        'as', 'for', 'with', 'values', 'table', 'using',
    }

    def identifier():
        name, quoted = take()
        if (quoted == 'string' or name in ('.', ',', ';', '::') or
                (not quoted and name in forbidden_aliases)):
            raise UnionProofError('identificador inválido')
        if not name:
            raise UnionProofError('identificador vazio')
        return name

    branches = []
    while True:
        keyword('SELECT')
        fields = []
        source_tag = None
        while True:
            if pos < len(tokens) and tokens[pos][1] == 'string':
                if not fields or source_tag is not None:
                    raise UnionProofError('literal sem colunas diretas ou repetido')
                source_tag = take()[0]
                symbol('::')
                keyword('text')
                keyword('AS')
                keyword('optional')
                fields.append((None, 'optional'))
                if pos < len(tokens) and tokens[pos] == (',', False):
                    raise UnionProofError('coluna literal só pode ser a última')
            else:
                qualifier = identifier()
                symbol('.')
                column = identifier()
                fields.append((qualifier, column))
            if pos < len(tokens) and tokens[pos] == (',', False):
                pos += 1
                if len(fields) > 4096:
                    raise UnionProofError('colunas demais na view')
                continue
            break
        keyword('FROM')
        schema = identifier()
        symbol('.')
        table = identifier()
        alias = table
        if pos < len(tokens) and tokens[pos] not in (('union', False), (';', False)):
            # A single bare alias is supported, but no WHERE/JOIN or further SQL.
            alias = identifier()
        if any(q != alias for q, _ in fields if q is not None):
            raise UnionProofError('SELECT não refere somente a tabela/alias da cláusula FROM')
        if source_tag is not None and source_tag != table:
            raise UnionProofError('metadado textual não corresponde ao nome da tabela de origem')
        branches.append(UnionBranch(schema, table, tuple(col for _,col in fields), source_tag))
        if len(branches) > 256:
            raise UnionProofError('ramos demais no UNION ALL')
        if pos < len(tokens) and tokens[pos] == (';', False):
            pos += 1
        if pos == len(tokens):
            break
        keyword('UNION')
        keyword('ALL')
    if len(branches) < 2:
        raise UnionProofError('view não contém UNION ALL de pelo menos dois ramos')
    if len({(b.schema,b.table) for b in branches}) != len(branches):
        raise UnionProofError('tabela de origem repetida, recusada por precaução')
    if any(len(branch.columns) != len(branches[0].columns) for branch in branches):
        raise UnionProofError('ramos com quantidades de colunas diferentes')
    if len({branch.source_tag is not None for branch in branches}) != 1:
        raise UnionProofError('expressão opcional inconsistente entre ramos')
    if any(branch.source_tag is not None and branch.columns[-1] != 'optional' for branch in branches):
        raise UnionProofError('expressão de origem fora da última coluna')
    return branches


def prove_uniform_varchar(conn, old, new, old_column, new_column,
                          *, changed_table_oid=None, changed_column=None,
                          requested_type=None):
    """Verify provenance for VARCHAR (typmod -1) -> VARCHAR(N) on UNION ALL.

    Raises UnionProofError for all unproven cases; does not mutate the database.
    Exact source table and attribute metadata come from PostgreSQL catalogs,
    not from trusting SQL text alone. Caller must verify every other view detail.
    """
    if old['definition'] != new['definition']:
        raise UnionProofError('definição da view mudou')
    if old_column[:3] != new_column[:3] or old_column[4] != new_column[4] or old_column[6:] != new_column[6:]:
        raise UnionProofError('atributos da coluna alterados além de typmod')
    if not (old_column[2] == new_column[2] == 1043 and old_column[3] == -1 and new_column[3] >= 5):
        raise UnionProofError('não é a transição VARCHAR sem limite -> VARCHAR(N)')
    if changed_table_oid is None or changed_column != old_column[1]:
        raise UnionProofError('coluna/tabela DDL alvo não comprovada')
    if requested_type != new_column[5]:
        raise UnionProofError('tipo solicitado no DDL diferente do tipo novo da view')

    branches = parse_simple_union_all(old['definition'])
    index = old_column[0] - 1
    if not (0 <= index < len(old['columns']) == len(new['columns']) and
            old['columns'][index] == old_column and new['columns'][index] == new_column):
        raise UnionProofError('posição da coluna na view não comprovada')
    if index >= len(branches[0].columns):
        raise UnionProofError('posição fora da lista SELECT')
    expected_name = old_column[1]
    if any((branch.source_tag is not None and index == len(branch.columns) - 1)
           or branch.columns[index] != expected_name for branch in branches):
        raise UnionProofError('coluna de origem não corresponde diretamente à coluna da view')

    sources = []
    found_target = False
    for branch in branches:
        row = conn.execute('''SELECT c.oid, c.relkind, a.atttypid, a.atttypmod, a.attcollation
          FROM pg_catalog.pg_class c
          JOIN pg_catalog.pg_namespace ns ON ns.oid=c.relnamespace
          JOIN pg_catalog.pg_attribute a ON a.attrelid=c.oid
          WHERE ns.nspname=%s AND c.relname=%s AND a.attname=%s
            AND a.attnum>0 AND NOT a.attisdropped''',
            (branch.schema, branch.table, branch.columns[index])).fetchone()
        if not row or len(row) != 5:
            raise UnionProofError(f'origem não encontrada no catálogo: {branch.schema}.{branch.table}')
        oid, relkind, type_oid, typmod, collation = row
        if relkind != 'r':
            raise UnionProofError('origem não é tabela comum (partições, views e foreign tables bloqueadas)')
        if (type_oid, typmod, collation) != (1043, new_column[3], new_column[4]):
            raise UnionProofError(f'tipo/limite/collation diferente na origem: {branch.schema}.{branch.table}')
        if oid == changed_table_oid:
            found_target = True
        sources.append(dict(schema=branch.schema, table=branch.table,
                            column=branch.columns[index], typmod=typmod))
    if not found_target:
        raise UnionProofError('tabela afetada pelo DDL não integra os ramos comprovados')
    return sources
