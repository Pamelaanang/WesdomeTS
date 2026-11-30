from django.core.management.base import BaseCommand, CommandError

from users.models import User


class Command(BaseCommand):
    help = (
        'Rename an employee\'s EmployeeID. Now that every table references the '
        'stable EID surrogate key rather than EmployeeID directly, this is a '
        'single-row update — no cascading through other tables is needed.'
    )

    def add_arguments(self, parser): 
        parser.add_argument('old_id', help='Current EmployeeID')
        parser.add_argument('new_id', help='New EmployeeID')
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Print what would be changed without touching the database',
        )

    def handle(self, *args, **options):
        old_id = options['old_id']
        new_id = options['new_id']
        dry_run = options['dry_run']

        # Plain ORM (no hand-written SQL), so this works on MySQL and SQL Server.
        if not User.objects.filter(employeeid=old_id).exists():
            raise CommandError(f"No employee found with EmployeeID '{old_id}'.")
        if User.objects.filter(employeeid=new_id).exists():
            raise CommandError(f"EmployeeID '{new_id}' is already in use.")

        if dry_run:
            self.stdout.write(self.style.WARNING(f'DRY RUN — would rename {old_id} -> {new_id}. No changes made.'))
            return

        # .update() writes the single column directly, like the old SQL did
        # (no save() side effects).
        User.objects.filter(employeeid=old_id).update(employeeid=new_id)

        self.stdout.write(self.style.SUCCESS(f'Done. {old_id} renamed to {new_id}.'))
