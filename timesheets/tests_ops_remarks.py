"""Crew sheet remarks: one per line, required before submitting; preloaded from
the person's last submitted line and marked "from last shift" until changed or
ticked "still accurate"."""
import datetime

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from timesheets.models import Contract, Crews, MinerLevel, OperationsEntry, OperationsHeader, Opscategory
from timesheets.views import _last_submitted_remark
from users.models import Accesslevel, Department, Roles, User

FETCH = {'HTTP_X_REQUESTED_WITH': 'fetch'}


class RemarksTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        dept = Department.objects.create(departmentname='Ops')
        levels = {lvl: Accesslevel.objects.get_or_create(accessid=lvl, defaults={'accessrole': f'L{lvl}'})[0]
                  for lvl in (5, 8)}
        roles = {lvl: Roles.objects.create(rolename=f'R{lvl}', departmentid=dept, accessid=a) for lvl, a in levels.items()}
        cls.crew = Crews.objects.create(crewname='A')
        level = MinerLevel.objects.get_or_create(levelcode='1', defaults={'sortorder': 2})[0]
        cls.contract = Contract.objects.create(contractcode='C1', contracttitle='One')
        cls.cat = Opscategory.objects.create(categoryname='Regular', isproductive=1, ispayable=True)

        def mk(eid, lvl, **extra):
            return User.objects.create(employeeid=eid, firstname=eid, lastname='T', phonenumber='0',
                                       roleid=roles[lvl], isactive=True, hasaccess=True, is_temporary=False, **extra)
        cls.shifter = mk('SH', 5, crewid=cls.crew)
        cls.miner = mk('M1', 8, employmenttype='Contract', minerlevel=level, contractid=cls.contract)
        # Yesterday's submitted sheet and a newer draft, each with a remark.
        old = OperationsHeader.objects.create(shifterid=cls.shifter, shiftdate=timezone.localdate() - datetime.timedelta(days=1),
                                              shifttype='Day', crewid=cls.crew, overallstatus='Submitted',
                                              startedat=timezone.now())
        OperationsEntry.objects.create(opsheaderid=old, employeeid=cls.miner, contractid=cls.contract,
                                       opscategoryid=cls.cat, hoursworked=12, remarks='Bolting 3 rounds', linestatus='New')

    def setUp(self):
        self.header = OperationsHeader.objects.create(shifterid=self.shifter, shiftdate=timezone.localdate(),
                                                      shifttype='Night', crewid=self.crew, startedat=timezone.now())
        self.client.force_login(self.shifter)
        self.url = reverse('ops_sheet', args=[self.header.pk])

    def line(self, **kw):
        values = dict(opsheaderid=self.header, employeeid=self.miner, contractid=self.contract,
                      opscategoryid=self.cat, hoursworked=12)
        values.update(kw)
        return OperationsEntry.objects.create(**values)

    def edit(self, entry, remark, **extra):
        return self.client.post(self.url, {'action': 'edit_row', 'entryid': entry.pk, 'contractid': self.contract.pk,
                                           'category_selection': f'oc_{self.cat.pk}', 'hoursworked': '12',
                                           'remarks': remark, **extra}, **FETCH).json()

    def submit(self):
        self.client.post(self.url, {'action': 'submit_sheet'})
        self.header.refresh_from_db()
        return self.header.overallstatus

    def test_last_submitted_remark_skips_drafts(self):
        self.line(remarks='Draft remark')
        self.assertEqual(_last_submitted_remark(self.miner), 'Bolting 3 rounds')

    def test_a_line_without_a_remark_cannot_be_saved(self):
        entry = self.line(remarks='x')
        resp = self.edit(entry, '  ')
        self.assertFalse(resp['ok'])
        self.assertIn('remark', resp['error'])

    def test_submit_refused_without_remark(self):
        self.line(remarks=None)
        self.assertEqual(self.submit(), 'Draft')

    def test_carried_remark_blocks_until_ticked(self):
        entry = self.line(remarks='Bolting 3 rounds', remarks_carried=True)
        html = self.client.get(self.url).content.decode()
        self.assertIn('from last shift', html)
        self.assertIn(f'id="remarksok-edit-{entry.pk}"', html)
        self.assertEqual(self.submit(), 'Draft')
        self.assertTrue(self.edit(entry, 'Bolting 3 rounds')['ok'])  # saved, but not confirmed
        entry.refresh_from_db()
        self.assertTrue(entry.remarks_carried)
        self.edit(entry, 'Bolting 3 rounds', remarks_ok='1')
        entry.refresh_from_db()
        self.assertFalse(entry.remarks_carried)
        self.assertEqual(self.submit(), 'Submitted')

    def test_changing_the_remark_clears_the_mark(self):
        entry = self.line(remarks='Bolting 3 rounds', remarks_carried=True)
        self.edit(entry, 'Scaled the back, 2 rounds')
        entry.refresh_from_db()
        self.assertFalse(entry.remarks_carried)
        self.assertEqual(self.submit(), 'Submitted')

    def test_added_row_with_preloaded_remark_is_marked(self):
        base = {'action': 'add_row', 'employeeid': self.miner.pk, 'contractid': self.contract.pk,
                'category_selection': f'oc_{self.cat.pk}', 'hoursworked': '12'}
        self.client.post(self.url, {**base, 'remarks': 'Bolting 3 rounds'})
        self.client.post(self.url, {**base, 'hoursworked': '0.5', 'remarks': 'Bolting 3 rounds', 'remarks_ok': '1'})
        flags = list(OperationsEntry.objects.filter(opsheaderid=self.header).order_by('pk')
                     .values_list('remarks_carried', flat=True))
        self.assertEqual(flags, [True, False])

    def test_prefill_offers_last_remark(self):
        html = self.client.get(self.url).content.decode()
        self.assertIn('"remarks": "Bolting 3 rounds"', html)
