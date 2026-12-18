#!/usr/bin/python3
"""Independent pve01 textfiles. Without --directory, only print to stdout."""

import argparse
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import time


HELP = {
    'sas_smart_healthy': 'One if SAS SMART overall health passed.',
    'sas_temperature_celsius': 'Current drive temperature.',
    'sas_grown_defects_total': 'Entries in the SAS grown defect list.',
    'sas_uncorrected_errors_total': 'Uncorrected SAS errors by operation.',
    'sas_non_medium_errors_total': 'SAS errors unrelated to the storage medium.',
    'sas_endurance_used_percent': 'Percentage of rated SSD endurance consumed.',
    'sas_smart_last_success_timestamp_seconds': 'Unix time of complete SMART read.',
    'zpool_vdev_errors_total': 'ZFS vdev errors since last reset.',
    'zpool_scan_in_progress': 'One if this scan is in progress.',
    'zpool_last_scrub_timestamp_seconds': 'Last completed scrub end time or zero if unknown.',
    'zpool_last_scrub_errors': 'Errors reported by the last completed scrub.',
    'zpool_status_last_success_timestamp_seconds': 'Unix time of successful zpool status read.',
    'bmc_sensor_state': 'FreeIPMI state (0 nominal, 1 warning, 2 critical).',
    'bmc_last_success_timestamp_seconds': 'Unix time of last BMC sensor query.',
}


def sample(metric, value, **labels):
    def escape(s):
        return s.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n')

    fields = ','.join(f'{k}="{escape(v)}"' for k, v in labels.items())
    return f'{metric}{{{fields}}} {int(value)}'


def disk_metrics(device):
    # smartctl 7.4 only reports SAS non-medium errors in the original text
    # embedded by --json=o. Exit bits 3-7 can indicate a failing drive!
    result = subprocess.run(['smartctl', '--json=o', '-a', device],
                            stdout=subprocess.PIPE, timeout=30)
    data = json.loads(result.stdout)
    labels = dict(device=device, serial=data['serial_number'], model=data['scsi_model_name'])
    yield sample('sas_smart_healthy', data['smart_status']['passed'], **labels)
    yield sample('sas_temperature_celsius', data['temperature']['current'], **labels)
    yield sample('sas_grown_defects_total', data['scsi_grown_defect_list'], **labels)
    for op in ('read', 'write', 'verify'):
        count = data['scsi_error_counter_log'][op]['total_uncorrected_errors']
        yield sample('sas_uncorrected_errors_total', count, operation=op, **labels)
    for line in data['smartctl']['output']:
        if line.startswith('Non-medium error count:'):
            yield sample('sas_non_medium_errors_total', line.split(':')[1], **labels)
            break
    else:
        raise ValueError('missing non-medium error count')
    if 'scsi_percentage_used_endurance_indicator' in data:
        yield sample('sas_endurance_used_percent',
                     data['scsi_percentage_used_endurance_indicator'], **labels)
    if result.returncode & 7:
        raise ValueError(f'smartctl command error {result.returncode}')
    yield sample('sas_smart_last_success_timestamp_seconds', time.time(), **labels)


def smart():
    # A broken disk must not hide a SMART failure on another disk. Keep any
    # health result we did get, but only timestamp complete observations.
    for block in sorted(Path('/sys/block').glob('sd*')):
        try:
            if (block / 'removable').read_text().strip() == '1':
                continue
            yield from disk_metrics('/dev/' + block.name)
        except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as exc:
            print(f'{block.name}: {exc}', file=sys.stderr)


def vdev_metrics(pool, vdevs):
    for dev in vdevs.values():
        for op in ('read', 'write', 'checksum'):
            yield sample('zpool_vdev_errors_total', dev[op + '_errors'],
                         pool=pool, vdev=dev['name'], operation=op)
        yield from vdev_metrics(pool, dev.get('vdevs', {}))


def zfs(previous):
    # OpenZFS 2.3's JSON gives exact counts and epoch times without parsing
    # localized dates. A new scan replaces scan_stats, even for a resilver.
    pools = json.loads(subprocess.check_output(['zpool', 'status', '-jp']))['pools']
    for pool, status in pools.items():
        yield from vdev_metrics(pool, status['vdevs'])
        scan = status.get('scan_stats', {})
        for job in ('SCRUB', 'RESILVER'):
            running = scan.get('state') == 'SCANNING' and scan['function'] == job
            yield sample('zpool_scan_in_progress', running, pool=pool, scan=job.lower())
        for field, metric in [('end_time', 'zpool_last_scrub_timestamp_seconds'),
                              ('errors', 'zpool_last_scrub_errors')]:
            if scan.get('function') == 'SCRUB' and scan['state'] == 'FINISHED':
                value = scan[field]
            else:
                # Carry the last completed scrub through running/canceled
                # scans. Zero means no completion has ever been observed.
                key = f'{metric}{{pool="{pool}"}}'
                value = previous.get(key, 0)
            yield sample(metric, value, pool=pool)
        yield sample('zpool_status_last_success_timestamp_seconds', time.time(), pool=pool)


def ipmi():
    # FreeIPMI interprets discrete PSU and redundancy events as well as
    # thresholds. An SDR can have no reading (e.g. an unpopulated slot).
    output = subprocess.check_output([
        'ipmi-sensors', '--driver-type=OPENIPMI', '--quiet-cache', '--sdr-cache-recreate',
        '--comma-separated-output', '--no-header-output', '--output-event-bitmask',
        '--output-sensor-state', '--ignore-unrecognized-events',
    ], text=True)
    states = {'Nominal': 0, 'Warning': 1, 'Critical': 2}
    found = False
    for record, name, kind, state, _reading, _unit, _event in csv.reader(output.splitlines()):
        if state in states:
            found = True
            yield sample('bmc_sensor_state', states[state], id=record, sensor=name, type=kind)
    if found:
        yield sample('bmc_last_success_timestamp_seconds', time.time(), collector='ipmi')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', choices=['smart', 'zfs', 'ipmi'])
    parser.add_argument('--directory', type=Path)
    args = parser.parse_args()
    os.environ['LC_ALL'] = 'C'
    previous = {}
    if args.directory:
        dest = args.directory / f'hardware-{args.source}.prom'
        if args.source == 'zfs' and dest.exists():
            previous = dict(line.rsplit(' ', 1) for line in dest.read_text().splitlines()
                            if line.startswith('zpool_last_scrub_'))

    rows = {'smart': smart(), 'ipmi': ipmi(), 'zfs': zfs(previous)}[args.source]
    lines = list(rows)
    if not lines:
        sys.exit('no metrics collected')
    headers = []
    for metric in sorted({line.split('{', 1)[0] for line in lines}):
        kind = 'counter' if metric.endswith('_total') else 'gauge'
        headers.extend([f'# HELP {metric} {HELP[metric]}', f'# TYPE {metric} {kind}'])
    output = '\n'.join(headers + lines) + '\n'
    if args.directory:
        # Never expose a partial file to node_exporter. A failed command
        # leaves the previous timestamp in place for the staleness alert.
        temp = dest.with_suffix('.tmp')
        temp.write_text(output)
        temp.replace(dest)
    else:
        print(output, end='')


if __name__ == '__main__':
    main()
