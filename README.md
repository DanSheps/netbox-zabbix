# Netbox Zabbix

A NetBox plugin providing two-way synchronization between NetBox and Zabbix.

# Requirements

* Zabbix 7.0 or later (proxy groups, `monitored_by` and SNMP `max_repetitions` are used)
* A Zabbix API token with permission to read proxies, proxy groups, templates and host groups, and to manage hosts

# Installation

1. Install the plugin within your environment (`pip install netbox-zabbix`).
2. Add `netbox_zabbix` to `PLUGINS` and run `manage.py migrate`.
3. Create a **Zabbix Server** in NetBox with the API URL and API token.
4. Optionally run `manage.py testapi` to verify NetBox can reach the API of every configured Zabbix server.

# Settings

```python
PLUGINS_CONFIG = {
    'netbox_zabbix': {
        'sync_interval': 1440,  # Minutes between scheduled two-way synchronizations
    },
}
```

# Data Model

| NetBox model | Zabbix object | Direction |
|---|---|---|
| Zabbix Proxy Group | Proxy group | Zabbix → NetBox |
| Zabbix Proxy | Proxy | Zabbix → NetBox |
| Zabbix Template | Template | Zabbix → NetBox |
| Zabbix Host Group | Host group | Zabbix → NetBox |
| Zabbix Host | Host (assigned to a device, VDC, virtual chassis or virtual machine) | Two-way |
| Zabbix Host Interface | Host interface | Two-way |
| Zabbix Host Interface SNMP | Host interface SNMP details | Two-way |
| Zabbix Host Macro | Host user macro | Two-way |
| Zabbix Host Rule | - (NetBox automation) | NetBox ? Zabbix |
| Zabbix Interface Rule | - (NetBox automation) | NetBox ? Zabbix |
| Zabbix Rule | - (NetBox automation) | NetBox ? Zabbix |

All Zabbix objects are scoped to a Zabbix server and identified by their Zabbix ID (`zid`). The Zabbix host name is
the name of the assigned NetBox object.

# Automation

