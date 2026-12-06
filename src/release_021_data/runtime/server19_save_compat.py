"""Pure, conservative transformations for recognised legacy account states.

This module does not read or write files. Callers must validate and commit a
candidate transactionally; a recognised shape is not a full account audit.
"""
from copy import deepcopy
import math
from datetime import datetime, timedelta, timezone
import time
import hashlib
import json
import os
from pathlib import Path
import tempfile

ROTATION = ((1001, 201, 3001), (4001, 501, 601), (701, 8001, 9001))
EPOCH = 1794772800
WEEK = 7 * 86400
EXBOSS = 'exboss-empty-v1'
ENDLESS_DEFAULTS = {'active': None, 'hp': [], 'effects': [], 'hidden_until': 0,
                    'bot_penalties': {}, 'bombs': [], 'cooldowns': {}, 'wars': [],
                    'claimed_floors': [], 'last_end': None}
# Matches the explicitly audited identities in server19_avatar_fragments.
FRAGMENT_IDS = {10101:101, 10102:102, 10103:103, 10104:104, 10112:112,
                10201:201, 10202:202, 10203:203, 10204:204, 10211:211,
                10212:212, 10213:213, 10301:301, 10302:302, 10303:303,
                10304:304, 10311:311, 10312:312, 10401:401, 10402:402,
                10403:403, 10404:404, 10501:501, 10502:502, 10503:503, 10504:504}


def _period_begin(now):
    day = datetime.fromtimestamp(time.time() if now is None else now, timezone(timedelta(hours=8)))
    day = day.replace(hour=4, minute=0, second=0, microsecond=0)
    if day.timestamp() > (time.time() if now is None else now): day -= timedelta(days=1)
    while day.weekday() not in (0, 3): day -= timedelta(days=1)
    return int(day.timestamp())


def validate_inventory(account):
    """Validate present inventory identity and quantity fields without repairs."""
    if not isinstance(account, dict) or account.get('schema') != 1 or \
            type(account.get('uid')) is not int or account['uid'] <= 0 or \
            not isinstance(account.get('main'), dict):
        raise ValueError('Invalid account identity')
    for key in ('scoin', 'hcoin', 'stamina', 'skill_point', 'friends_point'):
        value = account['main'].get(key, 0)
        if type(value) is not int or value < 0:
            raise ValueError('Invalid currency: ' + key)
    for name, identity, quantity in (('avatar_list', 'avatar_id', 'fragment'),
                                      ('weapon_list', 'unique_id', None),
                                      ('stigmata_list', 'unique_id', None),
                                      ('material_list', None, 'num')):
        rows = account.get(name, [])
        if not isinstance(rows, list):
            raise ValueError('Invalid inventory: ' + name)
        seen = set()
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError('Invalid inventory row: ' + name)
            if identity:
                item = row.get(identity)
                if type(item) is not int or item <= 0 or item in seen:
                    raise ValueError('Invalid or duplicate identity: ' + name)
                seen.add(item)
            if quantity:
                amount = row.get(quantity, 0) if name == 'avatar_list' else row.get(quantity)
                if type(amount) is not int or amount < 0:
                    raise ValueError('Invalid quantity: ' + name)


def validate_account(account):
    """Check identities, quantities and recognised runtime container types."""
    validate_inventory(account)
    for key in ('stage_runtime', 'endless_runtime', 'exboss_runtime',
                'mission_runtime', 'act_reward_runtime', 'endless_climate'):
        if key in account and not isinstance(account[key], dict):
            raise ValueError('Invalid runtime: ' + key)
    if 'is_first_login' in account and type(account['is_first_login']) is not bool:
        raise ValueError('Invalid first-login state')
    for key, policy in (('mission_runtime', 'deployed24_scoped_story_manual_claim'),
                        ('act_reward_runtime', 'deployed24_scoped_act_star_rewards')):
        if key in account:
            runtime = account[key]
            if runtime.get('schema') != 1 or runtime.get('source_policy') != policy:
                raise ValueError('Unknown runtime policy: ' + key)
    def finite(value):
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError('Non-finite account value')
        if isinstance(value, dict):
            for v in value.values(): finite(v)
        elif isinstance(value, list):
            for v in value: finite(v)
    finite(account)


