"""Crew sheet rows saved in the background: one row at a time or "Save all",
answered with JSON so other open rows aren't lost to a page reload."""
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from timesheets.models import (
    Contract, Crews, MinerLevel, OperationsEntry, OperationsHeader, Opscategory,
)
from users.models import Accesslevel, Department, Roles, User

FETCH = {'HTTP_X_REQUESTED_WITH': 'fetch'}


class RowSaveTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        dept = Department.objects.create(departmentname='Ops')
        levels = {lvl: Accesslevel.objects.get_or_create(accessid=lvl, defaults={'accessrole': f'L{lvl}'})[0]
                  for lvl in (5, 8)}
        roles = {lvl: Roles.objects.create(rolename=f'R{lvl}', departmentid=dept, accessid=a) for lvl, a in levels.items()}
        crew = Crews.objects.create(crewname='A')
        level = MinerLevel.objects.get_or_create(levelcode='1', defaults={'sortorder': 2})[0]
        cls.contract = Contract.objects.create(contractcode='C1', contracttitle='One')
        cls.cat = Opscategory.objects.create(categoryname='Regular', isproductive=1, ispayable=True)

        def mk(eid, lvl, **extra):
            return User.objects.create(employeeid=eid, firstname=eid, lastname='T', phonenumber='0',
                                       roleid=roles[lvl], isactive=True, hasaccess=True, is_temporary=False, **extra)
        cls.shifter = mk('SH', 5, crewid=crew)
        cls.m1 = mk('M1', 8, employmenttype='Contract', minerlevel=level, contractid=cls.contract)
        cls.m2 = mk('M2', 8, employmenttype='Contract', minerlevel=level, contractid=cls.contract)
        cls.header = OperationsHeader.objects.create(shifterid=cls.shifter, shiftdate=timezone.localdate(),
                                                     shifttype='Day', crewid=crew, startedat=timezone.now())
        cls.e1 = OperationsEntry.objects.create(opsheaderid=cls.header, employeeid=cls.m1, contractid=cls.contract,
                                                hoursworked=0)
        cls.e2 = OperationsEntry.objects.create(opsheaderid=cls.header, employeeid=cls.m2, contractid=cls.contract,
                                                hoursworked=0)

    def setUp(self):
        self.client.force_login(self.shifter)
        self.url = reverse('ops_sheet', args=[self.header.pk])

    def row(self, entry, hours, **extra):
        return {'action': 'edit_row', 'entryid': entry.pk, 'contractid': self.contract.pk,
                'category_selection': f'oc_{self.cat.pk}', 'hoursworked': hours,
                'remarks': 'Drilled 4 rounds', **extra}

    def test_background_save_answers_with_json(self):
        resp = self.client.post(self.url, self.row(self.e1, '10'), **FETCH)
        self.assertEqual(resp.json(), {'ok': True})
        self.e1.refresh_from_db()
        self.assertEqual(self.e1.hoursworked, Decimal('10'))

    def test_a_bad_row_is_refused_and_others_still_save(self):
        bad = self.client.post(self.url, self.row(self.e1, '30'), **FETCH).json()
        self.assertFalse(bad['ok'])
        self.assertIn('hours', bad['error'].lower())
        good = self.client.post(self.url, self.row(self.e2, '8'), **FETCH).json()
        self.assertTrue(good['ok'])
        self.e1.refresh_from_db()
        self.e2.refresh_from_db()
        self.assertEqual((self.e1.hoursworked, self.e2.hoursworked), (Decimal('0'), Decimal('8')))

    def test_plain_form_post_still_redirects(self):
        resp = self.client.post(self.url, self.row(self.e1, '9'))
        self.assertRedirects(resp, self.url, fetch_redirect_response=False)

    def test_page_has_edit_all_and_row_ids(self):
        html = self.client.get(self.url).content.decode()
        self.assertIn('id="edit-all-btn"', html)
        self.assertIn('id="save-all-btn"', html)
        self.assertIn(f'id="row-{self.e1.pk}"', html)
        self.assertIn(f'id="edit-row-{self.e1.pk}"', html)
        self.assertIn('data-edit-btn', html)
