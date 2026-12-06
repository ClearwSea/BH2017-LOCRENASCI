"""Generate server data, client tables and capability records from raw inputs."""
import ast
import hashlib
import json
from pathlib import Path
import shutil
import zipfile
from .core import ROOT, BuildError, read_json, write_json, digest
from .json_recipes import render, sources

READY = {
    'chapter1': '.local-baseline/server19-dev/chapter1-remaining-ready/runtime-ready.json',
    'story': '.local-baseline/server19-dev/story-all-20261015/runtime-ready.json',
    'equipment': '.local-baseline/server19-dev/cultivation-full-equipment-ready/runtime-ready.json',
    'extra_story': 'server19-run/kallen-20261025/all-open-delivery/runtime-ready.json',
}

_COMBO_RESIST_ROOTS = {
    'Mei_DH_ComboClearResist': 'ba836b53ceb8a26d68a7cc0720fd2a1099d65bcaccfb5f6e71cc8fdeee81561e',
    'Sakura_GW_ComboClearResist': 'bc2e7cace2c9a0dcd14845be0d47e5d747b302d5bef99e9b46740654d5ca53e0',
}
_COMBO_RESIST_STRINGMAP_SHA = '87020a6c2c09f42f1509fb260e01c4983604ca4f5524d6af69e1b6414dc861d7'


def resource_capabilities(native, resource_manifest):
    from .material_training import adapt_ability_data
    from .memorial_arena import AFTER_SHA256 as memorial_arena_native

    with Path(native).open('rb') as stream:
        elf = stream.read(20)
    if elf[:4] != b'\x7fELF' or elf[4:6] != b'\x01\x01' or elf[18:20] != b'\x28\x00':
        return []

    entries = {row['path']: row for row in read_json(resource_manifest)['entries']}
    base = 'private/data/bh3-server19-baked/_baked/'
    try:
        with zipfile.ZipFile(Path(resource_manifest).with_name('client-resources.zip')) as packed:
            payloads = []
            for name in ('stringmap.txt', 'bakedabilitydata'):
                path = base + name
                entry = entries[path]
                raw = packed.read(path)
                if entry['pack'] != 'main' or len(raw) != entry['size'] or hashlib.sha256(raw).hexdigest() != entry['sha256']:
                    return []
                payloads.append(raw)
        stringmap, abilities = payloads
        # The reviewed stigmata build preserves the two existing consumers
        # and binds their unchanged data through the new artifact fingerprints.
        triplet = (digest(Path(native)), hashlib.sha256(stringmap).hexdigest(),
                   hashlib.sha256(abilities).hexdigest())
        if triplet in (
            (memorial_arena_native,
             '898a5e43dbd685594456a7eacad4c96fe4c1a181fc5d9c873007434ca10b0521',
             '13aa731370edf58f934c91f36632adcae77ebf2d58b2864d0d9af5b656ac055c'),
            ('5eae22d032e51af62f1f365fe1e67abba0a50058edf17eae3be555c194ff1d62',
             'e0b5016153ff0c2d19cd787f739dbff4989bd1eb2079f276430dab327c57da84',
             'c13373e86e2cef402b33968645724a701f6b25493eb103fdbc2030fd57e04077'),
            ('5eae22d032e51af62f1f365fe1e67abba0a50058edf17eae3be555c194ff1d62',
             'e0b5016153ff0c2d19cd787f739dbff4989bd1eb2079f276430dab327c57da84',
             '19ba50492c96cd6b031506cc982fb35333a0d0e2b870558610764e16e3cb1291'),
            ('ac426d0216e8031e8afecfa13ce1ac3395d1d7c56bae640ebf529b8a9347c016',
             '898a5e43dbd685594456a7eacad4c96fe4c1a181fc5d9c873007434ca10b0521',
             'ff2431cb0cdde403bd2c530d6e72e5ec0101e9fc0c312627c1787096f2afd96b'),
            (memorial_arena_native,
             '898a5e43dbd685594456a7eacad4c96fe4c1a181fc5d9c873007434ca10b0521',
             'ff2431cb0cdde403bd2c530d6e72e5ec0101e9fc0c312627c1787096f2afd96b'),
        ):
            return ['avatar_combo_resist_v1', 'avatar_ordinary_shield_predicate_v1']
        # The reviewed map also binds the string references inside the two roots.
        if hashlib.sha256(stringmap).hexdigest() != _COMBO_RESIST_STRINGMAP_SHA:
            return []
        fingerprints = {name: (sha, sha, ()) for name, sha in _COMBO_RESIST_ROOTS.items()}
        adapt_ability_data(abilities, stringmap, fingerprints)
    except (KeyError, OSError, BuildError, zipfile.BadZipFile):
        return []
    return ['avatar_combo_resist_v1']


