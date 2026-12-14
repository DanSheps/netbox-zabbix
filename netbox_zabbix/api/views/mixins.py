from core.api.serializers import JobSerializer, ObjectChangeSerializer
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from netbox.api.authentication import TokenPermissions
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from netbox_zabbix.models import ZabbixHost

__all__ = (
    'ZabbixHostSyncMixin',
    'ZabbixHostSyncPermission',
)


class ZabbixHostSyncPermission(TokenPermissions):
    """
    Require view permission on the viewset's model (in place of the add permission a POST otherwise maps to) for the
    host sync action. Token write ability is still enforced; the change permission on the host is checked by the action.
    """

    perms_map = {  # noqa: RUF012
        **TokenPermissions.perms_map,
        'POST': ['%(app_label)s.view_%(model_name)s'],
    }


class ZabbixHostSyncMixin:
    """
    Add actions to synchronize the single Zabbix host related to an object (see the models' zabbix_host property) and
    to list its pending changes.
    """

    def get_permissions(self):
        if self.action == 'sync':
            return [ZabbixHostSyncPermission()]
        return super().get_permissions()

    @extend_schema(request=None, responses={200: JobSerializer})
    @action(detail=True, methods=['post'], url_path='sync')
    def sync(self, request, pk):
        """
        Enqueue a job which pushes the related Zabbix host to Zabbix, then pulls it back. An already enqueued sync job
        for the host is returned rather than queuing another. Only hosts with pending changes are synchronized.
        """
        from netbox_zabbix.jobs import ManualSyncZabbixHost

        # initial() narrowed self.queryset to the add permission, which does not govern this action
        obj = get_object_or_404(self.queryset.model.objects.restrict(request.user, 'view'), pk=pk)
        host = obj.zabbix_host
        if not ZabbixHost.objects.restrict(request.user, 'change').filter(pk=host.pk).exists():
            raise PermissionDenied(_('This user does not have permission to synchronize this host.'))
        if error := host.get_sync_error():
            return Response({'detail': error}, status=status.HTTP_400_BAD_REQUEST)

        job = ManualSyncZabbixHost.enqueue_once(instance=host, user=request.user)
        return Response(JobSerializer(job, context={'request': request}).data)

    @extend_schema(request=None, responses={200: ObjectChangeSerializer(many=True)})
    @action(detail=True, methods=['get'], url_path='pending-changes')
    def pending_changes(self, request, pk):
        """
        List the change records of the related Zabbix host, its interfaces, SNMP settings and macros made since the
        host was last synchronized with Zabbix.
        """
        host = self.get_object().zabbix_host
        queryset = (
            host.get_pending_objectchanges()
            .restrict(request.user, 'view')
            .select_related('user', 'changed_object_type')
        )
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = ObjectChangeSerializer(page, many=True, context={'request': request})
            return self.get_paginated_response(serializer.data)
        return Response(ObjectChangeSerializer(queryset, many=True, context={'request': request}).data)
