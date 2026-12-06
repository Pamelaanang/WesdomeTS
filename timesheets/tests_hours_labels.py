"""The totals line on a personal sheet: "Total Hours" until the sheet is approved,
"Total Approved Hours" once it is, and rejected hours once the supervisor has responded."""
import datetime
from decimal import Decimal

from django.test import TestCase, override_settings
from django.urls import reverse

from timesheets.models import MainEntry, MainHeader, Workcategory
from users.models import Accesslevel, Department, Roles, User


@override_settings(OPERATIONS_ONLY=False)  # on-hold workflow; keep it tested
class HoursLabelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        dept = Department.objects.create(departmentname='Mine Maintenance')
        roles = {lvl: Roles.objects.create(rolename=f'R{lvl}', departmentid=dept,
                                           accessid=Accesslevel.objects.get_or_create(
                                               accessid=lvl, defaults={'accessrole': f'L{lvl}'})[0])
                 for lvl in (3, 9)}
        cls.boss = User.objects.create(employeeid='SUP', firstname='S', lastname='Boss', phonenumber='0',
                                       roleid=roles[3], isactive=True, hasaccess=True, is_temporary=False)
        cls.mech = User.objects.create(employeeid='MECH', firstname='M', lastname='Ech', phonenumber='0',
                                       roleid=roles[9], supervisorid=cls.boss, isactive=True, hasaccess=True,
                                       is_temporary=False)
        cls.wc = Workcategory.objects.create(categoryname='Regular', isproductive=1, ispayable=True)

    def sheet(self, status, lines):
        header = MainHeader.objects.create(employeeid=self.mech, overallstatus=status)
        for day, hours, linestatus in lines:
            MainEntry.objects.create(mainheaderid=header, workcategoryid=self.wc, shifttype='Day',
                                     startdate=datetime.date(2026, 11, day), hoursworked=Decimal(hours),
                                     linestatus=linestatus)
        return header

    def page(self, name, header):
        self.client.force_login(self.mech)
        return self.client.get(reverse(name, args=[header.pk])).content.decode()

    def test_draft_says_total_hours_and_no_rejected(self):
        html = self.page('add_entry', self.sheet('Draft', [(2, '8', 'Draft'), (3, '8', 'Draft')]))
        self.assertIn('>Total Hours</span>: <span class="font-bold">16', html)
        self.assertNotIn('Total Approved Hours', html)
        self.assertNotIn('>Rejected</span>', html)
        self.assertNotIn('hours_approved', html)  # template comments never reach the page
        self.assertIn('data-tip="All hours across all entries.', html)

    def test_sent_back_shows_rejected_hours(self):
        html = self.page('add_entry', self.sheet('Revision Required', [(2, '8', 'Approved'), (3, '6', 'Rejected')]))
        self.assertIn('>Total Hours</span>', html)
        self.assertIn('>Rejected</span>: <span class="font-bold text-red-600">6', html)

    def test_approved_says_total_approved_hours(self):
        html = self.page('view_timesheet', self.sheet('Completed', [(2, '8', 'Approved'), (3, '8', 'Approved')]))
        self.assertIn('>Total Approved Hours</span>: <span class="font-bold">16', html)
        self.assertIn('>Rejected</span>: <span class="font-bold ">0', html)

    def test_sent_back_sheet_tallies_overtime(self):
        ot = Workcategory.objects.create(categoryname='Approved Overtime', isproductive=1, ispayable=True,
                                         isovertime=True)
        header = self.sheet('Revision Required', [(2, '8', 'Approved'), (3, '6', 'Rejected')])
        MainEntry.objects.create(mainheaderid=header, workcategoryid=ot, shifttype='Day',
                                 startdate=datetime.date(2026, 11, 4), hoursworked=Decimal('4'), linestatus='New')
        html = self.page('add_entry', header)
        self.assertIn('>Overtime</span>: <span class="font-bold">4', html)
        self.assertIn('>Regular</span>: <span class="font-bold">14', html)

    def test_draft_shows_overtime_until_approved(self):
        html = self.page('add_entry', self.sheet('Draft', [(2, '8', 'Draft')]))
        self.assertIn('>Overtime</span>: <span class="font-bold">0', html)
        self.assertNotIn('>Approved Overtime</span>', html)

    def test_approved_sheet_says_approved_overtime(self):
        html = self.page('view_timesheet', self.sheet('Completed', [(2, '8', 'Approved')]))
        self.assertIn('>Approved Overtime</span>', html)
