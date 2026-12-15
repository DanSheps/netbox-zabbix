"""
The scheduled two-way synchronization job.
"""
from netbox.config import get_config
from netbox.jobs import JobRunner, system_job
from netbox.plugins import get_plugin_config

from netbox_zabbix.jobs.common import deferred_deletions, job_event_tracking
from netbox_zabbix.jobs.host_rules import ApplyZabbixHostRulesMixin
from netbox_zabbix.jobs.mixins import JobInstanceMixin
from netbox_zabbix.jobs.rules import ApplyZabbixRulesMixin
from netbox_zabbix.jobs.sync_push import PushZabbixHostsMixin
from netbox_zabbix.jobs.zabbix import SyncZabbixSyncMixin
from netbox_zabbix.models import (
    ZabbixHostGroup,
    ZabbixProxy,
    ZabbixProxyGroup,
    ZabbixTemplate,
)

__all__ = (
    'ManualApplyZabbixHostRules',
    'SystemSyncZabbix',
)


@system_job(interval=get_plugin_config('netbox_zabbix', 'sync_interval', 1440))
class SystemSyncZabbix(
    ApplyZabbixHostRulesMixin,
    ApplyZabbixRulesMixin,
    PushZabbixHostsMixin,
    SyncZabbixSyncMixin,
    JobInstanceMixin,
    JobRunner,
):
    """
    Synchronize NetBox and Zabbix in dependency order:

    1. Pull proxy groups, proxies, templates and host groups from Zabbix
    2. Apply host and interface rules
    3. Apply rules
    4. Push deletions and hosts with pending changes in NetBox to Zabbix
    5. Pull hosts, their interfaces and their macros from Zabbix
    """

    class Meta:
        name = 'Sync Zabbix'
        description = 'Two-way synchronization between NetBox and Zabbix'

    def run(self, *args, force=False, **kwargs):
        if get_config().DEBUG and not force:
            self.logger.info('DEBUG mode enabled, skipping')
            return
        with job_event_tracking(self.job), deferred_deletions():
            for model in (ZabbixProxyGroup, ZabbixProxy, ZabbixTemplate, ZabbixHostGroup):
                self.sync(model=model)
            self.apply_host_rules()
            self.apply_rules()
            self.push_hosts()
            self.pull_hosts()


class ManualApplyZabbixHostRules(
    ApplyZabbixHostRulesMixin,
    ApplyZabbixRulesMixin,
    PushZabbixHostsMixin,
    JobInstanceMixin,
    JobRunner,
):
    """
    Apply host and interface rules, apply rules to the hosts created, then push the resulting changes to Zabbix.
    """

    class Meta:
        name = 'Manual Apply Zabbix Host Rules'
        description = 'Apply host and interface rules and push the changes to Zabbix'

    def run(self, *args, **kwargs):
        with job_event_tracking(self.job), deferred_deletions():
            created = self.apply_host_rules()
            if created:
                # Rules supply the host groups and templates of new hosts
                self.apply_rules_for_objects(created)
            self.push_hosts()