def inspect_account(account, now=None):
    """Read-only inspection of recognised legacy shapes; never alter the input."""
    validate_account(account)
    issues = list(detect(account))
    if 'is_first_login' not in account:
        progress = account.get('stage_list', [])
        if not isinstance(progress, list):
            raise ValueError('Invalid stage list')
        if not any(isinstance(row, dict) and row.get('is_done') is True for row in progress):
            raise ValueError('Cannot infer first-login state')
        issues.append('first-login-v1')
    has_venture_residue = False
    if 'venture_state' in account:
        old = account['venture_state']
        if not isinstance(old, dict):
            raise ValueError('Invalid old venture state')
        if isinstance(account.get('venture_offer_day'), str) and isinstance(account.get('venture_offer_ids'), list):
            has_venture_residue = True
    if 'endless_runtime' in account:
        state = account['endless_runtime']
        required = ('begin', 'end', 'group', 'progress', 'max_progress', 'progress_time', 'items')
        if any(key not in state for key in required) or not isinstance(state['items'], dict):
            raise ValueError('Invalid or incomplete Endless state')
        for key in required[:-1]:
            if type(state[key]) is not int or state[key] < 0:
                raise ValueError('Invalid Endless value: ' + key)
        if state['end'] <= state['begin'] or not 1 <= state['group'] <= 7 or state['progress'] > state['max_progress']:
            raise ValueError('Invalid Endless progress')
        missing = [key for key in ENDLESS_DEFAULTS if key not in state]
        if 'claimed_floors' in missing and state['max_progress']:
            raise ValueError('Cannot infer claimed Endless rewards')
        if missing:
            issues.append('endless-missing-fields-v1')
    if any(row.get('id') in FRAGMENT_IDS for row in account.get('material_list', [])):
        issues.append('fragment-stacks-v1')
    climate = account.get('endless_climate')
    if climate is not None:
        if climate.get('version') != 1 or type(climate.get('begin')) is not int:
            raise ValueError('Invalid Endless climate')
        if climate['begin'] > _period_begin(now): issues.append('climate-clock-rollback-v1')
    # Harmless unused venture_state alone should not trigger a startup prompt;
    # archive it only when another substantive migration is already running.
    if has_venture_residue and issues:
        issues.append('venture-residue-v1')
    return tuple(issues)


def migrate_account(account, now=None):
    """Produce a candidate in memory; unrecognised values remain errors."""
    issues = inspect_account(account, now)
    value, _ = migrate(account)
    if 'first-login-v1' in issues:
        value['is_first_login'] = False
    if 'endless-missing-fields-v1' in issues:
        state = value['endless_runtime']
        for key, default in ENDLESS_DEFAULTS.items():
            if key not in state: state[key] = deepcopy(default)
    if 'fragment-stacks-v1' in issues:
        avatars = {row['avatar_id']: row for row in value.get('avatar_list', [])}
        kept = []
        for row in value['material_list']:
            avatar_id = FRAGMENT_IDS.get(row.get('id'))
            if avatar_id is None:
                kept.append(row); continue
            if set(row) != {'id', 'num'} or avatar_id not in avatars:
                raise ValueError('Cannot safely migrate fragment stack')
            avatar = avatars[avatar_id]
            total = avatar.get('fragment', 0) + row['num']
            if total > 2999: raise ValueError('Fragment limit exceeded')
            avatar['fragment'] = total
        value['material_list'] = kept
    if 'climate-clock-rollback-v1' in issues:
        compat = value.setdefault('save_compat', {})
        if 'legacy_climate' in compat: raise ValueError('Climate archive already exists')
        compat['legacy_climate'] = value.pop('endless_climate')
        state = value.get('endless_runtime', {})
        state.pop('display_temperature', None)
        state.pop('climate_opponents', None)
    if 'venture-residue-v1' in issues:
        compat = value.setdefault('save_compat', {})
        if 'legacy_venture_state' in compat and compat['legacy_venture_state'] != value['venture_state']:
            raise ValueError('Conflicting legacy venture archive')
        compat['legacy_venture_state'] = value.pop('venture_state')
    if issues:
        compat = value.setdefault('save_compat', {})
        receipts = compat.setdefault('migrations', [])
        if not isinstance(receipts, list) or any(not isinstance(x, str) for x in receipts):
            raise ValueError('Invalid migration receipts')
        for issue in issues:
            if issue not in receipts: receipts.append(issue)
        compat['server_version'] = 'save-compat-v1'
    validate_account(value)
    return value, issues


