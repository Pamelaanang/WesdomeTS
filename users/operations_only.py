"""Operations-only mode: the switch for the departments that are on hold.

After the November 2026 iteration meeting the app focuses on Operations.
Mine Maintenance and the non-operations departments are ON HOLD, not removed:
with settings.OPERATIONS_ONLY on, their menus are hidden and their pages are
blocked, but no data, tables or code are deleted. Turning the setting off
brings everything back exactly as it was.

What stays: everything for the Superintendent, Mine Captains, Shifters, Miners,
Payroll and the System Admin, including Captains' and staff Shifters' personal
(Business) timesheets, the bonuses their reviewers assign, and Payroll paying them.

What's switched off:
- On-hold roles: Supervisor (3), Business Employee (6) and Maintenance Crew (9)
  can only use their profile.
- Maintenance timesheet pages, for everyone (including Payroll's Maintenance pages).
- Payroll's Business and Employee Bonus pages for departments other than the
  operations ones. An operations department is one with Captain or Shifter
  roles, since theirs are the personal timesheets that stay.
"""
from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect

ON_HOLD_LEVELS = {3, 6, 9}

# What an on-hold role can still use.
ON_HOLD_ALLOWED = {'login', 'logout', 'forgot_password', 'password_reset', 'profile', 'upload_profile_photo', 'home'}

MAINTENANCE_PAGES = {
    # Maintenance Crew's own timesheets
    'new_timesheet', 'add_entry', 'delete_draft', 'my_drafts', 'view_timesheet',
    'my_timesheets_approved', 'my_timesheets_approved_month', 'my_timesheets_paid', 'my_timesheets_paid_month',
    # Supervisor review
    'approval_inbox', 'review_timesheet',
    'supervisor_approved', 'supervisor_approved_employee', 'supervisor_approved_month',
    # Payroll
    'payroll_unprocessed', 'payroll_unprocessed_dept', 'payroll_unprocessed_review',
    'payroll_processed_maintenance', 'payroll_processed_maintenance_employee', 'payroll_processed_maintenance_month',
}

# Payroll pages for one department; only the operations departments stay open.
DEPARTMENT_PAGES = {
    'payroll_business_unprocessed_dept', 'payroll_business_unprocessed_review',
    'payroll_processed_business_dept', 'payroll_processed_business_employee', 'payroll_processed_business_month',
    'payroll_employee_bonuses_dept',
}

HOLD_MESSAGE = 'That part of the app is on hold for now. Only Operations is in use.'


def operations_only():
    return getattr(settings, 'OPERATIONS_ONLY', False)


def is_on_hold(user):
    return operations_only() and user.is_authenticated and user.access_level in ON_HOLD_LEVELS


def operations_department_ids():
    """Departments with Captain or Shifter roles."""
    from users.models import Department
    return set(Department.objects.filter(roles__accessid__accessid__in=(4, 5)).values_list('departmentid', flat=True))


def limit_to_operations(departments):
    """Narrow a Department queryset to the operations ones when the switch is on."""
    if not operations_only():
        return departments
    return departments.filter(departmentid__in=operations_department_ids())


def context(request):
    """Template flags: ops_only (the switch) and on_hold (this user's role is on hold)."""
    user = getattr(request, 'user', None)
    return {
        'ops_only': operations_only(),
        'on_hold': bool(user and is_on_hold(user)),
    }


class OperationsOnlyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if not operations_only():
            return None
        user = getattr(request, 'user', None)
        if not user or not user.is_authenticated:
            return None
        match = getattr(request, 'resolver_match', None)
        name = match.url_name if match else None
        if name is None:
            return None  # static, media, admin
        blocked = (
            (user.access_level in ON_HOLD_LEVELS and name not in ON_HOLD_ALLOWED)
            or name in MAINTENANCE_PAGES
            or (name in DEPARTMENT_PAGES and view_kwargs.get('dept_id') not in operations_department_ids())
        )
        if not blocked:
            return None
        messages.error(request, HOLD_MESSAGE)
        return redirect('profile')
