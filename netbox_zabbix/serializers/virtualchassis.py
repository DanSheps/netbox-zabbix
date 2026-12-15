from dcim.api.serializers_.devices import DeviceSerializer
from dcim.api.serializers_.virtualchassis import VirtualChassisSerializer

__all__ = ('ZabbixVirtualChassisSerializer',)


class ZabbixVirtualChassisSerializer(VirtualChassisSerializer):
    master = DeviceSerializer(required=False, allow_null=True, default=None)
