"""A crew line starts on the person's assigned contract but can be charged to
another one (e.g. 3 hrs of shuttle driving on a driller's shift). Such lines
are tagged "Not their assigned contract"."""
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from timesheets.models import Contract, Crews, MinerLevel, OperationsEntry, OperationsHeader, Opscategory
from users.models import Accesslevel, Department, Roles, User


class ContractChoiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        dept = Department.objects.create(departmentname='Ops')
        levels = {lvl: Accesslevel.objects.get_or_create(accessid=lvl, defaults={'accessrole': f'L{lvl}'})[0]
                  for lvl in (5, 8)}
        roles = {lvl: Roles.objects.create(rolename=f'R{lvl}', departmentid=dept, accessid=a) for lvl, a in levels.items()}
        cls.crew = Crews.objects.create(crewname='A')
        cls.level = MinerLevel.objects.get_or_create(levelcode='1', defaults={'sortorder': 2})[0]
        cls.drilling = Contract.objects.create(contractcode='TST-DRL', contracttitle='Drilling')
        cls.drilling.levels.add(cls.level)
        cls.shuttle = Contract.objects.create(contractcode='TST-SHT', contracttitle='Shuttle')
        cls.retired = Contract.objects.create(contractcode='TST-OLD', contracttitle='Old', isactive=0)
        cls.cat = Opscategory.objects.create(categoryname='Regular', isproductive=1, ispayable=True)

        def mk(eid, lvl, **extra):
            return User.objects.create(employeeid=eid, firstname=eid, lastname='T', phonenumber='0',
                                       roleid=roles[lvl], isactive=True, hasaccess=True, is_temporary=False, **extra)
        cls.shifter = mk('SH', 5, crewid=cls.crew)
        cls.driller = mk('DR', 8, employmenttype='Contract', minerlevel=cls.level, contractid=cls.drilling)

    def setUp(self):
        self.header = OperationsHeader.objects.create(shifterid=self.shifter, shiftdate=timezone.localdate(),
                                                      shifttype='Day', crewid=self.crew)
        self.url = reverse('ops_sheet', args=[self.header.pk])
        self.client.force_login(self.shifter)

    def add(self, contract, hours):
        return self.client.post(self.url, {'action': 'add_row', 'employeeid': self.driller.pk, 'contractid': contract.pk,
                                           'category_selection': f'oc_{self.cat.pk}', 'hoursworked': hours,
                                           'remarks': 'work'})

    def test_split_shift_charges_each_line_to_its_contract(self):
        self.add(self.drilling, '7')
        self.add(self.shuttle, '3')
        lines = OperationsEntry.objects.filter(opsheaderid=self.header).order_by('pk')
        self.assertEqual([l.contractid_id for l in lines], [self.drilling.pk, self.shuttle.pk])
        self.assertEqual([l.off_assigned_contract for l in lines], [False, True])
        self.assertEqual(self.driller.__class__.objects.get(pk=self.driller.pk).contractid_id, self.drilling.pk)

    def test_tag_shows_on_the_sheet(self):
        self.add(self.shuttle, '3')
        html = self.client.get(self.url).content.decode()
        self.assertIn('Not their assigned contract (TST-DRL)', html)
        self.assertIn('<optgroup label="Their level">', html)
        self.assertIn('<optgroup label="Other contracts">', html)

    def test_edit_can_move_a_line_to_another_contract(self):
        self.add(self.drilling, '3')
        line = OperationsEntry.objects.get(opsheaderid=self.header)
        resp = self.client.post(self.url, {'action': 'edit_row', 'entryid': line.pk, 'contractid': self.shuttle.pk,
                                           'category_selection': f'oc_{self.cat.pk}', 'hoursworked': '3',
                                           'remarks': 'shuttle'}, HTTP_X_REQUESTED_WITH='fetch').json()
        self.assertTrue(resp['ok'])
        line.refresh_from_db()
        self.assertEqual(line.contractid_id, self.shuttle.pk)
        self.assertTrue(line.off_assigned_contract)

    def test_inactive_contract_refused(self):
        self.add(self.retired, '3')
        self.assertFalse(OperationsEntry.objects.filter(opsheaderid=self.header).exists())

    def test_no_contract_posted_falls_back_to_assigned(self):
        self.client.post(self.url, {'action': 'add_row', 'employeeid': self.driller.pk, 'contractid': '',
                                    'category_selection': f'oc_{self.cat.pk}', 'hoursworked': '8', 'remarks': 'work'})
        line = OperationsEntry.objects.get(opsheaderid=self.header)
        self.assertEqual(line.contractid_id, self.drilling.pk)
        self.assertFalse(line.off_assigned_contract)
