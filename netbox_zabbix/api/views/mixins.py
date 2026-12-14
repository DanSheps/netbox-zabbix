from core.api.serializers import JobSerializer, ObjectChangeSerializer
from core.models import ObjectChange
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from netbox.api.authentication import TokenPermissions
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from netbox_zabbix.models import ZabbixHost, ZabbixHostInterface, ZabbixHostInterfaceSNMP, ZabbixHostMacro

__all__ = (
    'ZabbixHostActionPermission',
    'ZabbixHostSyncMixin',
)


class ZabbixHostActionPermission(TokenPermissions):
    """
    Require view permission on the viewset's model (in place of the add permission a POST otherwise maps to) for the
    host sync actions. Token write ability is still enforced; permissions on the host itself are checked by the action.
    """

    perms_map = {  # noqa: RUF012
        **TokenPermissions.perms_map,
        'POST': ['%(app_label)s.view_%(model_name)s'],
    }


class ZabbixHostSyncMixin:
    """
    Add actions to synchronize the single Zabbix host related to an object and to list its pending changes.
    Subclasses whose model is not ZabbixHost override get_zabbix_host().
    """

    host_actions = ('sync', 'pending_changes')

    def get_permissions(self):
        if self.action in self.host_actions:
            return [ZabbixHostActionPermission()]
        return super().get_permissions()

    def get_zabbix_host(self, obj):
        return obj

    def get_action_host(self, request, pk):
        # initial() narrowed self.queryset to the add permission, which does not govern these actions
        queryset = self.queryset.model.objects.restrict(request.user, 'view')
        return self.get_zabbix_host(get_object_or_404(queryset, pk=pk))

    @extend_schema(request=None, responses={200: JobSerializer})
    @action(detail=True, methods=['post'], url_path='sync')
    def sync(self, request, pk):
        """
        Enqueue a job which pushes the related Zabbix host to Zabbix, then pulls it back. An already enqueued sync job
        for the host is returned rather than queuing another. Only hosts with pending changes are synchronized.
        """
        from netbox_zabbix.jobs import ManualSyncZabbixHost

        host = self.get_action_host(request, pk)
        if not ZabbixHost.objects.restrict(request.user, 'change').filter(pk=host.pk).exists():
            raise PermissionDenied(_('This user does not have permission to synchronize this host.'))

        if host.discovered:
            error = _('Discovered hosts are managed by Zabbix and are never pushed.')
        elif not host.server.enabled:
            error = _('The Zabbix server for this host is disabled.')
        elif not host.has_pending_changes:
            error = _('This host has no pending changes.')
        else:
            error = None
        if error:
            return Response({'detail': error}, status=status.HTTP_400_BAD_REQUEST)

        job = ManualSyncZabbixHost.enqueue_once(instance=host, user=request.user)
        serializer = JobSerializer(job, context={'request': request})
        return Response(serializer.data)

    @extend_schema(request=None, responses={200: ObjectChangeSerializer(many=True)})
    @action(detail=True, methods=['post'], url_path='pending-changes')
    def pending_changes(self, request, pk):
        """
        List the change records of the related Zabbix host, its interfaces, SNMP settings and macros made since the
        host was last synchronized with Zabbix.
        """
        host = self.get_action_host(request, pk)
        queryset = ObjectChange.objects.none()

        # Discovered hosts are never pushed, so they never have pending changes
        if not host.discovered:
            interface_ids = list(host.interfaces.values_list('pk', flat=True))
            objects = (
                (ZabbixHost, [host.pk]),
                (ZabbixHostInterface, interface_ids),
                (
                    ZabbixHostInterfaceSNMP,
                    ZabbixHostInterfaceSNMP.objects.filter(interface_id__in=interface_ids).values_list('pk', flat=True),
                ),
                (ZabbixHostMacro, host.macros.values_list('pk', flat=True)),
            )
            query = Q()
            for model, pks in objects:
                query |= Q(changed_object_type=ContentType.objects.get_for_model(model), changed_object_id__in=pks)
            queryset = ObjectChange.objects.restrict(request.user, 'view').filter(query)
            if host.last_synced is not None:
                queryset = queryset.filter(time__gt=host.last_synced)
        queryset = queryset.select_related('user', 'changed_object_type').order_by('-time')

        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = ObjectChangeSerializer(page, many=True, context={'request': request})
            return self.get_paginated_response(serializer.data)
        serializer = ObjectChangeSerializer(queryset, many=True, context={'request': request})
        return Response(serializer.data)
