from netbox.api.viewsets import NetBoxModelViewSet

from netbox_zabbix.api.serializers import *
from netbox_zabbix.filtersets import *
from netbox_zabbix.models import *
from netbox_zabbix.api.views.mixins import ZabbixHostSyncMixin


__all__ = (
    'ZabbixHostGroupViewSet',
    'ZabbixHostViewSet',
    'ZabbixHostInterfaceViewSet',
    'ZabbixHostInterfaceSNMPViewSet',
    'ZabbixHostRuleViewSet',
    'ZabbixInterfaceRuleViewSet',
)


class ZabbixHostGroupViewSet(NetBoxModelViewSet):
    filterset_class = ZabbixHostGroupFilterSet
    queryset = ZabbixHostGroup.objects.all()
    serializer_class = ZabbixHostGroupSerializer


class ZabbixHostViewSet(ZabbixHostSyncMixin, NetBoxModelViewSet):
    filterset_class = ZabbixHostFilterSet
    queryset = ZabbixHost.objects.all()
    serializer_class = ZabbixHostSerializer


class ZabbixHostInterfaceViewSet(ZabbixHostSyncMixin, NetBoxModelViewSet):
    filterset_class = ZabbixHostInterfaceFilterSet
    queryset = ZabbixHostInterface.objects.all()
    serializer_class = ZabbixHostInterfaceSerializer


class ZabbixHostInterfaceSNMPViewSet(ZabbixHostSyncMixin, NetBoxModelViewSet):
    filterset_class = ZabbixHostInterfaceSNMPFilterSet
    queryset = ZabbixHostInterfaceSNMP.objects.all()
    serializer_class = ZabbixHostInterfaceSNMPSerializer


class ZabbixHostRuleViewSet(NetBoxModelViewSet):
    filterset_class = ZabbixHostRuleFilterSet
    queryset = ZabbixHostRule.objects.all()
    serializer_class = ZabbixHostRuleSerializer


class ZabbixInterfaceRuleViewSet(NetBoxModelViewSet):
    filterset_class = ZabbixInterfaceRuleFilterSet
    queryset = ZabbixInterfaceRule.objects.all()
    serializer_class = ZabbixInterfaceRuleSerializer
