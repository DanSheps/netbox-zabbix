from django.db.models import Count
from django.utils.translation import gettext as _

from netbox.views.generic import (
    ObjectView,
    ObjectEditView,
    ObjectDeleteView,
    ObjectListView,
    BulkEditView,
    BulkDeleteView,
    BulkImportView,
    BulkRenameView,
    ObjectChildrenView,
)
from netbox.ui import actions, layout
from netbox.ui.panels import (
    CommentsPanel,
    ContextTablePanel,
    JSONPanel,
    NestedGroupObjectPanel,
    ObjectsTablePanel,
    OrganizationalObjectPanel,
    Panel,
    TemplatePanel,
)
from extras.ui.panels import CustomFieldsPanel, ImageAttachmentsPanel, TagsPanel
from netbox_zabbix.ui.actions.host import AddOrEditInterface
from netbox_zabbix.ui.actions.sync import SyncHost, SyncObject
from utilities.permissions import get_permission_for_model
from utilities.views import (
    register_model_view,
    ViewTab,
    get_viewname,
)

from netbox_zabbix.models import (
    ZabbixHostGroup,
    ZabbixTemplate,
    ZabbixHost,
    ZabbixHostInterface,
    ZabbixHostTemplate,
    ZabbixHostInterfaceSNMP,
    ZabbixInterfaceTemplate,
)
from netbox_zabbix import filtersets, forms, tables
from netbox_zabbix.ui import (
    ZabbixHostGroupPanel,
    ZabbixHostPanel,
    ZabbixHostInterfacePanel,
    ZabbixManagedHostTemplatePanel,
    ZabbixHostSNMPInterfacePanel,
    ZabbixInterfaceTemplatePanel,
    ZabbixInterfaceTemplateSNMPPanel,
    ZabbixMatchCriteriaPanel,
)

__all__ = (
    "ZabbixHostGroupListView",
    "ZabbixHostGroupView",
    "ZabbixHostGroupEditView",
    "ZabbixHostGroupDeleteView",
    # "ZabbixHostGroupBulkImportView",
    "ZabbixHostGroupBulkEditView",
    "ZabbixHostGroupBulkDeleteView",
    "ZabbixHostGroupBulkRenameView",
)


@register_model_view(ZabbixHostGroup, name="list", path="", detail=False)
class ZabbixHostGroupListView(ObjectListView):
    actions = ObjectListView.actions + (SyncObject,)
    queryset = ZabbixHostGroup.objects.all()

    filterset = filtersets.ZabbixHostGroupFilterSet
    filterset_form = forms.ZabbixHostGroupFilterForm
    table = tables.ZabbixHostGroupTable
    action_buttons = ("add",)


@register_model_view(ZabbixHostGroup)
class ZabbixHostGroupView(ObjectView):
    queryset = ZabbixHostGroup.objects.all()
    template_name = 'generic/object.html'
    layout = layout.SimpleLayout(
        left_panels=[
            ZabbixHostGroupPanel(),
            CustomFieldsPanel(),
            TagsPanel(),
            CommentsPanel(),
        ],
        right_panels=[],
    )


@register_model_view(ZabbixHostGroup, name='hosts')
class ZabbixHostGroupHostsListView(ObjectChildrenView):
    queryset = ZabbixHostGroup.objects.all()
    child_model = ZabbixHost
    table = tables.ZabbixHostTable
    filterset = filtersets.ZabbixHostFilterSet
    filterset_form = forms.ZabbixHostFilterForm
    actions = ObjectChildrenView.actions
    tab = ViewTab(
        label='Hosts',
        badge=lambda obj: ZabbixHostGroupHostsListView.child_model.objects.filter(groups=obj).count(),
    )

    def get_children(self, request, parent):
        return self.child_model.objects.filter(groups=parent)


@register_model_view(ZabbixHostGroup, name="add", detail=False)
@register_model_view(ZabbixHostGroup, name="edit")
class ZabbixHostGroupEditView(ObjectEditView):
    queryset = ZabbixHostGroup.objects.all()
    form = forms.ZabbixHostGroupForm


