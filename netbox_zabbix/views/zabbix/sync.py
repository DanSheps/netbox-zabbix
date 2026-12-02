"""
Views for manual synchronization of Zabbix objects.

These views handle queuing of manual sync jobs for various Zabbix entity types.
"""

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.views.generic import View
from utilities.views import register_model_view, GetReturnURLMixin

from netbox_zabbix.jobs import (
    ManualSyncZabbixProxyGroups,
    ManualSyncZabbixProxies,
    ManualSyncZabbixHostGroups,
    ManualSyncZabbixTemplates,
    ManualSyncZabbixHost,
    ManualApplyZabbixRules,
    ManualApplyZabbixTemplates,
)
from netbox_zabbix.models import (
    ZabbixProxyGroup,
    ZabbixProxy,
    ZabbixHostGroup,
    ZabbixTemplate,
    ZabbixHost,
    ZabbixHostTemplate,
    ZabbixInterfaceTemplate,
    ZabbixRule,
)

__all__ = (
    'ZabbixProxyGroupSyncView',
    'ZabbixProxySyncView',
    'ZabbixHostGroupSyncView',
    'ZabbixTemplateSyncView',
    'ZabbixHostSyncView',
    'ZabbixHostTemplateSyncView',
    'ZabbixInterfaceTemplateSyncView',
    'ZabbixRuleSyncView',
)


class ManualSyncViewMixin:
    """
    Mixin for manual sync views that handles job queuing.
    Subclasses should define:
    - job_class: The job class to queue
    - model: The model being synced
    """

    job_class = None
    queryset = None
    template_name = 'netbox_zabbix/sync.html'

    def dispatch(self, request, *args, **kwargs):
        model = self.queryset.model
        permissions = (
            f'{model._meta.app_label}.{action}_{model._meta.model_name}'
            for action in ('add', 'change', 'delete')
        )
        if not all(request.user.has_perm(permission) for permission in permissions):
            raise PermissionDenied()
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, *args, **kwargs):
        """Display confirmation page for sync."""
        context = {
            'model_name': self.queryset.model._meta.verbose_name_plural,
            'title': f'Sync {self.queryset.model._meta.verbose_name_plural}',
        }
        return render(request, self.template_name, context)

    def post(self, request, *args, **kwargs):
        """Queue the manual sync job and redirect with success message."""
        if self.job_class:
            # Instantiate and enqueue the job
            self.job_class.enqueue(user=request.user, immediate=False)

            # Add success message
            messages.success(
                request,
                f'Sync job for {self.queryset.model._meta.verbose_name_plural} has been queued.',
            )

        # Redirect back to the list view
        return redirect(self.get_return_url(request))


@register_model_view(ZabbixProxyGroup, name='sync', path='sync', detail=False)
class ZabbixProxyGroupSyncView(ManualSyncViewMixin, GetReturnURLMixin, View):
    """Manual sync view for Zabbix Proxy Groups."""

    queryset = ZabbixProxyGroup.objects.all()
    job_class = ManualSyncZabbixProxyGroups


@register_model_view(ZabbixProxy, name='sync', path='sync', detail=False)
class ZabbixProxySyncView(ManualSyncViewMixin, GetReturnURLMixin, View):
    """Manual sync view for Zabbix Proxies."""

    queryset = ZabbixProxy.objects.all()
    job_class = ManualSyncZabbixProxies


@register_model_view(ZabbixHostGroup, name='sync', path='sync', detail=False)
class ZabbixHostGroupSyncView(ManualSyncViewMixin, GetReturnURLMixin, View):
    """Manual sync view for Zabbix Host Groups."""

    queryset = ZabbixHostGroup.objects.all()
    job_class = ManualSyncZabbixHostGroups


@register_model_view(ZabbixTemplate, name='sync', path='sync', detail=False)
class ZabbixTemplateSyncView(ManualSyncViewMixin, GetReturnURLMixin, View):
    """Manual sync view for Zabbix Templates."""

    queryset = ZabbixTemplate.objects.all()
    job_class = ManualSyncZabbixTemplates


@register_model_view(ZabbixHost, name='sync', path='sync', detail=False)
class ZabbixHostSyncView(ManualSyncViewMixin, GetReturnURLMixin, View):
    """Manual sync view for Zabbix Hosts."""

    queryset = ZabbixHost.objects.all()
    job_class = ManualSyncZabbixHost


@register_model_view(ZabbixHostTemplate, name='sync', path='sync', detail=False)
class ZabbixHostTemplateSyncView(ManualSyncViewMixin, GetReturnURLMixin, View):
    """Apply host and interface templates and push the resulting changes to Zabbix."""

    queryset = ZabbixHostTemplate.objects.all()
    job_class = ManualApplyZabbixTemplates


@register_model_view(ZabbixInterfaceTemplate, name='sync', path='sync', detail=False)
class ZabbixInterfaceTemplateSyncView(ManualSyncViewMixin, GetReturnURLMixin, View):
    """Apply host and interface templates and push the resulting changes to Zabbix."""

    queryset = ZabbixInterfaceTemplate.objects.all()
    job_class = ManualApplyZabbixTemplates


@register_model_view(ZabbixRule, name='sync', path='sync', detail=False)
class ZabbixRuleSyncView(ManualSyncViewMixin, GetReturnURLMixin, View):
    """Apply all rules and push the affected hosts to Zabbix."""

    queryset = ZabbixRule.objects.all()
    job_class = ManualApplyZabbixRules
