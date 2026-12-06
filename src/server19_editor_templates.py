"""Create standalone local save templates from the deployed runtime tables.

The caller supplies the local account UID explicitly; no existing save or
private template file is read. Generation has no side effects or game I/O.
"""
from collections import defaultdict
from copy import deepcopy

import server19_editor_inventory as inventory
import server19_editor_progress as progress
from server19_player_progression import expected_equipment_size_limit


# UI adv.superior item IDs from prototype-data.json and story-data.json.
# Each row is weapon, top, middle, bottom. Runtime tables supply evolution.
_SUPERIOR_LOADOUTS = {
    101: (20538, 30034, 30087, 30210),
    102: (20033, 30034, 30087, 30140),
    103: (20037, 30560, 30564, 30140),
    104: (20025, 30461, 30465, 30568),
    112: (20538, 30509, 30512, 30515),
    201: (20238, 30735, 30099, 30210),
    202: (20069, 30801, 30327, 30821),
    203: (20065, 30019, 30072, 30125),
    204: (20073, 30042, 30243, 30140),
    211: (20426, 30735, 30099, 30743),
    212: (20410, 30473, 30477, 30481),
    213: (20574, 30771, 30255, 30779),
    301: (20364, 30038, 30087, 30307),
    302: (20364, 30050, 30374, 30367),
    303: (20105, 30311, 30327, 30331),
    304: (20364, 30392, 30327, 30400),
    311: (20113, 30028, 30081, 30137),
    312: (20510, 30653, 30327, 30661),
    401: (20133, 30311, 30327, 30331),
    402: (20487, 30687, 30327, 30210),
    403: (20418, 30038, 30091, 30144),
    404: (20153, 30323, 30095, 30247),
    501: (20460, 30687, 30552, 30695),
    502: (20464, 30629, 30172, 30175),
    503: (20454, 30771, 30255, 30779),
    504: (20479, 30747, 30751, 30755),
    # Guardrail: Fuka only has starter gauntlet animations wired (20611 -> 20613).
    601: (20611, 30771, 30775, 30779),
}


def _max_skills(account, catalog, avatars):
    subskills = defaultdict(list)
    for row in catalog.get('avatarsubskilldata', ()):
        subskills[row['skillId']].append(row)
    for avatar in avatars:
        identity = avatar['avatarID']
        for skill in avatar.get('skillList', ()):
            for sub in subskills[skill]:
                # Set each form from its own table, including awakened forms.
                inventory._set_skill(account, catalog, identity, skill,
                                     sub['avatarSubSkillId'], sub['maxLv'])


def _equip_superior(account, catalog):
    gear = {
        kind: {row['ID']: row for row in catalog.get(table, ())}
        for kind, table in (('weapon', 'weapondata'), ('stigmata', 'stigmatadata'))
    }
    levels = {row['level'] for row in catalog.get('equipmentleveldata', ())}
    for avatar in account['avatar_list']:
        loadout = _SUPERIOR_LOADOUTS.get(avatar['avatar_id'])
        if not loadout:
            continue
        planned = []
        try:
            for slot, root in enumerate(loadout, 1):
                kind = 'weapon' if slot == 1 else 'stigmata'
                identity, level = inventory.final_equipment_form(root, gear[kind].__getitem__)
                planned.append((slot, kind, identity, level))
        except KeyError:
            # A partial editor catalog may omit the recommended items.
            continue
        if any(level not in levels for _, _, _, level in planned):
            continue
        for slot, kind, identity, level in planned:
            item = inventory._new_equipment(account, catalog, kind, identity, level)
            if kind == 'stigmata' and not item['is_affix_identify']:
                from server19_stigmata_affix import identify_stigmata
                identify_stigmata(item, gear[kind][identity])
            uid = item['unique_id']
            inventory._equip_check(account, catalog, avatar, slot, uid)
            avatar[inventory.SLOTS[slot]] = uid

    size = len(account['weapon_list']) + len(account['stigmata_list'])
    account['main']['equipment_size_limit'] = max(account['main']['equipment_size_limit'], size)


def _one(rows, key, value):
    found = [r for r in rows if r.get(key) == value]
    if len(found) != 1:
        raise ValueError('运行时模板目录缺少唯一的 %s=%s' % (key, value))
    return found[0]


