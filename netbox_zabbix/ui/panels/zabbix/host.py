# from django.contrib.contenttypes.models import ContentType
# from django.template.loader import render_to_string
import logging

from django.utils.translation import gettext_lazy as _

from netbox.ui import actions, attrs, panels
from netbox_zabbix.ui.attrs.hyperlink import HyperLinkAttr
from netbox_zabbix.ui.panels.zabbix._base import ZabbixIDPanel

__all__ = (
    'ZabbixHostGroupPanel',
    'ZabbixHostPanel',
    'ZabbixHostInterfacePanel',
    'ZabbixHostSNMPInterfacePanel',
    'ZabbixHostRulePanel',
    'ZabbixInterfaceRulePanel',
    'ZabbixInterfaceRuleSNMPPanel',
)
logger = logging.getLogger('netbox.plugins.netbox_zabbix.ui.panels.hosts')


class ZabbixHostGroupPanel(ZabbixIDPanel, panels.ObjectAttributesPanel):
    server = attrs.RelatedObjectAttr('server', linkify=True)
    name = attrs.TextAttr('name')
    description = attrs.TextAttr('description')


class ZabbixHostPanel(ZabbixIDPanel, panels.ObjectAttributesPanel):
    server = attrs.RelatedObjectAttr('server', linkify=True)
    assigned_object = attrs.GenericForeignKeyAttr('assigned_object', linkify=True)
    status = attrs.ChoiceAttr('status')
    proxy_group = attrs.RelatedObjectAttr('proxy_group', linkify=True)
    proxy = attrs.RelatedObjectAttr('proxy', linkify=True)
    groups = attrs.RelatedObjectListAttr('groups', linkify=True)
    templates = attrs.RelatedObjectListAttr('templates', linkify=True)
    host_rule = attrs.RelatedObjectAttr('host_rule', linkify=True)
    last_synced = attrs.DateTimeAttr('last_synced')
    discovered = attrs.BooleanAttr('discovered')
    has_pending_changes = attrs.BooleanAttr('has_pending_changes', label=_('Pending changes'))
    description = attrs.TextAttr('description')


class ZabbixHostInterfacePanel(ZabbixIDPanel, panels.ObjectAttributesPanel):
    host = attrs.RelatedObjectAttr('host', linkify=True)
    type = attrs.ChoiceAttr('type')
    main = attrs.BooleanAttr('main', label=_('Default'))
    connection = attrs.ChoiceAttr('connection')
    ip = attrs.RelatedObjectAttr('ip', linkify=True, label=_('IP Address'))
    dns = attrs.TextAttr('dns', label=_('DNS'))
    port = attrs.TextAttr('port')
    interface_rule = attrs.RelatedObjectAttr('interface_rule', linkify=True)
    description = attrs.TextAttr('description')


class ZabbixHostSNMPInterfacePanel(panels.ObjectAttributesPanel):
    version = attrs.ChoiceAttr('version')
    bulk = attrs.BooleanAttr('bulk')
    max_repetitions = attrs.NumericAttr('max_repetitions')
    community = attrs.TextAttr('community')
    context_name = attrs.TextAttr('context_name')
    security_name = attrs.TextAttr('security_name')
    security_level = attrs.ChoiceAttr('security_level')
    auth_protocol = attrs.ChoiceAttr('auth_protocol')
    priv_protocol = attrs.ChoiceAttr('priv_protocol', label=_('Privacy protocol'))

    def get_context(self, context):
        return {
            **super().get_context(context),
            'parent_interface': context['object'],
        }


class ZabbixHostRulePanel(panels.ObjectAttributesPanel):
    name = attrs.TextAttr('name')
    enabled = attrs.BooleanAttr('enabled')
    weight = attrs.NumericAttr('weight')
    object_type = attrs.TextAttr('object_type', label=_('Object type'))
    server = attrs.RelatedObjectAttr('server', linkify=True)
    proxy_group = attrs.RelatedObjectAttr('proxy_group', linkify=True)
    proxy = attrs.RelatedObjectAttr('proxy', linkify=True)
    description = attrs.TextAttr('description')


class ZabbixInterfaceRulePanel(panels.ObjectAttributesPanel):
    name = attrs.TextAttr('name')
    enabled = attrs.BooleanAttr('enabled')
    object_type = attrs.TextAttr('object_type', label=_('Object type'))
    server = attrs.RelatedObjectAttr('server', linkify=True)
    type = attrs.ChoiceAttr('type')
    connection = attrs.ChoiceAttr('connection')
    port = attrs.TextAttr('port')
    description = attrs.TextAttr('description')


class ZabbixInterfaceRuleSNMPPanel(panels.ObjectAttributesPanel):
    version = attrs.ChoiceAttr('snmp_version', label=_('Version'))
    bulk = attrs.BooleanAttr('snmp_bulk', label=_('Bulk'))
    max_repetitions = attrs.NumericAttr('snmp_max_repetitions', label=_('Max repetitions'))
    community = attrs.TextAttr('snmp_community', label=_('Community'))
    context_name = attrs.TextAttr('snmp_context_name', label=_('Context name'))
    security_name = attrs.TextAttr('snmp_security_name', label=_('Security name'))
    security_level = attrs.ChoiceAttr('snmp_security_level', label=_('Security level'))
    auth_protocol = attrs.ChoiceAttr('snmp_auth_protocol', label=_('Authentication protocol'))
    priv_protocol = attrs.ChoiceAttr('snmp_priv_protocol', label=_('Privacy protocol'))

