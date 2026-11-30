"""Restore the authored quick-duty task to both native client table formats."""
import hashlib
import json
from zipfile import ZipFile

from .core import BuildError, ROOT, read_json


JSON_TABLES = 'private/data/bh3-server19-metadata/_exceloutputasset/'
TSV_TABLES = 'private/data/bh3-server19-resources/data/_exceloutput/'


def authored_rows():
    rules = read_json(ROOT / 'rules/daily-missions.json')['rules']
    return {
        'missiondata': ('id', [rules['NEW_MISSION']]),
        'rewarddata': ('RewardID', [rules['NEW_REWARD']]),
        'textmap': ('ID', rules['TEXT_ENTRIES']),
    }


def add_json_rows(payload, key, expected):
    rows = json.loads(payload)
    missing = []
    for row in expected:
        matches = [current for current in rows if current[key] == row[key]]
        if not matches:
            missing.append(row)
        elif matches != [row]:
            raise BuildError(f'Unexpected quick-duty JSON row {row[key]}')
    if not missing:
        return payload
    encoded = json.dumps(missing, ensure_ascii=False, separators=(',', ':')).encode('utf-8')[1:-1]
    end = payload.rfind(b']')
    return payload[:end] + (b',' if rows else b'') + encoded + payload[end:]


def tsv_cell(value):
    if isinstance(value, list):
        return ','.join(map(str, value))
    if isinstance(value, bool):
        return str(int(value))
    return str(value)


def add_tsv_rows(payload, key, expected):
    lines = payload.splitlines()
    headers = lines[0].decode('utf-8-sig').split('\t')
    if headers[0] != key:
        raise BuildError(f'Unexpected quick-duty TSV key {headers[0]}')
    ending = b'\r\n' if b'\r\n' in payload else b'\n'
    extra = {'GameVersionBegin': '1.4', 'EffectRegionList': 'all'}
    additions = []
    for row in expected:
        values = {**extra, **row}
        if 'IsNeedDisplay' in values:
            values['IsNeedDIsplay'] = values.pop('IsNeedDisplay')
            values['IsDelete'] = 0
        if values.keys() - set(headers):
            raise BuildError(f'Quick-duty TSV columns missing for {row[key]}')
        line = '\t'.join(tsv_cell(values.get(column, '')) for column in headers).encode('utf-8')
        identity = str(row[key]).encode('utf-8')
        matches = [current for current in lines[1:] if current.partition(b'\t')[0] == identity]
        if not matches:
            additions.append(line)
        elif matches != [line]:
            raise BuildError(f'Unexpected quick-duty TSV row {row[key]}')
    if not additions:
        return payload
    separator = b'' if payload.endswith(b'\n') else ending
    return payload + separator + ending.join(additions) + ending


def tables():
    for table, (key, rows) in authored_rows().items():
        yield JSON_TABLES + table, add_json_rows, key, rows
        yield TSV_TABLES + table, add_tsv_rows, key, rows


def changes(read):
    updates = {}
    for path, repair, key, rows in tables():
        before = read(path)
        after = repair(before, key, rows)
        if before != after:
            updates[path] = after
    return updates


def apply(resource_root):
    updates = changes(lambda path: (resource_root / path).read_bytes())
    for path, payload in updates.items():
        (resource_root / path).write_bytes(payload)
    return sorted(updates)


def verify_apk(apk):
    with ZipFile(apk) as package:
        manifest = package.read('assets/client-resources.json')
        records = {row['path']: row for row in json.loads(manifest)['entries']}
        with package.open('assets/client-resources.zip') as stream, ZipFile(stream) as resources:
            for path, repair, key, rows in tables():
                payload = resources.read(path)
                record = records[path]
                if (repair(payload, key, rows) != payload or record['pack'] != 'main'
                        or record['size'] != len(payload)
                        or record['sha256'] != hashlib.sha256(payload).hexdigest()):
                    raise BuildError('Signed APK is missing verified quick-duty data: ' + path)
        with package.open('assets/runtime.zip') as stream, ZipFile(stream) as runtime:
            capabilities = json.loads(runtime.read('build-capabilities.json'))
        if capabilities['resource_manifest_sha256'] != hashlib.sha256(manifest).hexdigest():
            raise BuildError('Signed APK runtime does not recognize the quick-duty resource manifest')
        return len(list(tables()))