def create(catalog, kind, *, uid):
    """Create independent starter, starter_first_login or full_level account."""
    if not isinstance(catalog, dict) or kind not in ('starter', 'starter_first_login', 'full_level'):
        raise ValueError('未知存档模板')
    if type(uid) is not int or not 1 <= uid <= 0xffffffff:
        raise ValueError('请提供有效的本地玩家 UID')
    levels = catalog.get('playerleveldata')
    avatars = catalog.get('avatardata')
    if not isinstance(levels, list) or not levels or not isinstance(avatars, list) or not avatars:
        raise ValueError('运行时缺少舰长或角色表')
    level = max(r['level'] for r in levels) if kind == 'full_level' else 1
    level_data = _one(levels, 'level', level)
    default_avatar = _one(avatars, 'avatarID', 101)
    if type(level_data.get('stamina')) is not int or type(default_avatar.get('initialWeapon')) is not int:
        raise ValueError('运行时初始数据不完整')
    first = kind == 'starter_first_login'
    account = {'schema': 1, 'fixture': 'server19-single-avatar-initialization', 'uid': uid,
               'account_mode': 'experience-template' if kind == 'full_level' else 'starter-template',
               'is_first_login': first,
               'main': {'nickname': '本地测试舰长', 'self_desc': '', 'level': level, 'exp': 0,
                        'hcoin': 0, 'scoin': 0, 'stamina': level_data['stamina'], 'friends_point': 0,
                        'skill_point': 0, 'skill_point_limit': 50,
                        'equipment_size_limit': expected_equipment_size_limit(level),
                        'assistant_avatar_id': 101},
               'avatar_list': [{'avatar_id': 101, 'star': default_avatar['unlockStar'], 'level': 1,
                                'exp': 0, 'fragment': 0, 'weapon_unique_id': 1,
                                'touch_goodfeel': 0, 'stage_goodfeel': 0, 'skill_list': [], 'dress_list': [],
                                'stigmata_unique_id_1': 0, 'stigmata_unique_id_2': 0, 'stigmata_unique_id_3': 0}],
               'weapon_list': [{'unique_id': 1, 'id': default_avatar['initialWeapon'],
                                'level': 1, 'exp': 0, 'is_protected': False}],
               'stigmata_list': [], 'material_list': [], 'guide_id_list': [],
               'stage_list': [progress._empty_stage(10101)],
               'stage_runtime': {'schema': 1, 'active': None, 'settlements': []}}
    if kind != 'full_level':
        return account
    cap = level_data.get('avatarLevelLimit')
    if type(cap) is not int or cap < 1:
        raise ValueError('运行时缺少角色等级上限')
    catalog = {'avatarexdata': [], 'dressdata': [], **catalog}
    # Original forms are always unlocked before their awakened forms.
    ordered = sorted(avatars, key=lambda r: (bool(r.get('baseAvatarID')), r['avatarID']))
    for avatar in ordered:
        operation = {'op': 'avatar', 'avatar_id': avatar['avatarID'], 'star': 5}
        if cap != 1:
            operation['level'] = cap
        account = inventory.apply(account, catalog, operation)
    account = inventory.apply(account, catalog, {'op': 'costume_all', 'owned': True})
    _max_skills(account, catalog, ordered)
    _equip_superior(account, catalog)
    if 'stages' in catalog:
        configs = progress._stages(catalog)
        saved = progress._stage_records(account)
        for identity, cfg in configs.items():
            progress._set_stars(account, saved, cfg, identity, range(len(cfg['challengeList'])))
            saved[identity].update(progress=cfg['maxProgress'], is_done=True)
        progress._sync_completed_story_missions(account, saved, configs, catalog, configs)
    guide_ids = ({row['id'] for row in catalog.get('tutorialdata', ()) if type(row.get('id')) is int}
                 | {row['tutorialId'] for row in catalog.get('stagetutorialdata', ())
                    if type(row.get('tutorialId')) is int})
    if guide_ids:
        account['guide_id_list'] = sorted(set(account.get('guide_id_list', ())) | guide_ids)
    return account
