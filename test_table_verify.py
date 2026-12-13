"""Fail-closed table equivalence regressions. No PostgreSQL connection needed."""
import unittest
from unittest.mock import Mock
import table_verify
import guidance

SQL = '''CREATE TABLE movgerpendfinc (
    Mgpc_Transacao VARCHAR(16) NOT NULL,
    Mgpc_TotalBruto NUMERIC(12,2),
    Mgpc_DataCanc DATE
)'''

class FakeConn:
    def __init__(self, *, table=None, cols=None, indexes=False, triggers=False,
                 constraints=None, inherit=False):
        self.table=table or (2345,'r','p',0,None,False,False,False,False,'d',None,True,'heap','heap')
        self.cols=cols if cols is not None else [
            self.col(1,'mgpc_transacao','character varying(16)',True),
            self.col(2,'mgpc_totalbruto','numeric(12,2)',False),
            self.col(3,'mgpc_datacanc','date',False),
        ]
        self.indexes=indexes; self.triggers=triggers; self.constraints=constraints or []
        self.inherit=inherit
    @staticmethod
    def col(num,name,typ,notnull=False,*,default=False,dropped=False,identity='',generated='',typ_schema='pg_catalog',typekind='b'):
        return (num,name,typ,notnull,dropped,default,identity,generated,True,0,
                True,True,False,False,False,typ_schema,typekind)
    def execute(self,query,params):
        query=str(query)
        if 'FROM pg_catalog.pg_class c' in query: return Mock(fetchone=lambda:self.table)
        if 'FROM pg_catalog.pg_inherits' in query: return Mock(fetchone=lambda:(1,) if self.inherit else None)
        if 'FROM pg_catalog.pg_constraint' in query: return Mock(fetchall=lambda:self.constraints)
        if 'EXISTS(SELECT 1 FROM pg_catalog.pg_index' in query:
            return Mock(fetchone=lambda:(self.indexes,self.triggers,False,False))
        if 'FROM pg_catalog.pg_attribute a' in query: return Mock(fetchall=lambda:self.cols)
        raise AssertionError('Unrecognized query: '+query[:100])

class TestTableVerify(unittest.TestCase):
    def test_valid_simple_create(self):
        parsed=table_verify.parse(SQL)
        self.assertEqual(parsed['table'],('movgerpendfinc',))
        self.assertEqual(parsed['columns'][0],('mgpc_transacao','character varying(16)',True))
        self.assertEqual(table_verify.inspect(FakeConn(),SQL,'public').state,'verified')
    def test_complex_sql_never_accepted(self):
        for change in [
            'DEFAULT 0', 'REFERENCES foreign_table(id)',
            'GENERATED ALWAYS AS IDENTITY',
            'PRIMARY KEY', 'CHECK (Mgpc_TotalBruto > 0)',
        ]:
            with self.subTest(change=change):
                candidate=SQL.replace('Mgpc_TotalBruto NUMERIC(12,2)',
                        'Mgpc_TotalBruto NUMERIC(12,2) '+change)
                self.assertIsNone(table_verify.parse(candidate))
        self.assertIsNone(table_verify.parse(SQL.replace('Mgpc_DataCanc DATE','Mgpc_DataCanc DATE, PRIMARY KEY (Mgpc_Transacao)')))
    def test_type_precision_and_length_differences_stop(self):
        for changed in ['numeric(12,0)','numeric(11,2)','numeric(16,2)','character varying(25)']:
            with self.subTest(changed=changed):
                cols=FakeConn().cols
                cols[1]=FakeConn.col(2,'mgpc_totalbruto',changed)
                v=table_verify.inspect(FakeConn(cols=cols),SQL,'public')
                self.assertEqual(v.state,'mismatch')
                self.assertIn('coluna 2',v.reason)
    def test_extra_column_or_wrong_order_fatal(self):
        cols=FakeConn().cols+[FakeConn.col(4,'extra','text')]
        self.assertEqual(table_verify.inspect(FakeConn(cols=cols),SQL,'public').state,'mismatch')
        cols=[FakeConn.col(1,'mgpc_totalbruto','numeric(12,2)')]+FakeConn().cols[1:]
        self.assertEqual(table_verify.inspect(FakeConn(cols=cols),SQL,'public').state,'mismatch')
    def test_constraints_indexes_triggers_acl_and_owner_fatal(self):
        self.assertEqual(table_verify.inspect(FakeConn(constraints=[('c_check','c')]),SQL,'public').state,'mismatch')
        self.assertEqual(table_verify.inspect(FakeConn(indexes=True),SQL,'public').state,'mismatch')
        self.assertEqual(table_verify.inspect(FakeConn(triggers=True),SQL,'public').state,'mismatch')
        table=list(FakeConn().table); table[10]='{guest=r/postgres}'
        self.assertEqual(table_verify.inspect(FakeConn(table=tuple(table)),SQL,'public').state,'mismatch')
        table=list(FakeConn().table); table[11]=False
        self.assertEqual(table_verify.inspect(FakeConn(table=tuple(table)),SQL,'public').state,'mismatch')
    def test_null_default_identity_generated_and_dropped_fatal(self):
        for kw in [{'default':True},{'identity':'a'},{'generated':'s'},{'dropped':True}]:
            with self.subTest(kw=kw):
                cols=FakeConn().cols
                cols[1]=FakeConn.col(2,'mgpc_totalbruto','numeric(12,2)',**kw)
                self.assertEqual(table_verify.inspect(FakeConn(cols=cols),SQL,'public').state,'mismatch')
        cols=FakeConn().cols
        cols[0]=FakeConn.col(1,'mgpc_transacao','character varying(16)',False)
        self.assertEqual(table_verify.inspect(FakeConn(cols=cols),SQL,'public').state,'mismatch')
    def test_wrong_relation_kind_and_inheritance(self):
        table=list(FakeConn().table); table[1]='v'
        self.assertEqual(table_verify.inspect(FakeConn(table=tuple(table)),SQL,'public').state,'mismatch')
        self.assertEqual(table_verify.inspect(FakeConn(inherit=True),SQL,'public').state,'mismatch')
    def test_specific_guidance(self):
        c,a=guidance.error_guidance('42P07','ddl','relation already exists','CREATE TABLE')
        self.assertIn('tabela',c.lower())
        self.assertIn('equivalentes bloqueiam',a)
        self.assertNotIn('existing-index-policy',a)
        c,a=guidance.error_guidance('42P07','ddl','relation already exists','CREATE SEQUENCE')
        self.assertIn('sequência',c.lower())

if __name__=='__main__': unittest.main()
