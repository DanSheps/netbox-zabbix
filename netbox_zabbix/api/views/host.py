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
    'ZabbixHostTemplateViewSet',
    'ZabbixInterfaceTemplateViewSet',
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

    def get_zabbix_host(self, obj):
        return obj.host


class ZabbixHostInterfaceSNMPViewSet(ZabbixHostSyncMixin, NetBoxModelViewSet):
    filterset_class = ZabbixHostInterfaceSNMPFilterSet
    queryset = ZabbixHostInterfaceSNMP.objects.all()
    serializer_class = ZabbixHostInterfaceSNMPSerializer

    def get_zabbix_host(self, obj):
        return obj.interface.host


class ZabbixHostTemplateViewSet(NetBoxModelViewSet):
    filterset_class = ZabbixHostTemplateFilterSet
    queryset = ZabbixHostTemplate.objects.all()
    serializer_class = ZabbixHostTemplateSerializer


class ZabbixInterfaceTemplateViewSet(NetBoxModelViewSet):
    filterset_class = ZabbixInterfaceTemplateFilterSet
    queryset = ZabbixInterfaceTemplate.objects.all()
    serializer_class = ZabbixInterfaceTemplateSerializer
