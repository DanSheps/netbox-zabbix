from netbox.api.serializers import PrimaryModelSerializer

from netbox_zabbix.api._serializers.zabbix.server import ZabbixServerSerializer
from netbox_zabbix.models.zabbix.template import *


__all__ = ('ZabbixTemplateSerializer',)


class ZabbixTemplateSerializer(PrimaryModelSerializer):
    server = ZabbixServerSerializer(nested=True)

    class Meta:
        model = ZabbixTemplate
        fields = (
            'id',
            'url',
            'display',
            'server',
            'zid',
            'name',
            'description',
            'owner',
            'comments',
            'tags',
            'custom_fields',
            'created',
            'last_updated',
        )
        brief_fields = ('id', 'url', 'display', 'name')