Host and interface rules enroll devices and virtual machines in Zabbix automatically. Like [rules](#rules), each
one is evaluated against one object type (device, virtual device context, virtual chassis or virtual machine) and a
set of **conditions** in the [event rule](https://netboxlabs.com/docs/netbox/reference/conditions/) syntax, evaluated
against the object's REST API representation. Empty conditions match every object of the type. Objects without a name
are never matched.

## Host Rules

A host rule belongs to the Zabbix server hosts are created on, and optionally defines a proxy or proxy group. For
every enabled host rule:

* **Create** - a matching object without a host on the rule's server gets a new host, with the proxy/proxy group of
  the matching rule with the lowest weight (then name). The host records the rule that created it, and interface
  rules are applied to it right away. Host groups and
  templates are applied by [rules](#rules); a host is not pushed to Zabbix until it has at least one host group.
* **Reconcile** - a host created by a host rule which no longer matches is handed over to another matching host rule
  of the same server. Hosts created manually or pulled from Zabbix are never taken over.
* **Retire** - a host created by a host rule is deleted (from NetBox and Zabbix) once its object no longer matches
  any enabled host rule of that server.

Disabling or deleting a host rule retires every host it created: each is handed over to another matching host rule of
the same server, or deleted.

Host and interface rules are applied in a background job whenever an object of a supported type is created, edited
(including tags) or deleted, and during every scheduled sync. Saving a host or interface rule applies just that rule:
hosts or interfaces are created for objects which now match, and those it created for objects which no longer match
are retired. Rules (and interface rules) are then applied to any hosts created, in the same job.

Example: monitor all active Cisco devices (object type *DCIM > Device*):

```json
{"and": [
  {"attr": "status.value", "value": "active"},
  {"attr": "platform.slug", "value": "cisco-ios"}
]}
```

## Interface Rules

An interface rule defines an interface type, connection type, port (blank for the default port of the type) and, for
SNMP interfaces, the SNMP settings. It may be limited to a Zabbix server, in which case it only applies to hosts on
that server. For every Zabbix host on an enabled server whose object matches an enabled interface rule, an interface
is created using the object's primary IP address (that of the master device for a virtual chassis; and its DNS name
for DNS connections; objects without them are
skipped). An existing interface of the same type on the same IP address satisfies the rule. Interfaces created by a
rule are kept in line with it, and are deleted once the object no longer matches (another interface of the same type
is then made the default). Disabling or deleting an interface rule deletes the interfaces it created.

## Rules

A rule applies a macro, templates and/or host groups to the Zabbix hosts of NetBox objects that match a set of
conditions, and removes them again once the object no longer matches. A rule is evaluated against one object type:

| Object type | Hosts the rule applies to |
|---|---|
| Device, virtual device context, virtual chassis, virtual machine | The object's own hosts |
| Interface, module | The hosts of the parent device and its virtual chassis |
| VM interface | The hosts of the parent virtual machine |

**Conditions** use the [event rule](https://netboxlabs.com/docs/netbox/reference/conditions/) syntax and are
evaluated against the object's REST API representation. Empty conditions match every object of the type. A condition
referring to a missing attribute (or one beneath a null value, e.g. `lag.id` on an interface without a LAG) does not
match.

**Macros** - the macro name and value may contain Jinja2, rendered with the matching object as `object`. Macros
managed by a rule are marked as such and described as `Managed by NetBox rule: <name>`. If several rules set the same
macro on a host, the rule with the lowest weight (then name) wins. A manually created macro with the same name is
taken over by the rule.

**Templates and host groups** require the rule to be limited to a Zabbix server. Only templates and host groups that
a rule added are removed again; ones the host already had are left alone, and a host's last host group is never
removed.

**Discovered hosts** - rules only apply to discovered hosts if **Match discovered hosts** is enabled. Zabbix manages the
templates and host groups of discovered hosts, so a rule matching discovered hosts can only set a macro; it cannot have
templates or host groups. When a rule no longer matches a discovered host (including when a host becomes discovered,
or the option is disabled), the macro it set is removed.

Rules are re-evaluated in a background job whenever a relevant object is created, edited (including tags) or deleted
? editing a device also re-evaluates rules for its interfaces and modules ? as well as when a rule is saved, a Zabbix
host is created, and during every scheduled sync. Disabling or deleting a rule removes everything it applied.

Example: enable monitoring of connected LAG member interfaces (object type *DCIM > Interface*):

* Conditions:

  ```json
  {"and": [
    {"attr": "lag", "value": null, "negate": true},
    {"attr": "cable", "value": null, "negate": true}
  ]}
  ```

* Macro: `{$IF.MONITOR:"{{ object.name }}"}`, value `1`

When the interface is removed from the LAG or its cable is disconnected, the macro is deleted from the host.

Example: apply a template to a device type (object type *DCIM > Device*, Zabbix server set):

* Conditions: `{"attr": "device_type.slug", "value": "c9300-48p"}`
* Templates: `Cisco IOS by SNMP`

## Host Macros

Host macros are synchronized in both directions with the host's user macros. Secret macro values are never returned
by Zabbix: the NetBox value is kept, and a secret macro without a value in NetBox leaves the Zabbix value unchanged.
Secret values are masked in the UI and REST API.

# Synchronization

The **Sync Zabbix** system job runs every `sync_interval` minutes against every enabled Zabbix server, in this order:

1. Pull proxy groups, proxies, templates and host groups.
2. Apply host and interface rules (see [Automation](#automation)).
3. Apply rules (see [Rules](#rules)).
4. Push every Zabbix Host that has changed in NetBox since its last sync (the host, or any of its interfaces, SNMP
   settings or macros, was modified after `last_synced`; only macro changes count for discovered hosts). New hosts are
   created in Zabbix; an existing Zabbix host with the same
   name is adopted.
5. Pull hosts, host interfaces and host macros. Hosts that still have pending NetBox changes (e.g. because the push failed) are
   skipped, so NetBox changes are never overwritten before they reach Zabbix.

Conflict handling:

* A host modified in NetBox since its last sync is pushed (NetBox wins); otherwise Zabbix is authoritative.
* Discovered hosts (created in Zabbix from a host prototype by low-level discovery, shown as **Discovered** on the host)
  are managed by Zabbix: only their macros are pushed (and macro deletions propagated), other NetBox changes to them
  are overwritten on the next pull, deleting them in NetBox does not delete them from Zabbix, host and interface rules
  do not modify them, and rules only set macros on them when set to match discovered hosts.
* Objects deleted in Zabbix are deleted from NetBox on the next pull.
* Deleting a Zabbix Host, Host Interface or Host Macro in NetBox deletes it from Zabbix (via a background job).
* SNMPv3 passphrases are only overwritten in NetBox when Zabbix returns them.

Manual sync jobs can be queued from the **Sync** button on each list view; on the host and interface rule
lists it applies the host and interface rules (and rules for any new hosts), and on the rule list it applies all rules, then pushes the resulting changes. `manage.py testsync` runs the full
synchronization immediately (also when `DEBUG` is enabled, where the scheduled job is skipped).

A single host can be synchronized from the host, host interface and host macro detail views (and the matching REST API
endpoints, which also include host interface SNMP). These act on the related host only:

* **Sync Host** button / `POST <endpoint>/<id>/sync/`: enqueue a sync job (push, then pull) for the host. The API
  returns the job; an already enqueued sync job for the host is reused instead of queuing another. Requires the view
  permission on the object and the change permission on the host (API: write-enabled token), and the host must have
  pending changes and belong to an enabled Zabbix server (otherwise `400`/an error message). Only the macros of a
  discovered host are pushed.
* **Pending Changes** tab / `GET <endpoint>/<id>/pending-changes/`: list the changelog entries of the host, its
  interfaces, SNMP settings and macros recorded since the host was last synchronized. Requires the view permission on
  the object and on changelog entries.

`manage.py zabbixsync [type ...]` runs individual manual sync jobs and waits for them to complete. Valid types are
`proxy-groups`, `proxies`, `templates`, `host-groups`, `hosts` and `interfaces`; with no type, all are run in that
order. Options:

* `--background`: enqueue the jobs for the background worker and exit without waiting. When more than one sync is
  selected, each job is scheduled one minute after the previous.
* `--user USERNAME`: user to run as (and to attribute changes to). Defaults to the NetBox user matching the current OS
  user, falling back to the first superuser.
* `-v 0|1|2`: job log output (none, info, debug) when running in the foreground.

# Upgrading

Migration `0005` marks all existing hosts that already have a Zabbix ID as synchronized, so the first run after the
upgrade does not push every host. The previous per-model `SystemSync*` jobs are retired: if they are still scheduled
they log a message and stop rescheduling themselves.

Migration `0006` assigns existing host templates to the Zabbix server of their templates/host groups (or to the only
server, if there is just one). Host templates whose server cannot be determined are disabled and must be assigned a
server before they are enabled again.

Migration `0007` adds host macros and rules. Existing Zabbix host macros are imported on the next sync.

Migration `0009` replaces host templates and interface templates with host rules and interface rules. The match
criteria of each template are converted into conditions; regions, site groups, cluster types, cluster groups, tenant
groups and other nested selections are expanded into the IDs of the sites, clusters, tenants etc. they contained at
the time of the upgrade, so review the converted conditions afterwards. A template which could match both devices and
virtual machines becomes two rules (suffixed `(Devices)` and `(Virtual Machines)`). Templates without criteria become
disabled rules. Host templates without a server are assigned the only server, or deleted if there are several. The
templates and host groups of host templates are dropped: create [rules](#rules) to apply them instead. Host groups are
no longer required on Zabbix hosts.
