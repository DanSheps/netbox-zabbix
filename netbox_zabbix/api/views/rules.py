from netbox.api.viewsets import NetBoxModelViewSet

from netbox_zabbix.api.serializers import ZabbixHostMacroSerializer, ZabbixRuleSerializer
from netbox_zabbix.api.views.mixins import ZabbixHostSyncMixin
from netbox_zabbix.filtersets import ZabbixHostMacroFilterSet, ZabbixRuleFilterSet
from netbox_zabbix.models import ZabbixHostMacro, ZabbixRule

__all__ = (
    'ZabbixHostMacroViewSet',
    'ZabbixRuleViewSet',
)


class ZabbixHostMacroViewSet(ZabbixHostSyncMixin, NetBoxModelViewSet):
    filterset_class = ZabbixHostMacroFilterSet
    queryset = ZabbixHostMacro.objects.all()
    serializer_class = ZabbixHostMacroSerializer

    def get_zabbix_host(self, obj):
        return obj.host


class ZabbixRuleViewSet(NetBoxModelViewSet):
    filterset_class = ZabbixRuleFilterSet
    queryset = ZabbixRule.objects.all()
    serializer_class = ZabbixRuleSerializer
