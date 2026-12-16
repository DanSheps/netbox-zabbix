from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from netbox_zabbix.models import ZabbixHost, ZabbixServer


class Command(BaseCommand):
    help = (
        'Mark hosts with pending changes as synchronized without pushing them to Zabbix. The changes are not applied '
        'to Zabbix, so NetBox and Zabbix will differ for these hosts. A later pull from Zabbix will overwrite the '
        'unapplied changes.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--server',
            action='append',
            dest='servers',
            metavar='NAME',
            help='Limit to hosts of this Zabbix server (may be given more than once; default: all servers)',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='List the hosts which would be marked without changing anything',
        )

    def handle(self, *args, **options):
        hosts = ZabbixHost.objects.filter(ZabbixHost.pending_changes_q())

        if options['servers']:
            servers = ZabbixServer.objects.filter(name__in=options['servers'])
            missing = set(options['servers']) - set(servers.values_list('name', flat=True))
            if missing:
                raise CommandError(f'Unknown Zabbix server(s): {", ".join(sorted(missing))}')
            hosts = hosts.filter(server__in=servers)

        pending = list(hosts.select_related('server').distinct().order_by('server__name', 'pk'))

        for host in pending:
            if options['verbosity'] > 1 or options['dry_run']:
                self.stdout.write(f'{host.server}: {host}')

        if options['dry_run']:
            self.stdout.write(self.style.SUCCESS(f'Would mark {len(pending)} host(s) as synchronized'))
            return

        if pending:
            ZabbixHost.objects.filter(pk__in=[host.pk for host in pending]).update(last_synced=timezone.now())
        self.stdout.write(
            self.style.SUCCESS(f'Marked {len(pending)} host(s) as synchronized without pushing to Zabbix')
        )
