from .host import *
from .server import *
from .template import *
from .rules import *

__all__ = (
    'ZabbixHostGroupViewSet',
    'ZabbixHostInterfaceViewSet',
    'ZabbixHostInterfaceSNMPViewSet',
    'ZabbixHostMacroViewSet',
    'ZabbixHostRuleViewSet',
    'ZabbixInterfaceRuleViewSet',
    'ZabbixHostViewSet',
    'ZabbixProxyGroupViewSet',
    'ZabbixProxyViewSet',
    'ZabbixRuleViewSet',
    'ZabbixServerViewSet',
    'ZabbixTemplateViewSet',
)
