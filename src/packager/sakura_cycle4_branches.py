"""Restore Sakura Samsara Cycle 4 StoryType=2 post-411 branch quests."""
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

from .core import ROOT, BuildError, read_json, write_json

BRANCH_STORY_IDS = tuple(
    list(range(101001, 101008))
    + list(range(102001, 102008))
    + list(range(103001, 103008))
)
BRANCH_REWARD_IDS = tuple(range(950451, 950458))
PROP_RESOURCE_ALIASES = (
    (
        'entities/propobject/npc/standalone_npc_bronya/npc_bronya',
        'entities/propobject/npc/standalone_npc_kallen/npc_branya',
    ),
)
MARKER = b'level.CheckBranchMissionState_Cycle4 = function ()'
DEFERRED_GUARD = (
    b'\n\t-- Type2 story support is deferred; keep data and progress unchanged.\n'
    b'\t-- Remove this explicit gate only after the matching server catalog is restored.\n'
    b'\tdo return end\n'
)
DEFERRED_GUARD_CRLF = DEFERRED_GUARD.replace(b'\n', b'\r\n')


def _parse_reward(row):
    items = []
    for index in range(1, 6):
        iid = row.get(f'RewardItem{index}ID', 0)
        num = row.get(f'RewardItem{index}Num', 0)
        lv = row.get(f'RewardItem{index}Level', 0)
        if iid and num:
            items.append({'id': iid, 'level': lv, 'num': num})
    return {
        'exp': row.get('RewardExp', 0),
        'scoin': row.get('RewardSCoin', 0),
        'hcoin': row.get('RewardHCoin', 0),
        'stamina': row.get('RewardStamina', 0),
        'skill_point': row.get('RewardSkillPoint', 0),
        'friends_point': row.get('RewardFriendPoint', 0),
        'duty_point': row.get('RewardDutyPoint', 0),
        'item_list': items,
    }


def unblock_lua(raw):
    """Remove the explicit Cycle 4 deferred branch guard while keeping idempotence."""
    if raw.count(MARKER) != 1:
        raise BuildError('Expected single CheckBranchMissionState_Cycle4 declaration')
    result = raw
    for guard in (DEFERRED_GUARD, DEFERRED_GUARD_CRLF):
        if MARKER + guard in result:
            if result.count(MARKER + guard) != 1:
                raise BuildError('Unexpected duplicate Cycle 4 deferred guard')
            result = result.replace(MARKER + guard, MARKER, 1)
    if DEFERRED_GUARD in result or DEFERRED_GUARD_CRLF in result or b'Type2 story support is deferred' in result:
        raise BuildError('Failed to clear Cycle 4 deferred branch guard')
    return result


def _sync_runtime_modules(runtime_dir):
    for name in ('server19_openworld.py', 'server19_editor_progress.py'):
        src = ROOT / name
        if not src.is_file():
            raise BuildError(f'Missing runtime source: {name}')
        shutil.copyfile(src, runtime_dir / name)


def _validate_catalog(runtime_dir, catalog_path):
    try:
        subprocess.run(
            [
                sys.executable,
                '-c',
                'import sys, server19_openworld as ow; ow.configure(sys.argv[1])',
                str(catalog_path),
            ],
            cwd=str(runtime_dir),
            check=True,
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or str(exc)).strip()
        raise BuildError(f'Cycle 4 branch catalog validation failed: {detail}') from exc


