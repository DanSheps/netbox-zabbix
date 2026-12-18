from dcim.api.serializers_.devices import DeviceSerializer
from dcim.api.serializers_.virtualchassis import VirtualChassisSerializer

from netbox_zabbix.api._serializers import ZabbixHostSerializer

__all__ = ('ZabbixVirtualChassisSerializer',)


class ZabbixVirtualChassisSerializer(VirtualChassisSerializer):
    master = DeviceSerializer(required=False, allow_null=True, default=None)
    zabbix_host = ZabbixHostSerializer(source='zabbix_hosts.first', required=False, allow_null=True, default=None)

    class Meta(VirtualChassisSerializer.Meta):
        fields = VirtualChassisSerializer.Meta.fields + [
            'zabbix_host',
        ]
