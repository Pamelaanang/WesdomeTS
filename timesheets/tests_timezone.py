"""The app runs on Ontario time: "today" and month groupings follow Toronto,
not UTC, including in the evening when UTC has already moved to tomorrow."""
import datetime
from decimal import Decimal
from unittest import mock
from zoneinfo import ZoneInfo

from django.conf import settings
from django.test import TestCase
from django.utils import timezone

from timesheets.models import Contract, Crews, OperationsEntry, OperationsHeader
from users.models import Accesslevel, Department, Roles, User

TORONTO = ZoneInfo('America/Toronto')


class OntarioTimeTests(TestCase):
    def test_setting(self):
        self.assertEqual(settings.TIME_ZONE, 'America/Toronto')

    def test_evening_is_still_today(self):
        # 23:30 in Toronto on Oct 31 is already Nov 1 in UTC.
        evening = datetime.datetime(2026, 10, 31, 23, 30, tzinfo=TORONTO)
        with mock.patch('django.utils.timezone.now', return_value=evening.astimezone(datetime.timezone.utc)):
            self.assertEqual(timezone.localdate(), datetime.date(2026, 10, 31))

    def test_paid_month_follows_toronto(self):
        dept = Department.objects.create(departmentname='Ops')
        al = Accesslevel.objects.get_or_create(accessid=8, defaults={'accessrole': 'Miner'})[0]
        role = Roles.objects.create(rolename='Miner', departmentid=dept, accessid=al)
        miner = User.objects.create(employeeid='M1', firstname='M', lastname='One', phonenumber='0', roleid=role,
                                    isactive=True, hasaccess=False, is_temporary=False)
        crew = Crews.objects.create(crewname='A')
        header = OperationsHeader.objects.create(shifterid=miner, shiftdate=datetime.date(2026, 10, 31),
                                                 shifttype='Night', crewid=crew)
        paid = datetime.datetime(2026, 10, 31, 23, 30, tzinfo=TORONTO)  # Nov 1 in UTC
        OperationsEntry.objects.create(opsheaderid=header, employeeid=miner,
                                       contractid=Contract.objects.create(contractcode='C1', contracttitle='C1'),
                                       hoursworked=Decimal('8'), paidat=paid)
        # Needs MySQL's time zone tables; without them this comes back empty.
        self.assertEqual(OperationsEntry.objects.filter(paidat__year=2026, paidat__month=10).count(), 1)
        self.assertEqual(OperationsEntry.objects.filter(paidat__month=11).count(), 0)
