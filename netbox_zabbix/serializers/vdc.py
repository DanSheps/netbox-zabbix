from dcim.api.serializers_.devices import VirtualDeviceContextSerializer

from netbox_zabbix.api._serializers import ZabbixHostSerializer

__all__ = ('ZabbixVirtualDeviceContextSerializer',)


class ZabbixVirtualDeviceContextSerializer(VirtualDeviceContextSerializer):
    zabbix_host = ZabbixHostSerializer(source='zabbix_hosts.first', required=False, allow_null=True, default=None)

    class Meta(VirtualDeviceContextSerializer.Meta):
        fields = VirtualDeviceContextSerializer.Meta.fields + [
            'zabbix_host',
        ]
