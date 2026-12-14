from django.middleware.csrf import get_token
from django.utils.translation import gettext_lazy as _
from netbox.object_actions import ObjectAction


class SyncObject(ObjectAction):
    """
    Sync the object.
    """

    name = 'sync'
    label = _('Sync')
    permissions_required = {'add', 'change', 'delete'}
    template_name = 'netbox_zabbix/ui/buttons/sync.html'


class SyncHost(ObjectAction):
    """
    Sync the single Zabbix host related to the object (see the models' zabbix_host property).
    """

    name = 'host_sync'
    label = _('Sync Host')
    permissions_required = {'view', 'add', 'change', 'delete'}
    url_kwargs = ('pk',)
    template_name = 'netbox_zabbix/ui/buttons/host_sync.html'

    @classmethod
    def get_context(cls, context, obj):
        return {
            'csrf_token': get_token(context['request']),
            'sync_error': obj.zabbix_host.get_sync_error(),
        }