@register_model_view(ZabbixHostGroup, name="delete")
class ZabbixHostGroupDeleteView(ObjectDeleteView):
    queryset = ZabbixHostGroup.objects.all()


@register_model_view(ZabbixHostGroup, 'bulk_edit', path='edit', detail=False)
class ZabbixHostGroupBulkEditView(BulkEditView):
    queryset = ZabbixHostGroup.objects.all()
    filterset = filtersets.ZabbixHostGroupFilterSet
    table = tables.ZabbixHostGroupTable
    form = forms.ZabbixHostGroupBulkEditForm


@register_model_view(ZabbixHostGroup, 'bulk_rename', path='rename', detail=False)
class ZabbixHostGroupBulkRenameView(BulkRenameView):
    queryset = ZabbixHostGroup.objects.all()
    filterset = filtersets.ZabbixHostGroupFilterSet


@register_model_view(ZabbixHostGroup, 'bulk_delete', path='delete', detail=False)
class ZabbixHostGroupBulkDeleteView(BulkDeleteView):
    queryset = ZabbixHostGroup.objects.all()
    filterset = filtersets.ZabbixHostGroupFilterSet
    table = tables.ZabbixHostGroupTable


@register_model_view(ZabbixHost, name="list", path="", detail=False)
class ZabbixHostListView(ObjectListView):
    actions = ObjectListView.actions + (SyncObject,)
    queryset = ZabbixHost.objects.all()

    filterset = filtersets.ZabbixHostFilterSet
    filterset_form = forms.ZabbixHostFilterForm
    table = tables.ZabbixHostTable
    action_buttons = ("add",)


@register_model_view(ZabbixHost)
class ZabbixHostView(ObjectView):
    queryset = ZabbixHost.objects.all()
    template_name = 'generic/object.html'
    layout = layout.SimpleLayout(
        left_panels=[
            ZabbixHostPanel(),
            CustomFieldsPanel(),
            TagsPanel(),
            CommentsPanel(),
        ],
        right_panels=[],
    )
    actions = (SyncHost,) + ObjectView.actions


@register_model_view(ZabbixHost, name='interfaces')
class ZabbixHostInterfacesListView(ObjectChildrenView):
    queryset = ZabbixHost.objects.all()
    child_model = ZabbixHostInterface
    table = tables.ZabbixHostInterfaceTable
    filterset = filtersets.ZabbixHostInterfaceFilterSet
    filterset_form = forms.ZabbixHostInterfaceFilterForm
    actions = ObjectChildrenView.actions
    tab = ViewTab(
        label='Interfaces',
        badge=lambda obj: ZabbixHostInterfacesListView.child_model.objects.filter(host=obj).count(),
    )

    def get_children(self, request, parent):
        return self.child_model.objects.filter(host=parent)


@register_model_view(ZabbixHost, name="add", detail=False)
@register_model_view(ZabbixHost, name="edit")
class ZabbixHostEditView(ObjectEditView):
    queryset = ZabbixHost.objects.all()
    form = forms.ZabbixHostForm


@register_model_view(ZabbixHost, name="delete")
class ZabbixHostDeleteView(ObjectDeleteView):
    queryset = ZabbixHost.objects.all()


@register_model_view(ZabbixHost, 'bulk_edit', path='edit', detail=False)
class ZabbixHostBulkEditView(BulkEditView):
    queryset = ZabbixHost.objects.all()
    filterset = filtersets.ZabbixHostFilterSet
    table = tables.ZabbixHostTable
    form = forms.ZabbixHostBulkEditForm


@register_model_view(ZabbixHost, 'bulk_rename', path='rename', detail=False)
class ZabbixHostBulkRenameView(BulkRenameView):
    queryset = ZabbixHost.objects.all()
    filterset = filtersets.ZabbixHostFilterSet


@register_model_view(ZabbixHost, 'bulk_delete', path='delete', detail=False)
class ZabbixHostBulkDeleteView(BulkDeleteView):
    queryset = ZabbixHost.objects.all()
    filterset = filtersets.ZabbixHostFilterSet
    table = tables.ZabbixHostTable