def copy_sources(output):
    shutil.copyfile(ROOT / 'rules/virtual-friend-profiles.json',
                    output / 'server19_virtual_friend_profiles.json')
    manifest = read_json(ROOT / 'SOURCE-MANIFEST.json')
    names = {r['path'] for r in manifest['files'] if r['role'] == 'runtime'}
    names.update(('server19_portable.py', 'server19_build_capabilities.py', 'server19_save_compat.py',
                  'server19_editor_store.py', 'server19_editor_captain.py',
                  'server19_editor_inventory.py', 'server19_editor_progress.py',
                  'server19_editor_cabin.py', 'server19_editor_templates.py',
                  'server19_editor_material_presets.py', 'server19_gm.py',
                  'server19_stigmata_affix.py', 'server19_stigmata_title.py'))
    pending = list(names)
    while pending:
        name = pending.pop()
        for node in ast.walk(ast.parse((ROOT / name).read_text(encoding='utf-8-sig'))):
            modules = [a.name.split('.')[0] for a in node.names] if isinstance(node, ast.Import) else \
                [node.module.split('.')[0]] if isinstance(node, ast.ImportFrom) and node.module else []
            for module in modules:
                relative = module + '.py'
                if (ROOT / relative).is_file() and relative not in names:
                    names.add(relative)
                    pending.append(relative)
    for name in names:
        shutil.copyfile(ROOT / name, output / name)
    for name in ('server19_gacha_policy.json', 'server19_repeat_drop_policy.json', 'server19_befall_drop_policy.json', 'server19_shop_config.json',
                 'data/endless-climate-calibration.json', 'server19_affix_policy.json'):
        path = output / name
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, path)
    return names


