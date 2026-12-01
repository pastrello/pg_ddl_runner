"""Guidance must be intelligible and must never recommend blind bypass."""
import unittest
import guidance
import index_verify

class GuidanceTests(unittest.TestCase):
    def test_known_sqlstates(self):
        for code,term in [('23505','duplicados'),('42P07','nome'),('40P01','deadlock'),('55P03','lock'),
                          ('42P01','objeto'),('42501','permissão'),('53100','espaço'),('53200','memória'),
                          ('08006','conexão')]:
            with self.subTest(code=code):
                cause,action=guidance.error_guidance(code)
                self.assertIn(term,cause.lower())
                self.assertTrue(action)
                self.assertNotIn('faça ack automaticamente',action.lower())
    def test_ssl_disconnect(self):
        cause,action=guidance.error_guidance(None,'ddl','SSL error: unexpected eof while reading')
        self.assertIn('conexão',cause.lower());self.assertIn('status',action)
    def test_commit_unknown(self):
        cause,action=guidance.error_guidance(None,'commit')
        self.assertIn('COMMIT',cause)
        self.assertIn('status',action)
    def test_index_collision_guidance(self):
        verdict=index_verify.Verdict('mismatch','índice pertence a outra tabela',
            {'existing_sql':'CREATE INDEX ix ON public.b USING btree(x)', 'existing_table':'public.b',
             'other_table_name_conflict':True})
        cause,action=guidance.index_conflict_guidance(verdict,False)
        self.assertIn('public.b',cause);self.assertIn('rename-verified',action)
        _,action=guidance.index_conflict_guidance(verdict,True)
        self.assertIn('não remova',action.lower())

if __name__=='__main__': unittest.main()
