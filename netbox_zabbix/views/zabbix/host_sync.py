"""
Per-host views: queue a sync of the single Zabbix host related to an object and list its pending changes.
"""

from core.models import ObjectChange
from core.tables import ObjectChangeTable
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.utils.translation import gettext_lazy as _
from django.views.generic import View
from netbox.views.generic import ObjectChildrenView
from utilities.views import GetReturnURLMixin, ViewTab, register_model_view

from netbox_zabbix.jobs import ManualSyncZabbixHost
from netbox_zabbix.models import ZabbixHost, ZabbixHostInterface, ZabbixHostMacro

__all__ = (
    'ZabbixHostInterfacePendingChangesView',
    'ZabbixHostInterfaceSyncHostView',
    'ZabbixHostMacroPendingChangesView',
    'ZabbixHostMacroSyncHostView',
    'ZabbixHostPendingChangesView',
    'ZabbixHostSyncHostView',
)


class SyncHostViewMixin(GetReturnURLMixin):
    """
    POST-only view which enqueues a sync job for the Zabbix host related to the object, reusing an already
    enqueued job for that host.
    """

    queryset = None
    http_method_names = ('post',)

    def post(self, request, pk):
        obj = get_object_or_404(self.queryset.restrict(request.user, 'view'), pk=pk)
        host = obj.zabbix_host
        if not ZabbixHost.objects.restrict(request.user, 'change').filter(pk=host.pk).exists():
            raise PermissionDenied()

        if error := host.get_sync_error():
            messages.error(request, error)
        else:
            ManualSyncZabbixHost.enqueue_once(instance=host, user=request.user)
            messages.success(request, _('Sync job for {host} has been queued.').format(host=host))

        return redirect(self.get_return_url(request, obj))


@register_model_view(ZabbixHost, name='host_sync', path='sync')
class ZabbixHostSyncHostView(SyncHostViewMixin, View):
    queryset = ZabbixHost.objects.all()


@register_model_view(ZabbixHostInterface, name='host_sync', path='sync')
class ZabbixHostInterfaceSyncHostView(SyncHostViewMixin, View):
    queryset = ZabbixHostInterface.objects.select_related('host')


@register_model_view(ZabbixHostMacro, name='host_sync', path='sync')
class ZabbixHostMacroSyncHostView(SyncHostViewMixin, View):
    queryset = ZabbixHostMacro.objects.select_related('host')


def _pending_changes_count(obj):
    return obj.zabbix_host.get_pending_objectchanges().count()


class PendingChangesViewMixin:
    """
    Tab listing the change records of the related Zabbix host which have not yet been synced to Zabbix.
    """

    child_model = ObjectChange
    table = ObjectChangeTable
    actions = ()
    tab = ViewTab(
        label=_('Pending Changes'),
        badge=_pending_changes_count,
        permission='core.view_objectchange',
        hide_if_empty=True,
        weight=3000,
    )

    def get_children(self, request, parent):
        return (
            parent.zabbix_host.get_pending_objectchanges()
            .restrict(request.user, 'view')
            .select_related('user', 'changed_object_type')
        )

    def get_extra_context(self, request, instance):
        return {'base_template': 'generic/object.html'}


@register_model_view(ZabbixHost, name='pending_changes', path='pending-changes')
class ZabbixHostPendingChangesView(PendingChangesViewMixin, ObjectChildrenView):
    queryset = ZabbixHost.objects.all()


@register_model_view(ZabbixHostInterface, name='pending_changes', path='pending-changes')
class ZabbixHostInterfacePendingChangesView(PendingChangesViewMixin, ObjectChildrenView):
    queryset = ZabbixHostInterface.objects.select_related('host')


@register_model_view(ZabbixHostMacro, name='pending_changes', path='pending-changes')
class ZabbixHostMacroPendingChangesView(PendingChangesViewMixin, ObjectChildrenView):
    queryset = ZabbixHostMacro.objects.select_related('host')
