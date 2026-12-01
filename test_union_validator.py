"""Fail-closed tests for strict source-provenanced UNION ALL verification."""
import json
from pathlib import Path
import unittest
from unittest.mock import Mock
import union_validator as u


SIMPLE = ('SELECT jan.c, jan.other FROM public.jan '
          'UNION ALL SELECT feb.c, feb.other FROM public.feb;')
OLD_COL = (1,'c',1043,-1,100,'character varying',None,False)
NEW_COL = (1,'c',1043,20,100,'character varying(16)',None,False)


def old_new(query=SIMPLE):
    old=dict(schema='public',name='v',definition=query,
             columns=[OLD_COL,(2,'other',23,-1,0,'integer',None,False)])
    new=dict(old,columns=[NEW_COL,old['columns'][1]])
    return old,new


def db(rows=None):
    conn=Mock()
    if rows is None:
        rows=[(100,'r',1043,20,100),(101,'r',1043,20,100)]
    conn.execute.return_value.fetchone.side_effect=rows
    return conn


class StrictUnionGrammarTests(unittest.TestCase):
    def test_simple_union_and_quoted_names(self):
        branches=u.parse_simple_union_all(SIMPLE)
        self.assertEqual([(b.schema,b.table,b.columns) for b in branches],
                         [('public','jan',('c','other')),('public','feb',('c','other'))])
        quoted='SELECT "Jan"."C" FROM "Data"."Jan" UNION ALL SELECT "Feb"."C" FROM "Data"."Feb"'
        self.assertEqual(u.parse_simple_union_all(quoted)[0].columns,('C',))

    def test_real_2013_view_snapshot(self):
        # This fixture is sanitized, generated from the same 12 x 125 direct-column pattern.
        cols=[f'c{i}' for i in range(125)]
        definition=' UNION ALL '.join('SELECT '+', '.join(f'movprodd{i:02d}13.{col}' for col in cols)
            +f' FROM public.movprodd{i:02d}13' for i in range(1,13))+';'
        branches=u.parse_simple_union_all(definition)
        self.assertEqual((len(branches),len(branches[0].columns)),(12,125))

    def test_aliased_tables_and_source_tag(self):
        statement = ("SELECT a.c, a.other, 'jan'::text AS optional FROM public.jan a "
                     "UNION ALL SELECT b.c, b.other, 'feb'::text AS optional "
                     "FROM public.feb b")
        branches=u.parse_simple_union_all(statement)
        self.assertEqual(len(branches),2)
        self.assertEqual(branches[0].columns,('c','other','optional'))
        self.assertEqual(branches[1].source_tag,'feb')
        self.assertEqual(branches[0].table,'jan')

    def test_aliased_tagged_view_proof(self):
        statement = ("SELECT a.c, a.other, 'jan'::text AS optional FROM public.jan a "
                     "UNION ALL SELECT b.c, b.other, 'feb'::text AS optional FROM public.feb b")
        old,new=old_new(statement)
        old['columns'].append((3,'optional',25,-1,100,'text',None,False))
        new['columns']= [NEW_COL,old['columns'][1],old['columns'][2]]
        sources=u.prove_uniform_varchar(db(),old,new,OLD_COL,NEW_COL,
            changed_table_oid=100,changed_column='c',requested_type='character varying(16)')
        self.assertEqual([v['table'] for v in sources],['jan','feb'])

    def test_unsafe_aliased_tagged_queries_rejected(self):
        cases = [
          "SELECT a.c, 'notjan'::text AS optional FROM public.jan a UNION ALL SELECT b.c, 'feb'::text AS optional FROM public.feb b",
          "SELECT a.c, 'jan'::text AS optional FROM public.jan a UNION ALL SELECT b.c, 'other'::text AS optional FROM public.feb b",
          "SELECT a.c, 'jan'::varchar AS optional FROM public.jan a UNION ALL SELECT b.c, 'feb'::text AS optional FROM public.feb b",
          "SELECT a.c, 'jan'::text AS optional FROM public.jan a UNION ALL SELECT b.c FROM public.feb b",
          "SELECT a.c FROM public.jan a UNION ALL SELECT b.c, 'feb'::text AS optional FROM public.feb b",
          "SELECT a.c, 'jan'::text AS optional, a.other FROM public.jan a UNION ALL SELECT b.c, 'feb'::text AS optional, b.other FROM public.feb b",
          "SELECT a.c FROM public.jan a WHERE true UNION ALL SELECT b.c FROM public.feb b",
          "SELECT a.c FROM public.jan a JOIN public.bad x ON true UNION ALL SELECT b.c FROM public.feb b",
          "SELECT a.c FROM public.jan x UNION ALL SELECT b.c FROM public.feb b",
          "SELECT a.c, 'jan'::text AS wrong FROM public.jan a UNION ALL SELECT b.c, 'feb'::text AS optional FROM public.feb b",
          "SELECT a.c, 'jan'::text AS optional FROM public.jan a UNION ALL SELECT b.c, 'feb'::text AS optional FROM public.feb b ORDER BY 1",
          "SELECT a.c FROM public.jan a UNION ALL SELECT b.c FROM public.feb b; DROP TABLE public.jan",
          "SELECT a.c, 'jan'::text AS optional FROM public.jan a UNION ALL SELECT b.c, 'feb'::text AS optional FROM public.feb b -- hi",
          "SELECT a.c, 'jan'::text AS optional FROM public.jan a UNION ALL SELECT b.c, 'feb'::text AS optional FROM public.feb b /* hi */",
        ]
        for sql in cases:
            with self.subTest(sql=sql), self.assertRaises(u.UnionProofError):
                u.parse_simple_union_all(sql)

    def test_2024_shape_twelve_aliased_branches(self):
        # Synthetic 2024-style fixture; customer SQL and identifiers are not bundled.
        aliases=('a','b','c','d','e','f','g','h','j','k','l','m')
        cols=['c'+str(i) for i in range(167)]
        cols[74]='mprd_piscofinsenttransacao'
        branches=[]
        for month, alias in enumerate(aliases,1):
            table=f'movprodd{month:02d}24'
            projection=', '.join(f'{alias}.{col}' for col in cols)
            branches.append(f"SELECT {projection}, '{table}'::text AS optional FROM public.{table} {alias}")
        parts=u.parse_simple_union_all(' UNION ALL '.join(branches))
        self.assertEqual(len(parts),12)
        self.assertEqual(len(parts[0].columns),168)
        self.assertEqual(parts[11].columns[74],'mprd_piscofinsenttransacao')
        self.assertEqual(parts[11].columns[167],'optional')
        self.assertEqual(parts[11].source_tag,'movprodd1224')

    def test_unsupported_sql_fails_closed(self):
        cases=[
            'SELECT t.c FROM public.t',
            'SELECT t.c FROM public.t UNION SELECT x.c FROM public.x',
            'SELECT t.c FROM public.t UNION ALL SELECT x.c FROM public.x WHERE true',
            'SELECT t.c FROM public.t UNION ALL SELECT x.c FROM public.x JOIN y ON true',
            'SELECT t.c::varchar(16) FROM public.t UNION ALL SELECT x.c FROM public.x',
            'SELECT upper(t.c) FROM public.t UNION ALL SELECT x.c FROM public.x',
            'SELECT t.* FROM public.t UNION ALL SELECT x.c FROM public.x',
            'SELECT t.c FROM t UNION ALL SELECT x.c FROM x',
            'SELECT t.c FROM public.t UNION ALL SELECT x.c FROM public.x ORDER BY 1',
            'SELECT t.c FROM public.t UNION ALL SELECT t.c FROM public.t',
            'SELECT t.c FROM public.t UNION ALL SELECT x.c FROM public.x; DROP TABLE t',
            'SELECT t.c FROM public.t UNION ALL SELECT x.c FROM public.x -- comment',
            'SELECT t.c FROM public.t UNION ALL SELECT x.c FROM public.x /* comment */',
            'SELECT t.c FROM public.t UNION ALL SELECT x.c FROM public.x UNION ALL SELECT z.c FROM public.z LIMIT 1',
        ]
        for statement in cases:
            with self.subTest(statement=statement), self.assertRaises(u.UnionProofError):
                u.parse_simple_union_all(statement)


