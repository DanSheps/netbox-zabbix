from django.db.models import Q

__all__ = (
    'ZABBIX_ASSIGNMENT_MODELS',
    'ZABBIX_HOST_FLAG_DISCOVERED',
)


ZABBIX_ASSIGNMENT_MODELS = Q(
    Q(app_label='dcim', model='device')
    | Q(app_label='dcim', model='virtualdevicecontext')
    | Q(app_label='dcim', model='virtualchassis')
    | Q(app_label='virtualization', model='clustergroup')
    | Q(app_label='virtualization', model='cluster')
    | Q(app_label='virtualization', model='virtualmachine')
)

# Value of the `flags` property of hosts created by low-level discovery from a host prototype
ZABBIX_HOST_FLAG_DISCOVERED = '4'
