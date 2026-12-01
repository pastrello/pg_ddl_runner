"""Catalog-verification security regression tests; no PostgreSQL needed."""
import unittest
from unittest.mock import Mock
import index_verify
import audit
from types import SimpleNamespace

SIMPLE = 'CREATE INDEX tgr_grouping_code_idx ON bank_transaction_group_rules(tgr_grouping_code)'


def catalog_row(**changes):
    columns = dict(oid=55,kind='i',options=None,persistence='p',tablespace=0,
        table_oid=44,table_kind='r',unique=False,primary=False,exclusion=False,
        valid=True,ready=True,live=True,nkeys=1,natts=1,pred=True,expr=True,
        nnd=False,method='btree',constraint=False,
        definition='CREATE INDEX tgr_grouping_code_idx ON public.bank_transaction_group_rules USING btree (tgr_grouping_code)')
    columns.update(changes)
    return tuple(columns.values())


def fake_conn(row=None, keyrows=None, actual_table=('public','bank_transaction_group_rules')):
    connection=Mock()
    returns=[row if row is not None else catalog_row(),actual_table]
    connection.execute.return_value.fetchone.side_effect=returns
    connection.execute.return_value.fetchall.return_value=keyrows if keyrows is not None else [('tgr_grouping_code',True,True,True)]
    return connection


class IndexVerifierTests(unittest.TestCase):
    def test_real_ddl_4822(self):
        parsed=index_verify.parse(SIMPLE)
        self.assertEqual(parsed,{'index':'tgr_grouping_code_idx',
            'table':('bank_transaction_group_rules',), 'keys':('tgr_grouping_code',), 'unique':False})
        self.assertEqual(index_verify.inspect(fake_conn(),SIMPLE,'public').state,'verified')

    def test_explicit_unique_equivalence(self):
        sql='CREATE UNIQUE INDEX "IDX_A" ON "Sales"."Config"("Name", "Other")'
        actual=('Sales','Config')
        conn=fake_conn(catalog_row(unique=True,nkeys=2,natts=2),
                       [('Name',True,True,True),('Other',True,True,True)],actual)
        result=index_verify.inspect(conn,sql,'public')
        self.assertEqual(result.state,'verified')
        self.assertEqual(result.evidence['index'],'Sales.IDX_A')

    def test_absent_index_allows_normal_ddl(self):
        conn=Mock();conn.execute.return_value.fetchone.return_value=None
        self.assertEqual(index_verify.inspect(conn,SIMPLE,'public').state,'absent')

    def test_complex_sql_cannot_be_automatically_skipped(self):
        cases=['CREATE INDEX ix ON t(x DESC)','CREATE INDEX ix ON t(x) WHERE x IS NOT NULL',
               'CREATE INDEX ix ON t(x) INCLUDE (y)', 'CREATE INDEX ix ON t(lower(x))',
               'CREATE INDEX ix ON t USING hash(x)','CREATE INDEX ix ON ONLY t(x)',
               'CREATE INDEX ix ON t(x COLLATE "C")',
               'CREATE INDEX ix ON t(x text_pattern_ops)',
               'CREATE INDEX ix ON t(x) WITH (fillfactor=60)',
               'CREATE INDEX ix ON t(x) TABLESPACE fast']
        for sql in cases:
            with self.subTest(sql=sql):
                conn=Mock()
                r=index_verify.inspect(conn,sql,'public')
                self.assertEqual(r.state,'unsupported');self.assertEqual(conn.execute.call_count,0)

    def test_same_name_not_enough(self):
        cases=[(dict(unique=True),None),(dict(valid=False),None),
               (dict(method='hash'),None),(dict(nkeys=2,natts=2),None),
               (dict(pred=False),None),(dict(expr=False),None),
               (dict(nnd=True),None),(dict(constraint=True),None),
               (dict(options=['fillfactor=70']),None),(dict(tablespace=16891),None),
               (dict(kind='p'),None),(dict(persistence='u'),None),
               ({}, [('another_column',True,True,True)]),
               ({}, [('tgr_grouping_code',False,True,True)]),
               ({}, [('tgr_grouping_code',True,False,True)]),
               ({}, [('tgr_grouping_code',True,True,False)])]
        for opts,keys in cases:
            with self.subTest(opts=opts,keys=keys):
                result=index_verify.inspect(fake_conn(catalog_row(**opts),keys),SIMPLE,'public')
                self.assertEqual(result.state,'mismatch')

    def test_wrong_table_never_equivalent(self):
        conn=fake_conn(actual_table=('public','wrong_table'))
        self.assertEqual(index_verify.inspect(conn,SIMPLE,'public').state,'mismatch')

    def test_index_name_can_belong_to_nonindex(self):
        result=index_verify.inspect(fake_conn(catalog_row(kind='r',table_oid=None)),SIMPLE,'public')
        self.assertEqual(result.state,'mismatch')

    def test_status_distinguishes_auto_and_manual(self):
        data={'registered':True,'total':2,'migrations':[],
              'applied':[dict(step=1,mode='acknowledged',detail={'automatic_verified_index':True,'evidence':{'index':'public.ix','existing_sql':'CREATE INDEX ix ON public.t USING btree (x)'}},kind='CREATE INDEX',ms=5,line=1,sql='CREATE INDEX ix ON t(x)',stamp='2026'),
                         dict(step=2,mode='acknowledged',detail={'reason':'lab'},kind='CREATE INDEX',ms=0,line=2,sql='CREATE INDEX iy ON t(y)',stamp='2026')],
              'errors':[dict(step=1,state='42P07',message='already exists',stamp='2026')]}
        summary=audit.summarize(data)
        self.assertEqual(summary['verified_existing_index'],1)
        self.assertEqual(summary['acknowledged'],1)
        self.assertEqual(summary['resolved'],1)
        self.assertEqual(summary['unresolved'],0)
        html=audit.render(data,summary,{'Banco':'erp'})
        self.assertIn('Índices existentes equivalentes',html)
        self.assertIn('public.ix',html)
        self.assertIn('lab',html)

if __name__=='__main__': unittest.main()
