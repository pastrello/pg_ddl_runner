"""Testes do resumo final focado em impedimentos de apply."""
import unittest
from dataclasses import dataclass
from unittest.mock import Mock

import dryrun_issues


@dataclass
class Step:
    number: int
    line: int


class CollectorTests(unittest.TestCase):
    def test_only_actual_issues_in_final_summary_and_sort_by_step(self):
        c=dryrun_issues.Collector()
        c.add(Step(18,76),'CREATE_ADD_EXISTENTE_DIVERGENTE','public.movgerpendfinc','ACL adicional',True)
        c.add(Step(15,73),'CREATE_ADD_EXISTENTE_EQUIVALENTE','public.pendfincobapi.pfca_release','igual',True)
        c.add(Step(5012,5922),'CREATE_ADD_EXISTENTE_REVISAO_MANUAL','public.mfvp_release_seq','estado desconhecido',True)
        c.add(Step(25,83),'ALVO_AUSENTE','public.outro','tabela ausente')
        c.add(Step(15,73),'CREATE_ADD_EXISTENTE_EQUIVALENTE','public.pendfincobapi.pfca_release','igual',True)
        log=Mock()
        c.render(log)
        self.assertEqual(len(c.issues),4)
        lines=[' '.join(map(str,call.args)) for call in log.warning.call_args_list]
        text='\n'.join(lines)
        self.assertIn('BLOQUEIOS POR CREATE/ADD JÁ EXISTENTE: %d | OUTROS IMPEDIMENTOS POTENCIAIS: %d 3 1',text)
        self.assertIn('CREATE/ADD: objeto já existe (equivalente)',text)
        self.assertIn('CREATE/ADD: objeto já existe (divergente)',text)
        self.assertIn('Alvo necessário ausente',text)
        self.assertLess(text.index('public.pendfincobapi.pfca_release'),text.index('public.movgerpendfinc'))

    def test_limit_informs_omitted_and_verbose_lists_all(self):
        c=dryrun_issues.Collector()
        for i in range(32):
            c.add(Step(i+1,100+i),'CREATE_ADD_EXISTENTE_EQUIVALENTE',f'public.t{i}','ja existe',True)
        log=Mock()
        c.render(log,verbose=False,limit=10)
        text='\n'.join(str(call.args) for call in log.warning.call_args_list)
        self.assertIn('mais %d bloqueio(s) omitido(s)',text)
        self.assertNotIn('public.t31',text)
        log.reset_mock()
        c.render(log,verbose=True)
        text='\n'.join(str(call.args) for call in log.warning.call_args_list)
        self.assertIn('public.t31',text)

    def test_no_issues_does_not_claim_apply_guarantee(self):
        log=Mock()
        dryrun_issues.Collector().render(log)
        msg='\n'.join(str(call.args) for call in log.info.call_args_list)
        self.assertIn('NÃO garante sucesso do apply',msg)
        self.assertFalse(log.warning.called)

    def test_potential_conflict_is_not_called_certain(self):
        c=dryrun_issues.Collector()
        c.add(Step(5,21),'LOCK_POTENCIAL','public.produtos','sessão concorrente')
        log=Mock(); c.render(log)
        msg='\n'.join(str(call.args) for call in log.warning.call_args_list)
        self.assertIn("('BLOQUEIOS POR CREATE/ADD JÁ EXISTENTE: %d | OUTROS IMPEDIMENTOS POTENCIAIS: %d', 0, 1)",msg)
        self.assertIn('OUTROS IMPEDIMENTOS POTENCIAIS',msg)
        self.assertNotIn('BLOQUEIOS CONFIRMADOS NESTA FOTOGRAFIA',msg)

if __name__=='__main__': unittest.main()
