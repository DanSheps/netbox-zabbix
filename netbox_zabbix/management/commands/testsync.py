from django.core.management.base import BaseCommand

from netbox_zabbix.jobs import SystemSyncZabbix


class Command(BaseCommand):
    help = "Run the NetBox <-> Zabbix synchronization immediately (pull references, apply templates, push, pull hosts)"

    def handle(self, *args, **kwargs):
        job = SystemSyncZabbix.enqueue(immediate=True, force=True)
        self.stdout.write(f"Sync job finished with status: {job.status}")