def detect(account):
    if not isinstance(account, dict) or account.get('schema') != 1:
        raise ValueError('Unsupported account schema')
    if type(account.get('uid')) is not int or not isinstance(account.get('main'), dict):
        raise ValueError('Invalid account identity or main')
    compat = account.get('save_compat', {})
    if not isinstance(compat, dict):
        raise ValueError('Invalid compatibility metadata')
    state = account.get('exboss_runtime')
    if state is None:
        return ()
    if not isinstance(state, dict):
        raise ValueError('Invalid ExBoss state')
    if state.get('bosses') != {}:
        return ()
    required = {'begin', 'end', 'active', 'enter_times', 'claimed', 'bosses',
                'locks', 'attempts', 'pending', 'rank_config'}
    if set(state) != required or type(state['begin']) is not int or \
            state['begin'] < EPOCH or (state['begin'] - EPOCH) % WEEK or \
            state['end'] != state['begin'] + WEEK or state['active'] is not None or \
            type(state['enter_times']) is not int or state['enter_times'] != 0 or \
            state['claimed'] != [] or state['locks'] != {} or state['attempts'] != [] or \
            state['pending'] != [] or state['rank_config'] is not None:
        raise ValueError('Unrecognised or nonempty legacy ExBoss state')
    level = account['main'].get('level')
    if type(level) is not int or not 1 <= level <= 80:
        raise ValueError('Invalid account level')
    return (EXBOSS,)


def migrate(account):
    """Return a new account and migration IDs; never mutate the input."""
    issues = detect(account)
    value = deepcopy(account)
    if EXBOSS in issues:
        old = value['exboss_runtime']
        begin = old['begin']
        roots = ROTATION[((begin - EPOCH) // WEEK) % len(ROTATION)]
        level = value['main']['level']
        value['exboss_runtime'] = {
            'begin': begin, 'end': old['end'], 'day': begin, 'enter_times': 0,
            'rank_id': 103 if level >= 70 else 102 if level >= 56 else 101,
            'score_time': begin, 'active': None, 'last_end': None,
            'score_rewards': [], 'root_order': list(roots),
            'bosses': {str(root): {'boss_id': root, 'score': 0, 'score_time': 0,
                                   'avatars': [], 'weapons': [], 'stigmata': []}
                       for root in roots}}
        compat = value.setdefault('save_compat', {})
        receipts = compat.setdefault('migrations', [])
        if not isinstance(receipts, list) or any(not isinstance(x, str) for x in receipts):
            raise ValueError('Invalid migration receipts')
        archive = compat.setdefault('legacy_exboss', deepcopy(old))
        if archive != old:
            raise ValueError('Conflicting legacy ExBoss archive')
        if EXBOSS not in receipts:
            receipts.append(EXBOSS)
        compat['server_version'] = 'save-compat-v1'
    return value, issues


def migrate_file(account_path, *, backup_dir=None, now=None, event_log_path=None):
    """Migrate a stopped server's account using same-directory atomic replacement.

    The caller must hold the account transaction lock. If logging fails after
    replacement, restore the verified original using a second atomic replace.
    """
    path = Path(account_path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('Account must be an existing ordinary file')
    original = path.read_bytes()
    account = json.loads(original)
    candidate, issues = migrate_account(account, now)
    validate_account(candidate)
    if not issues:
        return {'changed': False, 'migrations': []}
    digest = lambda raw: hashlib.sha256(raw).hexdigest()
    encoded = (json.dumps(candidate, ensure_ascii=False, allow_nan=False, indent=2) + '\n').encode('utf-8')
    if backup_dir is not None:
        backup = Path(backup_dir) / 'account.json'
        backup.parent.mkdir(parents=True, exist_ok=True)
        with backup.open('xb') as out:
            out.write(original); out.flush(); os.fsync(out.fileno())
        if digest(backup.read_bytes()) != digest(original):
            raise OSError('Account backup verification failed')
    temporary = []
    def stage(raw):
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.save-compat-', delete=False) as out:
            name = Path(out.name); temporary.append(name)
            out.write(raw); out.flush(); os.fsync(out.fileno())
        if digest(name.read_bytes()) != digest(raw): raise OSError('Temporary account verification failed')
        return name
    try:
        proposed, rollback = stage(encoded), stage(original)
        if path.read_bytes() != original:
            raise ValueError('Account changed during migration')
        os.replace(proposed, path)
        temporary.remove(proposed)
        try:
            if event_log_path is not None:
                event = {'event': 'save_compat_migrated', 'time': time.time(),
                         'uid': account['uid'], 'migrations': list(issues),
                         'before_sha256': digest(original), 'after_sha256': digest(encoded)}
                with Path(event_log_path).open('a', encoding='utf-8') as out:
                    out.write(json.dumps(event, ensure_ascii=False) + '\n')
                    out.flush(); os.fsync(out.fileno())
        except BaseException:
            os.replace(rollback, path)
            temporary.remove(rollback)
            raise
        return {'changed': True, 'migrations': list(issues)}
    finally:
        for item in temporary:
            item.unlink(missing_ok=True)
