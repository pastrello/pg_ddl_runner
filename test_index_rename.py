"""Deterministic safe index-name override tests; no database needed."""
import unittest
import re
import index_verify
import pgddl
import audit
from unittest.mock import Mock
from pathlib import Path
import tempfile

CREATE='CREATE INDEX tgr_grouping_code_idx ON bank_transaction_group_rules(tgr_grouping_code)'

class AlternativeNameTests(unittest.TestCase):
    def test_deterministic_and_parser_compatible(self):
        name=index_verify.alternative_name(CREATE,'public')
        self.assertRegex(name,r'^tgr_grouping_code_idx_pgddl_[0-9a-f]{10}$')
        self.assertEqual(name,index_verify.alternative_name(CREATE,'public'))
        self.assertNotEqual(name,index_verify.alternative_name(CREATE,'staging'))
        alternate=index_verify.replace_index_name(CREATE,name)
        parsed=index_verify.parse(alternate)
        self.assertEqual(parsed['table'],('bank_transaction_group_rules',))
        self.assertEqual(parsed['keys'],('tgr_grouping_code',))
        self.assertFalse(parsed['unique'])
        self.assertEqual(parsed['index'],name)
        self.assertEqual(alternate,'CREATE INDEX "'+name+'" ON bank_transaction_group_rules(tgr_grouping_code)')
    def test_long_name_truncated_safely(self):
        sql='CREATE UNIQUE INDEX '+('q'*61)+' ON public.t(a,b)'
        name=index_verify.alternative_name(sql,'public')
        self.assertEqual(len(name.encode()),63)
        self.assertTrue(name.endswith('_pgddl_'+index_verify.alternative_name(sql,'public').split('_pgddl_')[1]))
        rewritten=index_verify.replace_index_name(sql,name)
        self.assertTrue(index_verify.parse(rewritten)['unique'])
        self.assertEqual(index_verify.parse(rewritten)['keys'],('a','b'))
    def test_quoted_mixed_case_is_rejected_as_opt_in_fallback(self):
        sql='CREATE INDEX "Some_Index" ON public.t(x)'
        name=index_verify.alternative_name(sql,'public')
        with self.assertRaises(ValueError):index_verify.replace_index_name(sql,name)
    def test_complex_create_not_rewritten(self):
        for sql in ['CREATE INDEX ix ON t(a DESC)', 'CREATE INDEX ix ON t(lower(a))']:
            with self.subTest(sql=sql):
                with self.assertRaises(ValueError): index_verify.alternative_name(sql,'public')
                with self.assertRaises(ValueError): index_verify.replace_index_name(sql,'ix_pgddl_1234567890')
    def test_conflict_other_table_evidence(self):
        from test_index_verify import fake_conn
        found=index_verify.inspect(fake_conn(actual_table=('public','transaction_grouping_rules')),CREATE,'public')
        self.assertEqual(found.state,'mismatch')
        self.assertTrue(found.evidence['other_table_name_conflict'])
        self.assertEqual(found.evidence['existing_table'],'public.transaction_grouping_rules')
        found=index_verify.inspect(fake_conn(actual_table=('public','bank_transaction_group_rules')),CREATE,'public')
        self.assertFalse(found.evidence['other_table_name_conflict'])
    def test_parser_defaults_and_requirements(self):
        p=pgddl.build_parser()
        a=p.parse_args(['apply','x.ddl','-d','erp'])
        self.assertEqual(a.existing_index_policy,'stop')
        self.assertEqual(a.index_name_conflict_policy,'stop')
        a=p.parse_args(['apply','x.ddl','-d','erp','--existing-index-policy','verify','--index-name-conflict-policy','rename-verified'])
        self.assertEqual(a.index_name_conflict_policy,'rename-verified')
    def test_audit_renamed_index(self):
        d={'registered':True,'total':1,'migrations':[],
            'applied':[dict(step=1,mode='executed',kind='CREATE INDEX',line=1,sql=CREATE,ms=42,
                detail={'automatic_renamed_index':True,'verification':'INDEX_NAME_COLLISION_OTHER_TABLE',
                        'index_name_override':'tgr_grouping_code_idx_pgddl_abcdef1234',
                        'effective_sql':'CREATE INDEX "tgr_grouping_code_idx_pgddl_abcdef1234" ON bank_transaction_group_rules(tgr_grouping_code)',
                        'name_collision':{'index':'public.tgr_grouping_code_idx','existing_table':'public.transaction_grouping_rules'}},stamp='2026')],
            'errors':[dict(step=1,state='42P07',message='relation already exists',stamp='2026')]}
        summary=audit.summarize(d)
        self.assertEqual(summary['renamed_index'],1)
        self.assertEqual(summary['executed'],1)
        self.assertEqual(summary['unresolved'],0)
        self.assertEqual(summary['resolved'],1)
        self.assertIn('NOMES ALTERNATIVOS',summary['status'])
        content=audit.render(d,summary,{'Banco':'erp'})
        self.assertIn('tgr_grouping_code_idx_pgddl_abcdef1234',content)
        self.assertIn('public.transaction_grouping_rules',content)
    def test_validate_alias_name(self):
        name=index_verify.alternative_name(CREATE,'public')
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'x.ddl';p.write_text(CREATE+';');m=pgddl.load_manifest(p)
        conn=Mock();conn.execute.return_value.fetchone.side_effect=[(3,'r'),(False,True,'btree',True,['tgr_grouping_code'])]
        rows=audit.validate(conn,m,[dict(step=1,detail={'index_name_override':name})],
            'public',pgddl.target,pgddl.canonical_name,pgddl.column_request,pgddl.index_request)
        self.assertEqual(rows[0]['status'],'OK')
        self.assertIn(name,str(conn.mock_calls))

if __name__=='__main__': unittest.main()
