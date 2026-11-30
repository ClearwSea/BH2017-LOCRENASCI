"""Stigmata title transactions under the frozen offline cultivation contract."""
import secrets
import server19_stage as stage
from server19_stigmata_affix import CONFIG_FIELDS
from server19_stigmata_affix import Rejected, item_for, row, consume, supplied_materials, transaction

HANDLED_REQUESTS = frozenset(("LevelUpStigmataTitleReq", "EvoStigmataTitleReq", "InheritStigmataTitleReq", "ResetStigmataTitleReq"))

def _rows():
    rows = stage._table('affix_titlelevel')
    levels = {r['qualityId']: r for r in rows}
    if len(levels) != len(rows) or sorted(levels) != list(range(1, 9)): raise ValueError('invalid title levels')
    return levels

def _gated(account, item, code):
    if account['main']['level'] < CONFIG_FIELDS['stigmata_title_open_level']: raise Rejected(code)
    level = stage._u32(item.get('title_level', 0), 'title level')
    if level > 8: raise ValueError('invalid title level')
    return level

def _pairs(entries):
    out = {}
    for entry in entries:
        identity = stage._u32(entry['item1'], 'item id'); count = stage._u32(entry['item2'], 'item count')
        if not identity or not count: raise ValueError('invalid title cost')
        out[identity] = out.get(identity, 0) + count
    return out

def _choose(entries, old=None):
    candidates = [(stage._u32(x['item1'], 'title id'), stage._u32(x['item2'], 'weight')) for x in entries]
    if any(not identity or not weight for identity, weight in candidates) or not candidates: raise ValueError('invalid title pool')
    if old is not None and any(identity != old for identity, _ in candidates): candidates = [(i,w) for i,w in candidates if i != old]
    for identity, _ in candidates: row('affixtitle', 'id', identity)
    n = secrets.randbelow(sum(w for _,w in candidates))
    for identity, weight in candidates:
        if n < weight: return identity
        n -= weight
    raise ValueError('invalid title weight')

def _levelup(account, values):
    item = item_for(account, values); level = _gated(account, item, 5); levels = _rows()
    if level >= 8: raise Rejected(3)
    current = levels[max(1, level)]; exp = stage._u32(item.get('title_exp', 0), 'title exp')
    cap = current['breakExpNeed']
    if exp >= cap: raise Rejected(3)
    try: materials = supplied_materials(values, missing=4, repeat=4, unnecessary=4)
    except (KeyError, ValueError, TypeError): raise Rejected(4)
    if not materials or any(i not in CONFIG_FIELDS['stigmata_title_exp_material_list'] for i in materials): raise Rejected(4)
    total = sum(row('materialdata', 'ID', i)['AffixTitleExp'] * n for i,n in materials.items())
    if total <= 0: raise Rejected(4)
    consume(account, materials, 4)
    item['title_exp'] = min(cap, exp + total)
    return {}

def _evo(account, values):
    item = item_for(account, values); level = _gated(account, item, 6); levels = _rows()
    if level >= 8: raise Rejected(5)
    target = level + 1; current = levels[max(1, level)]; target_data = levels[target]
    if stage._u32(item.get('title_exp', 0), 'title exp') < current['breakExpNeed']: raise Rejected(3)
    title = _choose(target_data['randomAffixTitleByBreak'])
    consume(account, _pairs(current['breakMaterialNeed']), 4)
    item.update(title_level=target, title_exp=0, title_id=title)
    return {}

def _inherit(account, values):
    item = item_for(account, values); level = _gated(account, item, 7); levels = _rows()
    if level < 1: raise Rejected(5)
    target = stage._u32(values['level'], 'target level')
    if target not in levels: raise Rejected(6)
    data = levels[target]; coins = stage._u32(account['main']['scoin'], 'scoin')
    if coins < data['inheritNeedCoin']: raise Rejected(4)
    title = _choose(data['randomAffixTitleByInherit'])
    consume(account, _pairs(data['inheritItemNeed']), 3)
    account['main']['scoin'] -= data['inheritNeedCoin']
    item.update(title_level=target, title_exp=0, title_id=title)
    return {}

def _reset(account, values):
    item = item_for(account, values); level = _gated(account, item, 5); levels = _rows()
    if level not in levels: raise Rejected(1)
    data = levels[level]; coins = stage._u32(account['main']['scoin'], 'scoin')
    if coins < data['resetNeedCoin']: raise Rejected(4)
    title = _choose(data['randomAffixTitleByReset'], item.get('title_id', 0))
    consume(account, _pairs(data['resetItemNeed']), 3)
    account['main']['scoin'] -= data['resetNeedCoin']; item['title_id'] = title
    return {}

def response(name, account, values, account_path=None) -> tuple[str, dict] | None:
    handlers = {'LevelUpStigmataTitleReq': _levelup, 'EvoStigmataTitleReq': _evo,
                'InheritStigmataTitleReq': _inherit, 'ResetStigmataTitleReq': _reset}
    if name not in HANDLED_REQUESTS: return None
    return transaction(name, account, values, account_path, handlers[name])
