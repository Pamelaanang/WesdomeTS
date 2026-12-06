"""Operations-only mode: on-hold roles and Maintenance pages are switched off,
Operations (including Captains' and Shifters' personal sheets) stays on."""
from django.test import TestCase, override_settings
from django.urls import reverse

from timesheets.models import Crews
from users.models import Accesslevel, Department, Roles, User
from users.operations_only import HOLD_MESSAGE


@override_settings(OPERATIONS_ONLY=True)
class OperationsOnlyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ops = Department.objects.create(departmentname='Operations')
        cls.maint = Department.objects.create(departmentname='Mine Maintenance')
        finance = Department.objects.create(departmentname='Finance')
        levels = {lvl: Accesslevel.objects.get_or_create(accessid=lvl, defaults={'accessrole': f'L{lvl}'})[0]
                  for lvl in range(1, 10)}
        dept_for = {3: cls.maint, 6: cls.maint, 9: cls.maint, 7: finance}
        roles = {lvl: Roles.objects.create(rolename=f'R{lvl}', departmentid=dept_for.get(lvl, cls.ops), accessid=a)
                 for lvl, a in levels.items()}
        crew = Crews.objects.create(crewname='A')

        def mk(eid, lvl, **extra):
            return User.objects.create(employeeid=eid, firstname=eid, lastname='T', phonenumber='0',
                                       roleid=roles[lvl], isactive=True, hasaccess=True, is_temporary=False, **extra)
        cls.admin = mk('ADM', 1)
        cls.supt = mk('SUP', 2)
        cls.supervisor = mk('SPV', 3)
        cls.captain = mk('CAP', 4, supervisorid=cls.supt)
        cls.shifter = mk('SHF', 5, crewid=crew, employmenttype='Staff')
        cls.business = mk('BUS', 6, supervisorid=cls.supervisor)
        cls.payroll = mk('PAY', 7)
        cls.maint_crew = mk('MNT', 9, supervisorid=cls.supervisor)

    def get(self, user, name, *args):
        self.client.force_login(user)
        return self.client.get(reverse(name, args=args))

    def assertOnHold(self, resp):
        self.assertRedirects(resp, reverse('profile'), fetch_redirect_response=False)

    def test_on_hold_roles_keep_only_their_profile(self):
        for user, page in ((self.maint_crew, 'my_drafts'), (self.business, 'my_business_drafts'),
                           (self.supervisor, 'business_approval_inbox'), (self.supervisor, 'supervisor_approved')):
            self.assertOnHold(self.get(user, page))
            html = self.get(user, 'profile').content.decode()
            self.assertIn('id="on-hold-notice"', html, user.employeeid)
            self.assertNotIn(reverse(page), html, user.employeeid)

    def test_block_message(self):
        self.client.force_login(self.maint_crew)
        resp = self.client.get(reverse('my_drafts'), follow=True)
        self.assertContains(resp, HOLD_MESSAGE)

    def test_maintenance_pages_blocked_for_payroll(self):
        for page, args in (('payroll_unprocessed', ()), ('payroll_processed_maintenance', ()),
                           ('payroll_unprocessed_dept', (self.maint.pk,))):
            self.assertOnHold(self.get(self.payroll, page, *args))
        html = self.get(self.payroll, 'profile').content.decode()
        self.assertNotIn(reverse('payroll_unprocessed'), html)
        self.assertNotIn(reverse('payroll_processed_maintenance'), html)
        self.assertIn(reverse('payroll_ops_unprocessed'), html)

    def test_payroll_business_and_bonus_pages_only_for_operations(self):
        for page in ('payroll_business_unprocessed_dept', 'payroll_processed_business_dept',
                     'payroll_employee_bonuses_dept'):
            self.assertEqual(self.get(self.payroll, page, self.ops.pk).status_code, 200, page)
            self.assertOnHold(self.get(self.payroll, page, self.maint.pk))
        for page in ('payroll_business_unprocessed', 'payroll_employee_bonuses'):
            html = self.get(self.payroll, page).content.decode()
            self.assertIn(reverse(page + '_dept', args=[self.ops.pk]), html, page)
            self.assertNotIn(reverse(page + '_dept', args=[self.maint.pk]), html, page)

    def test_operations_stays_on(self):
        pages = [
            (self.captain, 'my_business_drafts'), (self.captain, 'business_approval_inbox'),
            (self.captain, 'ops_approval_inbox'), (self.captain, 'bonus_members'),
            (self.shifter, 'my_business_drafts'), (self.shifter, 'my_ops_sheets'),
            (self.supt, 'business_approval_inbox'), (self.supt, 'bonus_members'),
            (self.supt, 'superintendent_ops_daily'), (self.supt, 'crew_management'),
            (self.payroll, 'payroll_ops_unprocessed'), (self.payroll, 'payroll_business_unprocessed'),
            (self.admin, 'user_list'), (self.admin, 'timesheet_search'),
        ]
        for user, page in pages:
            self.assertEqual(self.get(user, page).status_code, 200, (user.employeeid, page))
        html = self.get(self.captain, 'profile').content.decode()
        self.assertNotIn('id="on-hold-notice"', html)
        self.assertIn(reverse('my_business_drafts'), html)

    @override_settings(OPERATIONS_ONLY=False)
    def test_switching_off_brings_everything_back(self):
        self.assertEqual(self.get(self.maint_crew, 'my_drafts').status_code, 200)
        self.assertEqual(self.get(self.business, 'my_business_drafts').status_code, 200)
        self.assertEqual(self.get(self.payroll, 'payroll_unprocessed').status_code, 200)
        self.assertEqual(self.get(self.payroll, 'payroll_unprocessed_dept', self.maint.pk).status_code, 200)
        self.assertNotIn('id="on-hold-notice"', self.get(self.maint_crew, 'profile').content.decode())
