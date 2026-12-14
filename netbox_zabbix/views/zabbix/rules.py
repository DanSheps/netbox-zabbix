from django.db.models import Count
from django.utils.translation import gettext as _

from extras.ui.panels import CustomFieldsPanel, TagsPanel
from netbox.ui import layout
from netbox.ui.panels import CommentsPanel, JSONPanel, ObjectsTablePanel
from netbox.views.generic import (
    BulkDeleteView,
    ObjectChildrenView,
    ObjectDeleteView,
    ObjectEditView,
    ObjectListView,
    ObjectView,
)
from utilities.views import ViewTab, register_model_view

from netbox_zabbix import filtersets, forms, tables
from netbox_zabbix.models import ZabbixHost, ZabbixHostMacro, ZabbixRule
from netbox_zabbix.ui.actions.sync import SyncHost, SyncObject
from netbox_zabbix.ui.panels.zabbix.rules import ZabbixHostMacroPanel, ZabbixRuleMacroPanel, ZabbixRulePanel

__all__ = (
    'ZabbixHostMacroBulkDeleteView',
    'ZabbixHostMacroDeleteView',
    'ZabbixHostMacroEditView',
    'ZabbixHostMacroListView',
    'ZabbixHostMacrosListView',
    'ZabbixHostMacroView',
    'ZabbixRuleBulkDeleteView',
    'ZabbixRuleDeleteView',
    'ZabbixRuleEditView',
    'ZabbixRuleListView',
    'ZabbixRuleView',
)


#
# Host macros
#

@register_model_view(ZabbixHostMacro, name='list', path='', detail=False)
class ZabbixHostMacroListView(ObjectListView):
    queryset = ZabbixHostMacro.objects.select_related('host', 'rule')
    filterset = filtersets.ZabbixHostMacroFilterSet
    filterset_form = forms.ZabbixHostMacroFilterForm
    table = tables.ZabbixHostMacroTable
    action_buttons = ('add',)


@register_model_view(ZabbixHostMacro)
class ZabbixHostMacroView(ObjectView):
    queryset = ZabbixHostMacro.objects.all()
    template_name = 'generic/object.html'
    layout = layout.SimpleLayout(
        left_panels=[
            ZabbixHostMacroPanel(),
            CustomFieldsPanel(),
            TagsPanel(),
            CommentsPanel(),
        ],
        right_panels=[],
    )
    actions = (SyncHost,) + ObjectView.actions


@register_model_view(ZabbixHostMacro, name='add', detail=False)
@register_model_view(ZabbixHostMacro, name='edit')
class ZabbixHostMacroEditView(ObjectEditView):
    queryset = ZabbixHostMacro.objects.all()
    form = forms.ZabbixHostMacroForm


@register_model_view(ZabbixHostMacro, name='delete')
class ZabbixHostMacroDeleteView(ObjectDeleteView):
    queryset = ZabbixHostMacro.objects.all()


@register_model_view(ZabbixHostMacro, 'bulk_delete', path='delete', detail=False)
class ZabbixHostMacroBulkDeleteView(BulkDeleteView):
    queryset = ZabbixHostMacro.objects.all()
    filterset = filtersets.ZabbixHostMacroFilterSet
    table = tables.ZabbixHostMacroTable


@register_model_view(ZabbixHost, name='macros')
class ZabbixHostMacrosListView(ObjectChildrenView):
    queryset = ZabbixHost.objects.all()
    child_model = ZabbixHostMacro
    table = tables.ZabbixHostMacroTable
    filterset = filtersets.ZabbixHostMacroFilterSet
    filterset_form = forms.ZabbixHostMacroFilterForm
    actions = ObjectChildrenView.actions
    tab = ViewTab(
        label=_('Macros'),
        badge=lambda obj: obj.macros.count(),
        weight=600,
    )

    def get_children(self, request, parent):
        return parent.macros.select_related('rule')


#
# Rules
#

@register_model_view(ZabbixRule, name='list', path='', detail=False)
class ZabbixRuleListView(ObjectListView):
    actions = ObjectListView.actions + (SyncObject,)
    queryset = ZabbixRule.objects.select_related('server', 'object_type').annotate(
        host_count=Count('matches__host', distinct=True)
    )
    filterset = filtersets.ZabbixRuleFilterSet
    filterset_form = forms.ZabbixRuleFilterForm
    table = tables.ZabbixRuleTable
    action_buttons = ('add',)


@register_model_view(ZabbixRule)
class ZabbixRuleView(ObjectView):
    queryset = ZabbixRule.objects.all()
    template_name = 'generic/object.html'
    layout = layout.SimpleLayout(
        left_panels=[
            ZabbixRulePanel(),
            JSONPanel('conditions', title=_('Conditions')),
            ZabbixRuleMacroPanel(title=_('Macro')),
            CustomFieldsPanel(),
            TagsPanel(),
            CommentsPanel(),
        ],
        right_panels=[
            ObjectsTablePanel(
                'netbox_zabbix.ZabbixTemplate',
                filters={'rule_id': lambda ctx: ctx['object'].pk},
                include_columns=['name', 'description'],
            ),
            ObjectsTablePanel(
                'netbox_zabbix.ZabbixHostGroup',
                filters={'rule_id': lambda ctx: ctx['object'].pk},
                include_columns=['name', 'description'],
            ),
            ObjectsTablePanel(
                'netbox_zabbix.ZabbixHost',
                filters={'rule_id': lambda ctx: ctx['object'].pk},
                title=_('Matched Hosts'),
            ),
            ObjectsTablePanel(
                'netbox_zabbix.ZabbixHostMacro',
                filters={'rule_id': lambda ctx: ctx['object'].pk},
                title=_('Managed Macros'),
            ),
        ],
    )


@register_model_view(ZabbixRule, name='add', detail=False)
@register_model_view(ZabbixRule, name='edit')
class ZabbixRuleEditView(ObjectEditView):
    queryset = ZabbixRule.objects.all()
    form = forms.ZabbixRuleForm


@register_model_view(ZabbixRule, name='delete')
class ZabbixRuleDeleteView(ObjectDeleteView):
    queryset = ZabbixRule.objects.all()


@register_model_view(ZabbixRule, 'bulk_delete', path='delete', detail=False)
class ZabbixRuleBulkDeleteView(BulkDeleteView):
    queryset = ZabbixRule.objects.all()
    filterset = filtersets.ZabbixRuleFilterSet
    table = tables.ZabbixRuleTable
