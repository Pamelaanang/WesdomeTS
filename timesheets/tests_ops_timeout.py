"""Crew sheets that time out 72 hours after being started: sheets with hours are
auto-submitted (0-hour rows dropped, labelled for the Captain); sheets with no
hours are removed and the Shifter is prompted to redo them. All of it is logged."""
import datetime

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from timesheets.models import (
    Auditlog, Contract, Crews, MinerLevel, OperationsEntry, OperationsHeader, Opscategory, TimedOutSheet,
)
from users.models import Accesslevel, Department, Roles, User


class _CrewSheetCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        dept = Department.objects.create(departmentname='Ops')
        levels = {lvl: Accesslevel.objects.get_or_create(accessid=lvl, defaults={'accessrole': f'L{lvl}'})[0]
                  for lvl in (4, 5, 8)}
        roles = {lvl: Roles.objects.create(rolename=f'R{lvl}', departmentid=dept, accessid=a) for lvl, a in levels.items()}
        cls.crew = Crews.objects.create(crewname='A')
        level = MinerLevel.objects.get_or_create(levelcode='1', defaults={'sortorder': 2})[0]
        cls.contract = Contract.objects.create(contractcode='C1', contracttitle='One')
        cls.cat = Opscategory.objects.create(categoryname='Regular', isproductive=1, ispayable=True)

        def mk(eid, lvl, **extra):
            return User.objects.create(employeeid=eid, firstname=eid, lastname='T', phonenumber='0',
                                       roleid=roles[lvl], isactive=True, hasaccess=True, is_temporary=False, **extra)
        cls.shifter = mk('SH', 5, crewid=cls.crew)
        cls.captain = mk('CP', 4)
        cls.m1 = mk('M1', 8, employmenttype='Contract', minerlevel=level, contractid=cls.contract)
        cls.m2 = mk('M2', 8, employmenttype='Contract', minerlevel=level, contractid=cls.contract)

    def setUp(self):
        self.client.force_login(self.shifter)

    def sheet(self, days_ago=1, hours_old=80, shifttype='Day'):
        header = OperationsHeader.objects.create(
            shifterid=self.shifter, shiftdate=timezone.localdate() - datetime.timedelta(days=days_ago),
            shifttype=shifttype, crewid=self.crew)
        OperationsHeader.objects.filter(pk=header.pk).update(startedat=timezone.now() - datetime.timedelta(hours=hours_old))
        header.refresh_from_db()
        return header

    def line(self, header, who, hours, remark=None):
        return OperationsEntry.objects.create(opsheaderid=header, employeeid=who, contractid=self.contract,
                                              opscategoryid=self.cat, hoursworked=hours, remarks=remark)

    def logged(self, action):
        return Auditlog.objects.filter(action=action)


class TimeoutTests(_CrewSheetCase):
    def test_sheet_with_hours_is_auto_submitted_without_zero_rows(self):
        header = self.sheet()
        self.line(header, self.m1, 12)          # no remark
        zero = self.line(header, self.m2, 0, 'x')
        self.client.get(reverse('ops_sheet', args=[header.pk]))
        header.refresh_from_db()
        self.assertEqual(header.overallstatus, 'Submitted')
        self.assertIsNotNone(header.autosubmittedat)
        self.assertEqual(header.autosubmit_missing_remarks, 1)
        self.assertFalse(OperationsEntry.objects.filter(pk=zero.pk).exists())
        self.assertTrue(self.logged('Auto-submitted (timed out)').filter(recordid=header.pk).exists())
        self.assertTrue(self.logged('Removed 0-hour row (timed out)').filter(recordid=zero.pk).exists())

    def test_captain_sees_the_auto_submitted_label(self):
        header = self.sheet()
        self.line(header, self.m1, 12)
        self.client.get(reverse('ops_sheet', args=[header.pk]))
        self.client.force_login(self.captain)
        html = self.client.get(reverse('review_ops_sheet', args=[header.pk])).content.decode()
        self.assertIn('Auto-submitted, 1 line missing remarks', html)

    def test_empty_sheet_is_removed_and_prompts_a_redo(self):
        header = self.sheet(shifttype='Night')
        self.line(header, self.m1, 0)
        resp = self.client.get(reverse('ops_sheet', args=[header.pk]))
        self.assertRedirects(resp, reverse('my_ops_sheets'), fetch_redirect_response=False)
        self.assertFalse(OperationsHeader.objects.filter(pk=header.pk).exists())
        prompt = TimedOutSheet.objects.get(removed_header_id=header.pk)
        self.assertTrue(self.logged('Removed (timed out, no hours)').filter(recordid=header.pk).exists())
        html = self.client.get(reverse('my_ops_sheets')).content.decode()
        self.assertIn('Redo this sheet', html)
        self.assertIn(f'?date={prompt.shiftdate:%Y-%m-%d}&shift=Night', html)
        form = self.client.get(reverse('new_ops_sheet') + f'?date={prompt.shiftdate:%Y-%m-%d}&shift=Night').content.decode()
        self.assertIn(f'value="{prompt.shiftdate:%Y-%m-%d}"', form)
        self.assertIn('<option value="Night" selected>', form)

    def test_redoing_links_the_new_sheet(self):
        header = self.sheet()
        TimedOutSheet.objects.create(shifterid=self.shifter, shiftdate=header.shiftdate, shifttype='Day',
                                     crewid=self.crew, removed_header_id=999, removedat=timezone.now())
        header.delete()
        self.client.post(reverse('new_ops_sheet'), {'shiftdate': f'{timezone.localdate() - datetime.timedelta(days=1):%Y-%m-%d}',
                                                    'shifttype': 'Day'})
        prompt = TimedOutSheet.objects.get(removed_header_id=999)
        self.assertIsNotNone(prompt.redoneheader)
        self.assertTrue(self.logged('Redone timed-out sheet').exists())
        self.assertNotIn('Redo this sheet', self.client.get(reverse('my_ops_sheets')).content.decode())

    def test_too_late_prompt_can_only_be_dismissed_after_the_window(self):
        recent = TimedOutSheet.objects.create(shifterid=self.shifter, shiftdate=timezone.localdate() - datetime.timedelta(days=3),
                                              shifttype='Day', removed_header_id=1, removedat=timezone.now())
        old = TimedOutSheet.objects.create(shifterid=self.shifter, shiftdate=timezone.localdate() - datetime.timedelta(days=9),
                                           shifttype='Day', removed_header_id=2, removedat=timezone.now())
        html = self.client.get(reverse('my_ops_sheets')).content.decode()
        self.assertIn('too late', html)
        self.assertEqual(self.client.post(reverse('my_ops_sheets'), {'action': 'dismiss_timeout',
                                                                     'timedoutsheetid': recent.pk}).status_code, 404)
        self.client.post(reverse('my_ops_sheets'), {'action': 'dismiss_timeout', 'timedoutsheetid': old.pk})
        old.refresh_from_db()
        self.assertIsNotNone(old.dismissedat)
        self.assertTrue(self.logged('Dismissed timed-out sheet prompt').exists())

    def test_starting_a_new_sheet_times_out_old_ones(self):
        with_hours, empty = self.sheet(days_ago=4), self.sheet(days_ago=5)
        self.line(with_hours, self.m1, 10, 'ok')
        self.client.get(reverse('new_ops_sheet'))
        with_hours.refresh_from_db()
        self.assertEqual(with_hours.overallstatus, 'Submitted')
        self.assertFalse(OperationsHeader.objects.filter(pk=empty.pk).exists())
        self.assertTrue(TimedOutSheet.objects.filter(removed_header_id=empty.pk).exists())

    def test_fresh_sheet_is_left_alone(self):
        header = self.sheet(hours_old=10)
        self.line(header, self.m1, 0)
        self.client.get(reverse('ops_sheet', args=[header.pk]))
        header.refresh_from_db()
        self.assertEqual(header.overallstatus, 'Draft')