class CatalogProofTests(unittest.TestCase):
    def prove(self, query=SIMPLE, *, rows=None, oid=100, column='c', dtype='character varying(16)'):
        old,new=old_new(query)
        conn=db(rows)
        result=u.prove_uniform_varchar(conn,old,new,OLD_COL,NEW_COL,
            changed_table_oid=oid,changed_column=column,requested_type=dtype)
        return result,conn

    def test_verified_uniform_sources(self):
        origins,conn=self.prove()
        self.assertEqual(len(origins),2)
        self.assertEqual(origins[1]['table'],'feb')
        self.assertEqual(origins[0]['typmod'],20)
        self.assertEqual(conn.execute.call_count,2)
        self.assertEqual(conn.execute.call_args.args[1],('public','feb','c'))

    def test_rejected_nonmatching_origins(self):
        scenarios=[
            ('last monthly table has varchar12',[(100,'r',1043,20,100),(101,'r',1043,16,100)],100,'c','character varying(16)'),
            ('different collation',[(100,'r',1043,20,100),(101,'r',1043,20,101)],100,'c','character varying(16)'),
            ('nonvarchar column',[(100,'r',1043,20,100),(101,'r',25,-1,100)],100,'c','character varying(16)'),
            ('source view',[(100,'v',1043,20,100),(101,'r',1043,20,100)],100,'c','character varying(16)'),
            ('wrong changed table',None,999,'c','character varying(16)'),
            ('wrong changed column',None,100,'other','character varying(16)'),
            ('type not from DDL',None,100,'c','character varying(32)'),
            ('unknown source',[(100,'r',1043,20,100),None],100,'c','character varying(16)'),
        ]
        for title,rows,oid,column,dtype in scenarios:
            with self.subTest(title=title), self.assertRaises(u.UnionProofError):
                self.prove(rows=rows,oid=oid,column=column,dtype=dtype)

    def test_rejected_expressions_and_other_output_column(self):
        for sql in [
            'SELECT jan.c FROM public.jan UNION ALL SELECT feb.other FROM public.feb',
            'SELECT jan.c FROM public.jan UNION ALL SELECT z.c FROM public.feb',
        ]:
            with self.subTest(sql=sql), self.assertRaises(u.UnionProofError):
                self.prove(sql)

    def test_rejected_definition_drift_and_other_metadata(self):
        old,new=old_new()
        new['definition']+=' '
        with self.assertRaises(u.UnionProofError):
            u.prove_uniform_varchar(db(),old,new,OLD_COL,NEW_COL,
                  changed_table_oid=100,changed_column='c',requested_type='character varying(16)')
        old,new=old_new()
        other=(1,'c',1043,20,101,'character varying(16)',None,False)
        with self.assertRaises(u.UnionProofError):
            u.prove_uniform_varchar(db(),old,new,OLD_COL,other,
                  changed_table_oid=100,changed_column='c',requested_type='character varying(16)')


if __name__=='__main__':
    unittest.main()
