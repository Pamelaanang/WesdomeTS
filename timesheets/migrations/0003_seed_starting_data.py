"""Starting rows a brand-new WesdomeTS database is created with.

All from _seed_reference_2026_11.py, with the dev database's row IDs kept:
- crew structure: disciplines, crews A-D / AB / CD, the AB and CD groups and
  their members, and all 12 baskets (crew or group x discipline)
- positions and vacation rates
- access levels, miner levels, cost centers/accounts, contract series,
  contracts and their series / level / cost center links
- business, operations and maintenance work categories, and leave types

People, departments, roles and stat holidays are NOT seeded; they're loaded
as data. ORM only, so it runs on MySQL and SQL Server alike.
Safe to re-run: rows are matched by ID (or name) and updated, never duplicated.
"""
from django.db import migrations

from . import _seed_reference_2026_11 as ref


def seed(apps, schema_editor):
    get = lambda name: apps.get_model(*name.split('.'))  # noqa: E731
    Accesslevel, Position = get('users.Accesslevel'), get('users.Position')
    Crews, CrewGroupMember = get('timesheets.Crews'), get('timesheets.CrewGroupMember')
    VacationRatePolicy = get('timesheets.VacationRatePolicy')
    Discipline, CrewGroup, UnitDiscipline = get('timesheets.Discipline'), get('timesheets.CrewGroup'), get('timesheets.UnitDiscipline')
    MinerLevel, Account = get('timesheets.MinerLevel'), get('timesheets.Account')
    ContractSeries, Contract, ContractAccount = get('timesheets.ContractSeries'), get('timesheets.Contract'), get('timesheets.ContractAccount')
    Businesscategory, Opscategory = get('timesheets.Businesscategory'), get('timesheets.Opscategory')
    LeaveType, Workcategory = get('timesheets.LeaveType'), get('timesheets.Workcategory')

    def put(model, row, fields):
        pk, *values = row
        model.objects.update_or_create(pk=pk, defaults=dict(zip(fields, values)))

    # --- crew structure ---
    for row in ref.DISCIPLINES:
        put(Discipline, row, ['name', 'sortorder', 'isactive'])
    for row in ref.CREWS:
        put(Crews, row, ['crewname', 'isactive'])
    for row in ref.CREW_GROUPS:
        put(CrewGroup, row, ['groupname', 'isactive'])
    for row in ref.CREW_GROUP_MEMBERS:
        put(CrewGroupMember, row, ['crew_id', 'group_id'])
    # A basket is one crew OR one group, for one discipline.
    for row in ref.BASKETS:
        put(UnitDiscipline, row, ['crew_id', 'discipline_id', 'group_id'])

    # --- positions and vacation rates ---
    for row in ref.POSITIONS:
        put(Position, row, ['positionname', 'isactive', 'shiftertype', 'discipline_id', 'sortorder'])
    for row in ref.VACATION_RATES:
        put(VacationRatePolicy, row, ['bucket', 'effective_year', 'monthly_rate_hours'])

    # --- reference data ---
    for row in ref.ACCESS_LEVELS:
        put(Accesslevel, row, ['accessrole', 'accessdescription'])
    for row in ref.MINER_LEVELS:
        put(MinerLevel, row, ['levelcode', 'sortorder'])
    for row in ref.ACCOUNTS:
        put(Account, row, ['accountcode', 'accounttitle', 'accountdescription', 'isactive'])
    for row in ref.CONTRACT_SERIES:
        put(ContractSeries, row, ['seriesname', 'sortorder'])
    for row in ref.CONTRACTS:
        put(Contract, row, ['contractcode', 'contracttitle', 'contractdescription', 'isactive'])
    for contract_id, series_id in ref.CONTRACT_SERIES_MAP:
        Contract.objects.get(pk=contract_id).series.add(series_id)
    for contract_id, level_id in ref.CONTRACT_LEVEL_MAP:
        Contract.objects.get(pk=contract_id).levels.add(level_id)
    for pk, contract_id, account_id in ref.CONTRACT_ACCOUNTS:
        ContractAccount.objects.update_or_create(pk=pk, defaults={'contractid_id': contract_id, 'accountid_id': account_id})
    for row in ref.BUSINESS_CATEGORIES:
        put(Businesscategory, row, ['categoryname', 'isproductive', 'isactive', 'ispayable', 'isovertime'])
    for row in ref.OPS_CATEGORIES:
        put(Opscategory, row, ['categoryname', 'isproductive', 'isactive', 'ispayable', 'isovertime', 'isdisciplinary'])
    for row in ref.LEAVE_TYPES:
        put(LeaveType, row, ['leavetypename', 'isactive', 'ispayable', 'isdisciplinary'])
    for row in ref.WORK_CATEGORIES:
        put(Workcategory, row, ['categoryname', 'isproductive', 'isactive', 'ispayable', 'isovertime'])


class Migration(migrations.Migration):

    dependencies = [
        ('timesheets', '0002_initial'),
        ('users', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