def apply(client24, work):
    """Unblock Cycle 4 Type 2 Lua hooks, restore 21 mission scripts, and update catalog."""
    import server19_resources as resources

    work_path = Path(work)
    openworld_dir = work_path / 'resources/private/data/bh3-server19-resources/lua/levels/openworld'
    for name in ('levelopenworld_sakura.lua', 'levelopenworld_sakura_castle_outside.lua'):
        path = openworld_dir / name
        if not path.is_file():
            raise BuildError(f'Missing openworld script: {name}')
        path.write_bytes(unblock_lua(path.read_bytes()))

    mapping = {row['path']: row for row in resources.resource_map(client24)}
    owmission_dir = work_path / 'resources/private/data/bh3-server19-resources/lua/levels/owmission'
    owmission_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(client24) as package:
        for story_id in BRANCH_STORY_IDS:
            rel = f'lua/levels/owmission/{story_id}.lua'
            if rel not in mapping:
                raise BuildError(f'Missing branch mission script in client24: {rel}')
            _, raw = resources.object_bytes(package, mapping[rel])
            _, script = resources.text_asset(raw)
            if not script:
                raise BuildError(f'Empty branch mission script in client24: {rel}')
            (owmission_dir / f'{story_id}.lua').write_bytes(script)

    tables_dir = work_path / 'client-tables'
    story_rows = {row['StoryID']: row for row in read_json(tables_dir / 'openworldstorydata')}
    reward_rows = {row['RewardID']: row for row in read_json(tables_dir / 'rewarddata')}
    catalog_path = work_path / 'runtime/server19-run/sakura-cycle4-20261026/candidate-v1/catalog.json'
    catalog = read_json(catalog_path)

    existing_ids = {row['StoryID'] for row in catalog['stories']}
    for story_id in BRANCH_STORY_IDS:
        row = story_rows.get(story_id)
        if row is None:
            raise BuildError(f'Missing branch story row in openworldstorydata: {story_id}')
        if story_id not in existing_ids:
            catalog['stories'].append(row)
            existing_ids.add(story_id)

    for reward_id in BRANCH_REWARD_IDS:
        row = reward_rows.get(reward_id)
        if row is None:
            raise BuildError(f'Missing branch reward row in rewarddata: {reward_id}')
        catalog['rewards'][str(reward_id)] = _parse_reward(row)

    write_json(catalog_path, catalog)
    runtime_dir = work_path / 'runtime'
    _sync_runtime_modules(runtime_dir)
    _validate_catalog(runtime_dir, catalog_path)
    return {
        'unblocked_lua': 2,
        'extracted_owmission': len(BRANCH_STORY_IDS),
        'branch_stories': len(BRANCH_STORY_IDS),
        'branch_rewards': len(BRANCH_REWARD_IDS),
    }


def apply_unity_prop_aliases(client19_apk, unity_overrides):
    """Alias 2.4 Sakura branch NPC prefab paths to existing 1.9 ResourceManager entries."""
    import hashlib
    import UnityPy

    overrides = Path(unity_overrides)
    overrides.mkdir(parents=True, exist_ok=True)
    dest = overrides / 'globalgamemanagers'
    if dest.is_file():
        src_bytes = dest.read_bytes()
    else:
        with zipfile.ZipFile(client19_apk, 'r') as z19:
            src_bytes = z19.read('assets/bin/Data/globalgamemanagers')

    env = UnityPy.load(src_bytes)
    manager = next((o for o in env.objects if o.type.name == 'ResourceManager'), None)
    if manager is None:
        raise BuildError('Missing ResourceManager in globalgamemanagers')
    tree = manager.read_typetree()
    container = list(tree['m_Container'])
    by_key = {key: value for key, value in container}
    added = []
    already = []
    for target_key, source_key in PROP_RESOURCE_ALIASES:
        if target_key in by_key:
            already.append(target_key)
            continue
        if source_key not in by_key:
            raise BuildError(f'Missing 1.9 ResourceManager source {source_key!r} for {target_key!r}')
        pptr = dict(by_key[source_key])
        container.append((target_key, pptr))
        by_key[target_key] = pptr
        added.append(target_key)
    if added:
        container.sort(key=lambda pair: pair[0])
        tree['m_Container'] = container
        manager.save_typetree(tree)
        saved = env.file.save()
        dest.write_bytes(saved)
    else:
        saved = src_bytes
    return {
        'added': added,
        'already_present': already,
        'count': len(container),
        'sha256': hashlib.sha256(saved).hexdigest(),
    }