@register_model_view(ZabbixHostInterface, name="list", path="", detail=False)
class ZabbixHostInterfaceListView(ObjectListView):
    queryset = ZabbixHostInterface.objects.all()

    filterset = filtersets.ZabbixHostInterfaceFilterSet
    filterset_form = forms.ZabbixHostInterfaceFilterForm
    table = tables.ZabbixHostInterfaceTable
    action_buttons = ("add",)


@register_model_view(ZabbixHostInterface)
class ZabbixHostInterfaceView(ObjectView):
    queryset = ZabbixHostInterface.objects.all()
    template_name = 'generic/object.html'
    layout = layout.SimpleLayout(
        left_panels=[
            ZabbixHostInterfacePanel(),
            ZabbixHostSNMPInterfacePanel(
                accessor='object.snmp',
                actions=(AddOrEditInterface(parent=lambda ctx: ctx['parent_interface']),),
            ),
            CustomFieldsPanel(),
            TagsPanel(),
            CommentsPanel(),
        ],
        right_panels=[],
    )
    actions = (SyncHost,) + ObjectView.actions


@register_model_view(ZabbixHostInterface, name="add", detail=False)
@register_model_view(ZabbixHostInterface, name="edit")
class ZabbixHostInterfaceEditView(ObjectEditView):
    queryset = ZabbixHostInterface.objects.all()
    form = forms.ZabbixHostInterfaceForm


@register_model_view(ZabbixHostInterface, name="delete")
class ZabbixHostInterfaceDeleteView(ObjectDeleteView):
    queryset = ZabbixHostInterface.objects.all()


@register_model_view(ZabbixHostInterface, 'bulk_edit', path='edit', detail=False)
class ZabbixHostInterfaceBulkEditView(BulkEditView):
    queryset = ZabbixHostInterface.objects.all()
    filterset = filtersets.ZabbixHostInterfaceFilterSet
    table = tables.ZabbixHostInterfaceTable
    form = forms.ZabbixHostInterfaceBulkEditForm


@register_model_view(ZabbixHostInterface, 'bulk_rename', path='rename', detail=False)
class ZabbixHostInterfaceBulkRenameView(BulkRenameView):
    queryset = ZabbixHostInterface.objects.all()
    filterset = filtersets.ZabbixHostInterfaceFilterSet


@register_model_view(ZabbixHostInterface, 'bulk_delete', path='delete', detail=False)
class ZabbixHostInterfaceBulkDeleteView(BulkDeleteView):
    queryset = ZabbixHostInterface.objects.all()
    filterset = filtersets.ZabbixHostInterfaceFilterSet
    table = tables.ZabbixHostInterfaceTable


@register_model_view(ZabbixHostInterfaceSNMP, name="add", detail=False)
@register_model_view(ZabbixHostInterfaceSNMP, name="edit")
class ZabbixHostInterfaceSNMPEditView(ObjectEditView):
    queryset = ZabbixHostInterfaceSNMP.objects.all()
    form = forms.ZabbixHostInterfaceSNMPForm


@register_model_view(ZabbixHostTemplate, name="list", path="", detail=False)
class ZabbixManagedHostTemplateListView(ObjectListView):
    actions = ObjectListView.actions + (SyncObject,)
    queryset = ZabbixHostTemplate.objects.annotate(host_count=Count('hosts', distinct=True))

    filterset = filtersets.ZabbixHostTemplateFilterSet
    filterset_form = forms.ZabbixHostTemplateFilterForm
    table = tables.ZabbixManagedHostTemplateTable
    action_buttons = ("add",)


