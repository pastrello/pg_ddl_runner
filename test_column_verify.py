"""Fail-closed ADD COLUMN verification and index compatibility regression tests.

These mock the catalog boundaries; live PostgreSQL integration is a separate gate.
"""
import unittest
from unittest.mock import Mock
from types import SimpleNamespace
import column_verify
import pgddl
import audit
import index_verify

SQL = 'Alter Table pendfincobapi Add Column Pfca_Release NUMERIC(15,0)'


def column_row(**changes):
    payload=dict(oid=811,kind='r',attnum=7,actual_type='numeric(15,0)',not_null=False,
        default=False,identity='',generated='',local=True,inhcount=0,
        attcoll=0,typcoll=0,type_schema='pg_catalog',typkind='b',
        storage='m',type_storage='m',missing=False,options=False,fdw=False)
    payload.update(changes)
    return tuple(payload.values())


def fake_conn(row=None, constraints=None, enforcing_indexes=None):
    conn=Mock()
    conn.execute.return_value.fetchone.return_value = row if row is not None else column_row()
    conn.execute.return_value.fetchall.side_effect = [([] if constraints is None else constraints),
        ([] if enforcing_indexes is None else enforcing_indexes)]
    return conn


class ColumnVerifierTests(unittest.TestCase):
    def test_exact_golf_15(self):
        req=column_verify.parse(SQL)
        self.assertEqual(req['table'],('pendfincobapi',))
        self.assertEqual(req['column'],'pfca_release')
        self.assertEqual(req['type'],'numeric(15,0)')
        verdict=column_verify.inspect(fake_conn(),SQL,'public')
        self.assertEqual(verdict.state,'verified')
        self.assertEqual(verdict.evidence['requested_type'],verdict.evidence['existing_type'])
    def test_absent_runs_original_sql(self):
        db=fake_conn();db.execute.return_value.fetchone.return_value=None
        self.assertEqual(column_verify.inspect(db,SQL,'public').state,'absent')
    def test_aliases_and_quoted_identifiers(self):
        q='ALTER TABLE "Ops"."Bookings" ADD "Released" VARCHAR(16)'
        request=column_verify.parse(q)
        self.assertEqual(request['table'],('Ops','Bookings'))
        self.assertEqual(request['column'],'Released')
        self.assertEqual(request['type'],'character varying(16)')
        self.assertEqual(column_verify.inspect(fake_conn(column_row(actual_type='character varying(16)',storage='x',type_storage='x',attcoll=100,typcoll=100)),q,'public').state,'verified')
    def test_all_type_or_modifiers_mismatch_stop(self):
        for attr,value in [('actual_type','numeric(15,2)'),('actual_type','numeric(14,0)'),
                           ('actual_type','character varying(10)'),('actual_type','text'),
                           ('not_null',True),('default',True),('identity','a'),
                           ('generated','s'),('local',False),('inhcount',1),
                           ('attcoll',101),('type_schema','custom'),('typkind','d'),
                           ('kind','p'),('storage','x'),('missing',True),
                           ('options',True),('fdw',True)]:
            with self.subTest(attr=attr,value=value):
                row=column_row(**{attr:value})
                verdict=column_verify.inspect(fake_conn(row),SQL,'public')
                self.assertEqual(verdict.state,'mismatch',verdict)
        for q in [SQL+' DEFAULT 0', SQL+' NOT NULL', SQL+' CHECK (Pfca_Release >= 0)',
                  'ALTER TABLE public.pendfincobapi ADD COLUMN pfca_release numeric(15,0) COLLATE "C"']:
            with self.subTest(q=q):
                verdict=column_verify.inspect(fake_conn(),q,'public')
                self.assertEqual(verdict.state,'mismatch')
                self.assertIn('não reconhecidos',verdict.reason)
    def test_column_constraints_block_even_if_type_matches(self):
        for c in [[('ck_pfc','c')],[('uk_pfc','u')],[('fk_pfc','f')]]:
            with self.subTest(c=c):
                verdict=column_verify.inspect(fake_conn(constraints=c),SQL,'public')
                self.assertEqual(verdict.state,'mismatch')
                self.assertIn(c[0][0],verdict.reason)
    def test_unique_index_without_constraint_still_blocks(self):
        verdict=column_verify.inspect(fake_conn(enforcing_indexes=[('uix_pfca_release',)]),SQL,'public')
        self.assertEqual(verdict.state,'mismatch')
        self.assertIn('uix_pfca_release',verdict.reason)
    def test_no_assumption_for_unknown_syntax(self):
        self.assertIsNone(column_verify.normalize_type('NUMERIC(15,0) USING 0'))
        self.assertIsNone(column_verify.normalize_type('varchar(12) NOT NULL'))
        self.assertEqual(column_verify.inspect(fake_conn(),'DROP TABLE pendfincobapi','public').state,'unsupported')
    def test_same_type_with_extra_constraint_is_not_equivalent(self):
        verdict=column_verify.inspect(fake_conn(constraints=[('pfca_release_uniq','u')]),SQL,'public')
        self.assertEqual(verdict.state,'mismatch')
    def test_non_destructive_numeric_precision(self):
        self.assertEqual(column_verify.normalize_type('NUMERIC(15)'), 'numeric(15,0)')
        self.assertEqual(column_verify.normalize_type('DECIMAL(15,0)'), 'numeric(15,0)')
        self.assertEqual(column_verify.normalize_type('TIMESTAMP(3)'), 'timestamp(3) without time zone')
    def test_existing_verification_is_internal_not_cli_toggle(self):
        import contextlib, io
        args=pgddl.build_parser().parse_args(['apply','x.ddl','-d','erp'])
        self.assertFalse(hasattr(args,'existing_column_policy'))
        self.assertFalse(hasattr(args,'existing_index_policy'))
        self.assertFalse(hasattr(args,'existing_table_policy'))
        for option in ('--existing-column-policy','--existing-index-policy','--existing-table-policy'):
            with self.subTest(option=option), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as exc:
                    pgddl.build_parser().parse_args(['apply','x.ddl','-d','erp',option,'stop'])
                self.assertEqual(exc.exception.code,2)
    def test_automatic_column_audited_distinct_from_manual_ack(self):
        data={'registered':True,'total':2,'migrations':[],
             'applied':[dict(step=1,mode='acknowledged',ms=4,line=1,kind='ALTER TABLE ADD COLUMN',
                 detail={'automatic_verified_column':True,
                         'evidence':{'table':'public.pendfincobapi','column':'pfca_release','requested_type':'numeric(15,0)','existing_type':'numeric(15,0)'}},sql=SQL,stamp='2026'),
                 dict(step=2,mode='acknowledged',ms=0,line=2,kind='ALTER TABLE ADD COLUMN',
                     detail={'reason':'lab'},sql=SQL,stamp='2026')],
             'errors':[dict(step=1,state='42701',message='column already exists',stamp='2026')]}
        summary=audit.summarize(data)
        self.assertEqual(summary['verified_existing_column'],1)
        self.assertEqual(summary['acknowledged'],1)
        self.assertEqual(summary['resolved'],1)
        self.assertEqual(summary['unresolved'],0)
        self.assertIn('COLUNAS EQUIVALENTES',summary['status'])
        self.assertIn('public.pendfincobapi.pfca_release',audit.render(data,summary,{'Banco':'erp'}))


class ExistingIndexSafetyRegression(unittest.TestCase):
    def test_index_never_assumes_unique_and_nonunique_equal(self):
        from test_index_verify import catalog_row,fake_conn
        src='CREATE UNIQUE INDEX ix ON config1(cfg1_nome)'
        row=catalog_row(unique=False)
        result=index_verify.inspect(fake_conn(row, [('cfg1_nome',True,True,True)],('public','config1')),src,'public')
        self.assertEqual(result.state,'mismatch')
        self.assertIn('unicidade',result.reason)
    def test_same_index_name_different_table_blocks(self):
        from test_index_verify import fake_conn
        src='CREATE INDEX tgr_grouping_code_idx ON bank_transaction_group_rules(tgr_grouping_code)'
        verdict=index_verify.inspect(fake_conn(actual_table=('public','transaction_grouping_rules')),src,'public')
        self.assertEqual(verdict.state,'mismatch')
        self.assertTrue(verdict.evidence['other_table_name_conflict'])

if __name__=='__main__':
    unittest.main()
