import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Create a timestamped PostgreSQL database backup.'

    def add_arguments(self, parser):
        parser.add_argument('--output', type=str, help='Backup directory. Defaults to BASE_DIR/backups.')

    def handle(self, *args, **options):
        pg_dump = shutil.which('pg_dump')
        if not pg_dump:
            from django.conf import settings

            program_files = __import__('os').environ.get('ProgramFiles', r'C:\Program Files')
            candidates = sorted(Path(program_files).glob('PostgreSQL/*/bin/pg_dump.exe'), reverse=True)
            pg_dump = str(candidates[0]) if candidates else None
        if not pg_dump:
            raise CommandError('pg_dump is not installed or not available in PATH.')

        from django.conf import settings

        database = settings.DATABASES['default']
        output_dir = Path(options['output'] or settings.BASE_DIR / 'backups')
        output_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime('%Y%m%d-%H%M%S')
        destination = output_dir / f'{database["NAME"]}-{timestamp}.dump'

        command = [
            pg_dump,
            '--format=custom',
            '--file',
            str(destination),
            '--host',
            database.get('HOST') or 'localhost',
            '--port',
            database.get('PORT') or '5432',
            '--username',
            database['USER'],
            database['NAME'],
        ]

        environment = dict(__import__('os').environ)
        if database.get('PASSWORD'):
            environment['PGPASSWORD'] = database['PASSWORD']

        try:
            subprocess.run(command, env=environment, check=True)
        except subprocess.CalledProcessError as exc:
            raise CommandError(f'PostgreSQL backup failed with exit code {exc.returncode}.')

        self.stdout.write(self.style.SUCCESS(f'Database backup created: {destination}'))
