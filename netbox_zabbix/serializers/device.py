from dcim.api.serializers_.devices import DeviceSerializer

from netbox_zabbix.api._serializers import ZabbixHostSerializer

__all__ = ('ZabbixDeviceSerializer',)


class ZabbixDeviceSerializer(DeviceSerializer):
    zabbix_host = ZabbixHostSerializer(source='zabbix_hosts.first', required=False, allow_null=True, default=None)

    class Meta(DeviceSerializer.Meta):
        fields = DeviceSerializer.Meta.fields + [
            'zabbix_host',
        ]
