import getpass
import logging
import sys
import uuid
from datetime import timedelta

from core.choices import JobStatusChoices
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from netbox.context_managers import event_tracking
from users.models import User
from utilities.request import NetBoxFakeRequest

from netbox_zabbix.jobs import (
    ManualSyncZabbixHost,
    ManualSyncZabbixHostGroups,
    ManualSyncZabbixHostInterfaces,
    ManualSyncZabbixProxies,
    ManualSyncZabbixProxyGroups,
    ManualSyncZabbixTemplates,
)

# Ordered by dependency; this order is used regardless of the order given on the command line
SYNC_JOBS = {
    'proxy-groups': ManualSyncZabbixProxyGroups,
    'proxies': ManualSyncZabbixProxies,
    'templates': ManualSyncZabbixTemplates,
    'host-groups': ManualSyncZabbixHostGroups,
    'hosts': ManualSyncZabbixHost,
    'interfaces': ManualSyncZabbixHostInterfaces,
}

BACKGROUND_DELAY = timedelta(minutes=1)


class Command(BaseCommand):
    help = (
        "Enqueue Zabbix sync jobs and wait for them to complete. With no sync types, all are run in order: "
        f"{', '.join(SYNC_JOBS)}."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            'types',
            nargs='*',
            metavar='type',
            help=f"Sync type(s) to run: {', '.join(SYNC_JOBS)} (default: all)",
        )
        parser.add_argument(
            '--background',
            action='store_true',
            help="Enqueue the jobs for the background worker and exit without waiting. When more than one sync is "
                 "selected, each is scheduled one minute after the previous.",
        )
        parser.add_argument(
            '--user',
            help="Username to run the sync as (default: the current OS user, falling back to the first superuser)",
        )

    def handle(self, *args, **options):
        selected = self.get_selected(options['types'])
        user = self.get_user(options['user'])
        request = NetBoxFakeRequest({
            'META': {},
            'COOKIES': {},
            'POST': {},
            'GET': {},
            'FILES': {},
            'user': user,
            'method': 'POST',
            'path': '',
            'id': uuid.uuid4(),
        })
        self.stdout.write(f"Running as user {user}")

        if options['background']:
            self.enqueue_background(selected, user, request)
        else:
            self.run_foreground(selected, user, request, options['verbosity'])

    @staticmethod
    def get_selected(types):
        invalid = [t for t in types if t not in SYNC_JOBS]
        if invalid:
            raise CommandError(
                f"Invalid sync type(s): {', '.join(invalid)}. Choose from: {', '.join(SYNC_JOBS)}"
            )
        return [key for key in SYNC_JOBS if not types or key in types]

    @staticmethod
    def get_user(username=None):
        if not username:
            try:
                username = getpass.getuser()
            except (KeyError, OSError):
                username = None
        user = User.objects.filter(username=username).first() if username else None
        if user is None:
            user = User.objects.filter(is_superuser=True).order_by('pk').first()
        if user is None:
            raise CommandError("No matching user or superuser found to run the sync as")
        return user

    def enqueue_background(self, selected, user, request):
        now = timezone.now()
        with event_tracking(request), transaction.atomic():
            for i, key in enumerate(selected):
                job_class = SYNC_JOBS[key]
                schedule_at = now + BACKGROUND_DELAY * i if i else None
                job = job_class.enqueue(user=user, schedule_at=schedule_at)
                when = f"scheduled for {schedule_at:%Y-%m-%d %H:%M:%S %Z}" if schedule_at else "queued"
                self.stdout.write(f"{job_class.name} {when} (job {job.pk})")
        self.stdout.write(self.style.SUCCESS(f"Enqueued {len(selected)} sync job(s)"))

    def run_foreground(self, selected, user, request, verbosity):
        handler = self.get_log_handler(verbosity)
        loggers = [logging.getLogger('netbox.jobs'), logging.getLogger('netbox.plugins.netbox_zabbix')]
        if handler:
            for logger in loggers:
                logger.addHandler(handler)

        try:
            with event_tracking(request):
                for key in selected:
                    job_class = SYNC_JOBS[key]
                    self.stdout.write(f"Running {job_class.name}...")
                    with transaction.atomic():
                        job = job_class.enqueue(user=user, immediate=True)
                    job.refresh_from_db()
                    if job.status != JobStatusChoices.STATUS_COMPLETED:
                        raise CommandError(
                            f"{job_class.name} finished with status {job.status} (job {job.pk})"
                            + (f": {job.error}" if job.error else "")
                        )
                    self.stdout.write(self.style.SUCCESS(f"{job_class.name} completed in {job.duration}"))
        finally:
            if handler:
                for logger in loggers:
                    logger.removeHandler(handler)

    @staticmethod
    def get_log_handler(verbosity):
        if verbosity < 1:
            return None
        handler = logging.StreamHandler(sys.stdout)
        handler.setLevel(logging.DEBUG if verbosity > 1 else logging.INFO)
        handler.setFormatter(logging.Formatter('[%(asctime)s][%(levelname)s] - %(message)s'))
        return handler
