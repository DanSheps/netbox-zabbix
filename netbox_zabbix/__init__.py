from django.utils.translation import gettext as _

from netbox.plugins import PluginConfig
from importlib.metadata import metadata

metadata = metadata('netbox_zabbix')


class ZabbixPlugin(PluginConfig):
    name = metadata.get('Name').replace('-', '_')
    verbose_name = metadata.get('Summary')
    description = metadata.get('Description')
    version = metadata.get('Version')
    author = metadata.get('Author')
    author_email = metadata.get('Author-email')
    base_url = 'zabbix'
    min_version = '4.5.0'
    required_settings = []
    default_settings = {
        'sync_interval': 1440,  # Minutes between scheduled two-way synchronizations
    }
    queues = []
    validated_config = None
    django_apps = []

    def ready(self):
        super().ready()
        # Register background jobs (including the scheduled sync), the deletion signal handlers and the rule triggers
        from netbox_zabbix import jobs  # noqa: F401
        from netbox_zabbix.signals import rules, sync  # noqa: F401

        try:
            from netbox_zabbix.signals.change_logging import (
                handle_changed_object_special,
            )
        except ImportError:
            print("No extended change logging")

        try:
            from django.contrib.contenttypes.fields import GenericRelation
            from netbox_zabbix.models.zabbix.host import ZabbixHost
            from dcim.models import Device, VirtualDeviceContext, VirtualChassis
            from virtualization.models import VirtualMachine

            GenericRelation(
                verbose_name=_('Zabbix Host Assignment'),
                to=ZabbixHost,
                related_name='devices',
                related_query_name='devices',
                content_type_field='assigned_object_type',
                object_id_field='assigned_object_id',
            ).contribute_to_class(Device, 'zabbix_hosts')

            GenericRelation(
                verbose_name=_('Zabbix Host Assignment'),
                to=ZabbixHost,
                related_name='vdcs',
                related_query_name='vdcs',
                content_type_field='assigned_object_type',
                object_id_field='assigned_object_id',
            ).contribute_to_class(VirtualDeviceContext, 'zabbix_hosts')

            GenericRelation(
                verbose_name=_('Zabbix Host Assignment'),
                to=ZabbixHost,
                related_name='virtual_chassis',
                related_query_name='virtual_chassis',
                content_type_field='assigned_object_type',
                object_id_field='assigned_object_id',
            ).contribute_to_class(VirtualChassis, 'zabbix_hosts')

            GenericRelation(
                verbose_name=_('Zabbix Host Assignment'),
                to=ZabbixHost,
                related_name='virtual_machines',
                related_query_name='virtual_machines',
                content_type_field='assigned_object_type',
                object_id_field='assigned_object_id',
            ).contribute_to_class(VirtualMachine, 'zabbix_hosts')
        except ImportError:
            pass


config = ZabbixPlugin