def prepare(client24, data_work, output, client_tables, client19):
    from server19_metadata_export import native_json
    output.mkdir(parents=True, exist_ok=False)
    client_tables.mkdir(parents=True, exist_ok=False)
    effective = data_work / 'generated/effective-tables'
    data = sources(data_work, effective, client24)
    recipes = read_json(ROOT / 'rules/generated-data-recipes.json')
    from .story_difficulties import adapt as adapt_difficulties
    for name, recipe in recipes['runtime'].items():
        value = render(recipe, data)
        if name.endswith('/stagedata_main'):
            adapt_difficulties(value)
        write_json(output / name, value)
    default = output / '.local-baseline/server19-dev/metadata-cg-icons-corrected/_exceloutputasset'
    shutil.copytree(effective, default)
    from .story_difficulties import adapt as adapt_difficulties
    story_rows = read_json(default / 'stagedata_main')
    adapt_difficulties(story_rows)
    write_json(default / 'stagedata_main', story_rows)
    # Paths retained by the business modules are generated destinations, never inputs.
    overrides = output / '.local-baseline/server19-dev/chapter1-unified-ready/v1/_exceloutputasset'
    overrides.mkdir(parents=True, exist_ok=True)
    for name in ('materialdata', 'avatarfragmentdata', 'constvaluesclient', 'textmap'):
        shutil.copyfile(effective / name, overrides / name)
    cabin = output / '.local-baseline/server19-dev/sony-arm-supply/v1/bh3-server19-metadata/_exceloutputasset/cabinleveldata'
    cabin.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(effective / 'cabinleveldata', cabin)
    stigmata = output / 'server19-run/sakura-20261025/candidate-v1/_exceloutputasset/stigmatadata'
    stigmata.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(effective / 'stigmatadata', stigmata)
    from .recommendations import adapt
    encoded_tables = {name: native_json(render(recipe, data))[0]
                      for name, recipe in recipes['client_tables'].items()}
    (default / 'avatarsubskilldata').write_text(encoded_tables['avatarsubskilldata'] + '\n', encoding='utf-8')
    # native_json removes source array-length markers. Validate the actual
    # client representation rather than treating those counts as references.
    rendered = {name: json.loads(encoded) for name, encoded in encoded_tables.items()}
    # Historical projection recipes also contain text overrides. Apply the
    # explicit costume presentation edits to every generated consumer.
    presentation = read_json(ROOT / 'rules/table-adaptations.json')
    # Retained shop items share the same presentation and retirement rules in
    # native client tables and every historical runtime consumer.
    for table in ('materialdata', 'materialdeletedata', 'stigmatapositiondata'):
        spec = presentation['edits'].get(table, {})
        key = spec.get('key', 'ID')
        removed = set(spec.get('remove_ids', []))
        def update_shop_rows(rows):
            by_id = {row[key]: row for row in rows}
            for edit in spec.get('rows', []):
                by_id[edit['id']].update(edit['set'])
            return [row for row in rows if row[key] not in removed]
        rendered[table] = update_shop_rows(rendered[table])
        encoded_tables[table] = json.dumps(rendered[table], ensure_ascii=False, separators=(',', ':'))
        for path in output.rglob(table):
            write_json(path, update_shop_rows(read_json(path)))
    dresses = {row['dressID']: row for row in read_json(effective / 'dressdata')}
    for edit in presentation['edits'].get('dressdata', {}).get('rows', []):
        target = next(row for row in rendered['dressdata'] if row['dressID'] == edit['id'])
        for field in edit['set']:
            target[field] = dresses[edit['id']][field]
    encoded_tables['dressdata'] = json.dumps(rendered['dressdata'], ensure_ascii=False, separators=(',', ':'))
    effective_text = {row['ID']: row['Text'] for row in read_json(effective / 'textmap')}
    names = {key: effective_text[key] for key in presentation['text_edits'] if key in effective_text}
    by_text_id = {row['ID']: row for row in rendered['textmap']}
    for key, value in names.items():
        if key in by_text_id:
            by_text_id[key]['Text'] = value
        else:
            rendered['textmap'].append({'ID': key, 'Text': value})
    for path in output.rglob('textmap'):
        rows = read_json(path)
        path_by_id = {row['ID']: row for row in rows}
        for key, value in names.items():
            if key in path_by_id:
                path_by_id[key]['Text'] = value
            else:
                rows.append({'ID': key, 'Text': value})
        if names:
            write_json(path, rows)
    # Source recipes retain historical row selections. Overlay the restored
    # Befall dependencies into the client projection as well as server tables.
    befall = set(range(1601, 1672, 10))
    import server19_material_training as training
    activities = befall | set(training.ACTIVITY_IDS)
    restored_activities = json.loads(native_json(read_json(effective / 'weekdayactivity'))[0])
    level_ids = {sid for row in restored_activities if row['weekDayActivityID'] in activities
                 for sid in row['levelIDList']}
    scopes = {'weekdayactivity': ('weekDayActivityID', activities),
              'stagedata_main': ('levelId', level_ids),
              'tutorialstepdata': ('id', {10731}),
              'rewarddata': ('RewardID', set(range(200048, 200054))),
              'stageresetcostdata': ('times', None)}
    for table, (key, identities) in scopes.items():
        restored = json.loads(native_json(read_json(effective / table))[0])
        if identities is None:
            rendered[table] = restored
        else:
            additions = [row for row in restored if row[key] in identities]
            if {row[key] for row in additions} != identities:
                raise ValueError('Missing restored client dependencies: ' + table)
            by_id = {row[key]: row for row in rendered[table]}
            by_id.update({row[key]: row for row in additions})
            rendered[table] = list(by_id.values())
        encoded_tables[table] = json.dumps(rendered[table], ensure_ascii=False, separators=(',', ':'))
    # The retained themed covers exist in the 1.9 resource index under an
    # extra Event directory. Correct only these client-facing paths after the
    # historical recipe and restored-activity overlay have both been applied.
    import server19_resources as native_resources
    from .weekday_covers import adapt as adapt_weekday_covers
    adapt_weekday_covers(rendered['weekdayactivity'],
                         (row['path'] for row in native_resources.resource_map(client19)))
    encoded_tables['weekdayactivity'] = json.dumps(rendered['weekdayactivity'], ensure_ascii=False,
                                                   separators=(',', ':'))
    from .exboss_resources import adapt as adapt_exboss_resources
    adapt_exboss_resources(rendered['exbossmonsterdata'],
                           (row['path'] for row in native_resources.resource_map(client19)))
    encoded_tables['exbossmonsterdata'] = json.dumps(rendered['exbossmonsterdata'], ensure_ascii=False,
                                                    separators=(',', ':'))
    adapt_difficulties(rendered['stagedata_main'])
    from .material_training import adapt_redpacket_record_type
    adapt_redpacket_record_type(rendered['stagedata_main'])
    encoded_tables['stagedata_main'] = json.dumps(rendered['stagedata_main'], ensure_ascii=False,
                                                separators=(',', ':'))
    adapt(rendered, read_json(ROOT / 'rules/recommendation-compatibility.json'))
    from .equipment_metadata import complete
    complete(rendered, json.loads(native_json(data['unfiltered/equipmentskilldata'])[0]),
             data['source/textmap_rows'])
    encoded_tables['equipmentskilldata'] = json.dumps(rendered['equipmentskilldata'], ensure_ascii=False,
                                                     separators=(',', ':'))
    from .core import normalize_textmap_rows
    rendered['textmap'] = normalize_textmap_rows(rendered['textmap'])
    encoded_tables['textmap'] = json.dumps(rendered['textmap'], ensure_ascii=False, separators=(',', ':'))
    encoded_tables['newbieequipadv'] = json.dumps(rendered['newbieequipadv'], ensure_ascii=False,
                                                 separators=(',', ':'))
    # Historical recipes can reintroduce later-version acquisition links.
    # Use the actual client stage set for both native and runtime consumers.
    from .item_navigation import adapt as adapt_navigation, restore_text as restore_navigation_text, TABLES as navigation_tables
    from .item_navigation import destination_catalog, reconcile
    destinations = destination_catalog(rendered, output, ROOT)
    navigation = adapt_navigation(rendered)
    navigation['destinations'] = reconcile(rendered, destinations)
    navigation_labels = {r['ID']: r for r in navigation['destinations']['labels']}
    runtime_navigation = {table: [] for table in navigation_tables}
    for table in navigation_tables:
        if table not in rendered:
            continue
        encoded_tables[table] = json.dumps(rendered[table], ensure_ascii=False, separators=(',', ':'))
        for path in output.rglob(table):
            rows = read_json(path)
            adapt_navigation({'stagedata_main': rendered['stagedata_main'], table: rows})
            result = reconcile({table: rows}, destinations)
            navigation_labels.update({r['ID']: r for r in result['labels']})
            runtime_navigation[table].extend(rows)
            write_json(path, rows)
    source_text = data['source/textmap_rows'] + list(navigation_labels.values())
    navigation['restored_text_ids'] = restore_navigation_text(rendered, source_text)
    from .core import normalize_textmap_rows
    rendered['textmap'] = normalize_textmap_rows(rendered['textmap'])
    encoded_tables['textmap'] = json.dumps(rendered['textmap'], ensure_ascii=False, separators=(',', ':'))
    for path in output.rglob('textmap'):
        rows = read_json(path)
        restore_navigation_text({**runtime_navigation, 'textmap': rows}, source_text)
        write_json(path, rows)
    for name, encoded in encoded_tables.items():
        (client_tables / name).write_text(encoded + '\n', encoding='utf-8')
    shutil.copyfile(effective / 'avatarskilldata.chars', client_tables / 'avatarskilldata.chars')
    shutil.copyfile(data_work / 'generated/protocol/server19_protocol_schema.json', output / 'server19_protocol_schema.json')
    names = copy_sources(output)
    return {'runtime_modules': len(names), 'client_tables': len(recipes['client_tables']) + 1,
            'item_navigation': navigation}


