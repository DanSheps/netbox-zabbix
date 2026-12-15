from django.utils.translation import gettext_lazy as _

from netbox.ui import attrs, panels
from netbox_zabbix.ui.panels.zabbix._base import ZabbixIDPanel

__all__ = (
    'ZabbixHostMacroPanel',
    'ZabbixRuleMacroPanel',
    'ZabbixRulePanel',
)


class ZabbixHostMacroPanel(ZabbixIDPanel, panels.ObjectAttributesPanel):
    host = attrs.RelatedObjectAttr('host', linkify=True)
    macro = attrs.TextAttr('macro', style='font-monospace')
    value = attrs.TextAttr('display_value', label=_('Value'), style='font-monospace')
    type = attrs.ChoiceAttr('type')
    rule = attrs.RelatedObjectAttr('rule', linkify=True, label=_('Managed by rule'))
    description = attrs.TextAttr('description')


class ZabbixRulePanel(panels.ObjectAttributesPanel):
    name = attrs.TextAttr('name')
    enabled = attrs.BooleanAttr('enabled')
    weight = attrs.NumericAttr('weight')
    object_type = attrs.TextAttr('object_type', label=_('Object type'))
    server = attrs.RelatedObjectAttr('server', linkify=True)
    match_discovered = attrs.BooleanAttr('match_discovered', label=_('Match discovered hosts'))
    description = attrs.TextAttr('description')


class ZabbixRuleMacroPanel(panels.ObjectAttributesPanel):
    macro = attrs.TextAttr('macro', style='font-monospace')
    macro_value = attrs.TextAttr('macro_value', label=_('Value'), style='font-monospace')
    macro_type = attrs.ChoiceAttr('macro_type', label=_('Type'))
