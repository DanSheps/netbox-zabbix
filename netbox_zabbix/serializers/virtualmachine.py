from virtualization.api.serializers_.virtualmachines import VirtualMachineSerializer

from netbox_zabbix.api._serializers import ZabbixHostSerializer

__all__ = ('ZabbixVirtualMachineSerializer',)


class ZabbixVirtualMachineSerializer(VirtualMachineSerializer):
    zabbix_host = ZabbixHostSerializer(source='zabbix_hosts.first', required=False, allow_null=True, default=None)

    class Meta(VirtualMachineSerializer.Meta):
        fields = VirtualMachineSerializer.Meta.fields + [
            'zabbix_host',
        ]
