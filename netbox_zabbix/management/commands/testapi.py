from django.core.management.base import BaseCommand

from netbox_zabbix.jobs.common import get_zabbix_api
from netbox_zabbix.models import ZabbixServer


class Command(BaseCommand):
    help = "Test the connection to each configured Zabbix server"

    def handle(self, *args, **kwargs):
        servers = ZabbixServer.objects.all()
        if not servers:
            self.stdout.write('No Zabbix servers are configured')
            return
        for server in servers:
            try:
                api = get_zabbix_api(server)
                self.stdout.write(self.style.SUCCESS(f'{server}: connected (Zabbix {api.api_version()})'))
            except Exception as e:
                self.stdout.write(self.style.ERROR(f'{server}: {e}'))