@register_model_view(ZabbixHostTemplate)
class ZabbixManagedHostTemplateView(ObjectView):
    queryset = ZabbixHostTemplate.objects.all()
    template_name = 'generic/object.html'
    layout = layout.SimpleLayout(
        left_panels=[
            ZabbixManagedHostTemplatePanel(),
            ZabbixMatchCriteriaPanel(title=_('Matching Criteria')),
            CustomFieldsPanel(),
            TagsPanel(),
            CommentsPanel(),
        ],
        right_panels=[
            ObjectsTablePanel(
                'netbox_zabbix.ZabbixTemplate',
                filters={'host_template_id': lambda ctx: ctx['object'].pk},
                include_columns=['name', 'description'],
            ),
            ObjectsTablePanel(
                'netbox_zabbix.ZabbixHostGroup',
                filters={'host_template_id': lambda ctx: ctx['object'].pk},
                include_columns=['name', 'description'],
            ),
            ObjectsTablePanel(
                'netbox_zabbix.ZabbixHost',
                filters={'host_template_id': lambda ctx: ctx['object'].pk},
                title=_('Created Hosts'),
            ),
        ],
    )


@register_model_view(ZabbixHostTemplate, name="add", detail=False)
@register_model_view(ZabbixHostTemplate, name="edit")
class ZabbixManagedHostTemplateEditView(ObjectEditView):
    queryset = ZabbixHostTemplate.objects.all()
    form = forms.ZabbixManagedHostTemplateForm


@register_model_view(ZabbixHostTemplate, name="delete")
class ZabbixManagedHostTemplateDeleteView(ObjectDeleteView):
    queryset = ZabbixHostTemplate.objects.all()


@register_model_view(ZabbixHostTemplate, 'bulk_delete', path='delete', detail=False)
class ZabbixManagedHostTemplateBulkDeleteView(BulkDeleteView):
    queryset = ZabbixHostTemplate.objects.all()
    filterset = filtersets.ZabbixHostTemplateFilterSet
    table = tables.ZabbixManagedHostTemplateTable


@register_model_view(ZabbixInterfaceTemplate, name="list", path="", detail=False)
class ZabbixInterfaceTemplateListView(ObjectListView):
    actions = ObjectListView.actions + (SyncObject,)
    queryset = ZabbixInterfaceTemplate.objects.annotate(interface_count=Count('interfaces', distinct=True))

    filterset = filtersets.ZabbixInterfaceTemplateFilterSet
    filterset_form = forms.ZabbixInterfaceTemplateFilterForm
    table = tables.ZabbixInterfaceTemplateTable
    action_buttons = ("add",)


@register_model_view(ZabbixInterfaceTemplate)
class ZabbixInterfaceTemplateView(ObjectView):
    queryset = ZabbixInterfaceTemplate.objects.all()
    template_name = 'generic/object.html'
    layout = layout.SimpleLayout(
        left_panels=[
            ZabbixInterfaceTemplatePanel(),
            ZabbixInterfaceTemplateSNMPPanel(title=_('SNMP')),
            CustomFieldsPanel(),
            TagsPanel(),
            CommentsPanel(),
        ],
        right_panels=[
            ZabbixMatchCriteriaPanel(title=_('Matching Criteria')),
            ObjectsTablePanel(
                'netbox_zabbix.ZabbixHostInterface',
                filters={'interface_template_id': lambda ctx: ctx['object'].pk},
                title=_('Created Interfaces'),
            ),
        ],
    )


@register_model_view(ZabbixInterfaceTemplate, name="add", detail=False)
@register_model_view(ZabbixInterfaceTemplate, name="edit")
class ZabbixInterfaceTemplateEditView(ObjectEditView):
    queryset = ZabbixInterfaceTemplate.objects.all()
    form = forms.ZabbixInterfaceTemplateForm


@register_model_view(ZabbixInterfaceTemplate, name="delete")
class ZabbixInterfaceTemplateDeleteView(ObjectDeleteView):
    queryset = ZabbixInterfaceTemplate.objects.all()


@register_model_view(ZabbixInterfaceTemplate, 'bulk_delete', path='delete', detail=False)
class ZabbixInterfaceTemplateBulkDeleteView(BulkDeleteView):
    queryset = ZabbixInterfaceTemplate.objects.all()
    filterset = filtersets.ZabbixInterfaceTemplateFilterSet
    table = tables.ZabbixInterfaceTemplateTable