def finish(output, native, resource_manifest, archive):
    import server19_build_capabilities as capabilities
    records = {}
    native_caps = set()
    for scope, name in READY.items():
        path = output / name
        ready = read_json(path)
        ready['build_proof'] = 'packaged-artifacts-v1'
        if 'table_sha256' in ready:
            ready['table_sha256'] = {n: digest(path.parent / n) for n in ready['table_sha256']}
        if scope == 'equipment':
            ready['matrix_sha256'] = digest(path.parent / 'matrix.json')
        if scope == 'story':
            table = read_json(output / '.local-baseline/server19-dev/metadata-cg-icons-corrected/_exceloutputasset/stagedata_main')
            ids = set(ready['ready_stage_ids'])
            ready['source_rows_sha256'] = capabilities.canonical_sha([r for r in table if r['levelId'] in ids])
        native_caps.update(ready.get('required_native_capabilities', []))
        write_json(path, ready)
        records[scope] = capabilities.canonical_sha(ready)
    write_json(output / 'build-capabilities.json', {'schema': 1, 'evidence_kind': 'packaged-artifacts',
        'source_mode': 'original-inputs', 'human_gameplay_verified': False,
        'native_sha256': digest(native), 'resource_manifest_sha256': digest(resource_manifest),
        'native_capabilities': sorted(native_caps),
        'resource_capabilities': resource_capabilities(native, resource_manifest), 'records': records})
    files = [{'path': p.relative_to(output).as_posix(), 'size': p.stat().st_size, 'sha256': digest(p)}
             for p in sorted(output.rglob('*'))
             if p.is_file() and p.name != 'portable-manifest.json' and '__pycache__' not in p.parts]
    write_json(output / 'portable-manifest.json', {'schema': 1, 'files': files,
        'contains_save': False, 'source_mode': 'original-inputs'})
    with zipfile.ZipFile(archive, 'x', zipfile.ZIP_DEFLATED, compresslevel=6) as package:
        for p in sorted(output.rglob('*')):
            if p.is_file():
                package.write(p, p.relative_to(output).as_posix())
    return len(files)