class SendBackTests(_CrewSheetCase):
    """The Captain sends the whole sheet back with a note; the Shifter can add
    the missing person and resubmit."""

    def test_dropped_people_are_named_on_the_captains_label(self):
        header = self.sheet()
        self.line(header, self.m1, 12, 'ok')
        self.line(header, self.m2, 0)
        self.client.get(reverse('ops_sheet', args=[header.pk]))
        header.refresh_from_db()
        self.assertEqual(header.autosubmit_dropped, ['M2 T'])
        self.client.force_login(self.captain)
        html = self.client.get(reverse('review_ops_sheet', args=[header.pk])).content.decode()
        self.assertIn('1 person dropped with 0 hours: M2 T', html)
        self.assertIn('Send Whole Sheet Back', html)

    def test_whole_sheet_send_back_and_resubmit(self):
        header = self.sheet(hours_old=5)
        kept = self.line(header, self.m1, 12, 'approved one')
        returned = self.line(header, self.m1, 0.5, 'needs fixing')
        OperationsHeader.objects.filter(pk=header.pk).update(overallstatus='Submitted')
        OperationsEntry.objects.filter(pk=kept.pk).update(linestatus='Approved')
        OperationsEntry.objects.filter(pk=returned.pk).update(linestatus='New')
        url = reverse('review_ops_sheet', args=[header.pk])

        self.client.force_login(self.captain)
        self.client.post(url, {'action': 'send_back', 'sentbacknote': ''})
        header.refresh_from_db()
        self.assertEqual(header.overallstatus, 'Submitted')  # a note is required
        self.client.post(url, {'action': 'send_back', 'sentbacknote': 'Add M2 back, 12 hrs'})
        header.refresh_from_db()
        kept.refresh_from_db()
        returned.refresh_from_db()
        self.assertEqual(header.overallstatus, 'Revision Required')
        self.assertEqual(kept.linestatus, 'Approved')
        self.assertEqual((returned.linestatus, returned.captainnote), ('Rejected', 'Add M2 back, 12 hrs'))
        self.assertTrue(Auditlog.objects.filter(action='Sent whole sheet back', recordid=header.pk).exists())

        self.client.force_login(self.shifter)
        sheet_url = reverse('ops_sheet', args=[header.pk])
        self.assertIn('Add M2 back, 12 hrs', self.client.get(sheet_url).content.decode())
        self.client.post(sheet_url, {'action': 'add_row', 'employeeid': self.m2.pk, 'contractid': self.contract.pk,
                                     'category_selection': f'oc_{self.cat.pk}', 'hoursworked': '11',
                                     'remarks': 'Missed on timeout'})
        self.client.post(sheet_url, {'action': 'edit_row', 'entryid': returned.pk, 'contractid': self.contract.pk,
                                     'category_selection': f'oc_{self.cat.pk}', 'hoursworked': '0.5',
                                     'remarks': 'needs fixing'}, HTTP_X_REQUESTED_WITH='fetch')
        self.client.post(sheet_url, {'action': 'resubmit'})
        header.refresh_from_db()
        self.assertEqual(header.overallstatus, 'Submitted')
        self.assertIsNone(header.sentbacknote)
        self.assertTrue(OperationsEntry.objects.filter(opsheaderid=header, employeeid=self.m2, linestatus='New').exists())
