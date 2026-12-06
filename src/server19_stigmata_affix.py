"""Stigmata cultivation: explicit offline node policy, not original server pools."""
from collections import Counter
from copy import deepcopy
from itertools import combinations
import json
from pathlib import Path
import secrets
import server19_stage as stage
import server19_protocol as proto

HANDLED_REQUESTS = frozenset(("IdentifyStigmataRuneReq", "RefineStigmataRuneReq", "SelectNewStigmataRuneReq", "PromoteStigmataRuneReq"))
CONFIG_FIELDS = {"stigmata_rune_open_level": 1, "stigmata_title_open_level": 1,
    "stigmata_disjoin_title_back_exp_percent": 50, "stigmata_promote_max_times": 10,
    "stigmata_rune_combat_ratio": 100, "stigmata_disjoin_back_exp_percent": 0,
    "stigmata_refine_value_back_percent": 0, "stigmata_title_exp_material_list": [8301, 8302, 8303, 8304]}
CULTIVATION_MATERIAL_IDS = (8001, 8002, 8003, 8101, 8102, 8201, 8202, 8203, 8204, 8205, 8206, 8207, 8208, 8301, 8302, 8303, 8304)
_POLICY = Path(__file__).with_name('server19_affix_policy.json')

class Rejected(Exception):
    def __init__(self, code): self.code = code

def row(table, key, identity):
    rows = stage._table(table, field=key, identities=(identity,))
    if len(rows) != 1: raise ValueError('missing or duplicate table row: ' + table)
    return rows[0]

def item_for(account, values):
    uid = stage._u32(values['unique_id'], 'unique_id')
    found = [x for x in account['stigmata_list'] if x['unique_id'] == uid]
    if not found: raise Rejected(2)
    if len(found) != 1: raise ValueError('duplicate stigmata UID')
    return found[0]

def metadata(item): return row('stigmatadata', 'ID', item['id'])

def initialize_new_stigmata(item: dict, metadata: dict | None = None) -> dict:
    meta = metadata if metadata is not None else globals()['metadata'](item)
    if meta['canRefine'] not in (0, 1): raise ValueError('invalid canRefine')
    item['is_affix_identify'] = not bool(meta['canRefine'])
    return item

def recycle_materials_for_disjoin(item: dict, metadata: dict | None = None) -> list[tuple[int, int]]:
    if stage._u32(item.get('slot_num', 0), 'slot_num') == 0: return []
    meta = metadata if metadata is not None else globals()['metadata'](item)
    data = row('affixrecycle', 'recycleId', meta['recycleID'])
    return [(stage._u32(v['item1'], 'material id'), stage._u32(v['item2'], 'material count')) for v in data['materialList']]

def consume(account, costs, lack):
    stacks = {}
    for x in account['material_list']:
        identity = stage._u32(x['id'], 'material id')
        if identity in stacks: raise ValueError('duplicate material')
        stage._u32(x['num'], 'material count'); stacks[identity] = x
    for identity, amount in costs.items():
        if not amount or amount < 0: raise ValueError('invalid cost')
        row('materialdata', 'ID', identity)
        if identity not in stacks or stacks[identity]['num'] < amount: raise Rejected(lack)
    for identity, amount in costs.items(): stacks[identity]['num'] -= amount

def cost_list(entries):
    costs = Counter()
    for entry in entries:
        identity = stage._u32(entry['materialID'], 'materialID')
        amount = stage._u32(entry['materialNum'], 'materialNum')
        if not identity or not amount: raise ValueError('invalid cost')
        costs[identity] += amount
    return costs

def supplied_materials(values, missing=6, repeat=8, unnecessary=9):
    container = values.get('consume_item_list', {})
    if not isinstance(container, dict): raise ValueError('invalid consume list')
    entries = container.get('item_list', [])
    if not isinstance(entries, list): raise ValueError('invalid consume entries')
    result = {}
    for entry in entries:
        kind = stage._u32(entry['type'], 'type')
        identity = stage._u32(entry['id_or_unique_id'], 'id')
        amount = stage._u32(entry.get('num', 0), 'num')
        if kind != 1: raise Rejected(unnecessary)
        if identity in result: raise Rejected(repeat)
        if not identity or not amount: raise Rejected(missing)
        result[identity] = amount
    return result

def tree_for(meta): return row('affixtreenode', 'id', meta['affixTreeId'])

def _policy_node(tree, fallback):
    node_id = tree['fallbackNodeNum'][0] if fallback else tree['nodeNumSingle']
    policy = json.loads(_POLICY.read_text(encoding='utf-8'))
    if policy['policy_type'] != 'offline_local_policy_for_missing_1_9_node_tables': raise ValueError('wrong policy')
    node = policy['nodes'][str(node_id)]
    if node['fallback'] != fallback or node['highQualityScore'] != tree['highQualityScore'] or node['fallbackTimeCount'] != tree['fallbackTimeCount']:
        raise ValueError('policy differs from tree')
    return policy, node

def score(r, strength): return int(r['baseValue'] + strength * r['addPerPercent'])

def compatible(a, b):
    return a['affixID'] != b['affixID'] and not (a['uniqueGroup'] and a['uniqueGroup'] == b['uniqueGroup'])

def draw(tree, count, fallback=False):
    if count not in (1, 2): raise ValueError('unsupported slot count')
    policy, node = _policy_node(tree, fallback)
    rows = [r for r in stage._table('affixlist') if r['level'] == node['level']]
    if not rows or len({r['affixID'] for r in rows}) != len(rows): raise ValueError('invalid affix pool')
    choices = [(r,) for r in rows] if count == 1 else [pair for pair in combinations(rows, 2) if compatible(*pair)]
    if not choices: raise ValueError('empty compatible pool')
    if fallback:
        target = tree['highQualityScore']
        eligible = [pair for pair in choices if sum(score(r, 100) for r in pair) >= target]
        if not eligible:
            highest = max(sum(score(r, 100) for r in pair) for pair in choices)
            eligible = [pair for pair in choices if sum(score(r, 100) for r in pair) == highest]
            pair = secrets.choice(eligible)
            return [{'rune_id': r['affixID'], 'strength_percent': 100} for r in pair]
        pair = secrets.choice(eligible)
        low, high = policy['fallback_strength_range']
        possible = [(a,) for a in range(low, high+1)] if count == 1 else [(a,b) for a in range(low,high+1) for b in range(low,high+1)]
        valid = [v for v in possible if sum(score(r, s) for r, s in zip(pair, v)) >= target]
        strengths = secrets.choice(valid)
    else:
        pair = secrets.choice(choices)
        low, high = policy['strength_range']
        strengths = [low + secrets.randbelow(high-low+1) for _ in pair]
    return [{'rune_id': r['affixID'], 'strength_percent': s} for r, s in zip(pair, strengths)]

def _score(runes):
    rows = {r['affixID']: r for r in stage._table('affixlist')}
    return sum(score(rows[x['rune_id']], x['strength_percent']) for x in runes)

def _identify(account, values):
    item = item_for(account, values)
    identify_stigmata(item, metadata(item))
    return {}

def identify_stigmata(item, meta):
    if item.get('is_affix_identify', True): raise Rejected(3)
    if meta['canRefine'] != 1: raise Rejected(1)
    weights = meta['affixDefault']
    if len(weights) != 3 or any(type(x) is not int or x < 0 for x in weights) or not sum(weights): raise ValueError('invalid slot weights')
    n = secrets.randbelow(sum(weights)); slot = 0
    for slot, weight in enumerate(weights):
        if n < weight: break
        n -= weight
    item['slot_num'] = slot
    item['rune_list'] = draw(tree_for(meta), slot) if slot else []
    item['is_affix_identify'] = True

def _refine(account, values):
    item = item_for(account, values)
    if not item.get('is_affix_identify', True): raise Rejected(3)
    meta = metadata(item)
    if meta['canRefine'] != 1: raise Rejected(4)
    if account['main']['level'] < CONFIG_FIELDS['stigmata_rune_open_level']: raise Rejected(16)
    if item.get('wait_select_rune_list', []): raise Rejected(5)
    slot = stage._u32(item.get('slot_num', 0), 'slot_num'); kind = values['type']
    if slot not in (0,1,2) or kind not in (1,2) or (kind == 2 and slot not in (0, 1)): raise Rejected(1)
    tree = tree_for(meta)
    field = 'refineCost_0to1' if slot == 0 else ('refineCost_1to2' if kind == 2 else 'refineCost_' + str(slot))
    cost = cost_list(tree[field]); supplied = supplied_materials(values)
    if any(k not in cost or v > cost[k] for k,v in supplied.items()): raise Rejected(9)
    if supplied != cost: raise Rejected(10)
    consume(account, cost, 10)
    target_count = 1 if slot == 0 else (2 if kind == 2 else slot)
    count = stage._u32(item.get('refine_value', 0), 'refine_value')
    if slot: count += 1
    fallback = slot > 0 and count >= tree['fallbackTimeCount']
    runes = draw(tree, target_count, fallback)
    if slot and (fallback or _score(runes) >= tree['highQualityScore']): count = 0
    item['refine_value'] = count
    if not slot:
        item['slot_num'] = 1; item['rune_list'] = runes
    else:
        if kind == 2: item['slot_num'] = 2
        item['wait_select_rune_list'] = runes
    return {'rune_list': runes}

def _select(account, values):
    item = item_for(account, values); pending = item.get('wait_select_rune_list', [])
    if not pending: raise Rejected(3)
    select = values['is_select']
    if type(select) is not bool: raise ValueError('invalid selection')
    if select: item['rune_list'] = deepcopy(pending)
    item['slot_num'] = len(item.get('rune_list', [])); item['wait_select_rune_list'] = []
    return {}

def _promote(account, values):
    item = item_for(account, values)
    if not item.get('is_affix_identify', True): raise Rejected(4)
    if account['main']['level'] < CONFIG_FIELDS['stigmata_rune_open_level']: raise Rejected(7)
    runes = item.get('rune_list', [])
    if not runes: raise Rejected(5)
    count = stage._u32(item.get('promote_times', 0), 'promote_times')
    if count >= CONFIG_FIELDS['stigmata_promote_max_times']: raise Rejected(6)
    if not any(stage._u32(x['strength_percent'], 'strength') < 100 for x in runes): raise Rejected(5)
    consume(account, cost_list(tree_for(metadata(item))['refineCost_core']), 3)
    for rune in runes: rune['strength_percent'] = min(100, rune['strength_percent'] + 10)
    item['promote_times'] = count + 1
    return {}

def transaction(name, account, values, account_path, handler):
    path = Path(account_path or stage.DEFAULT_ACCOUNT).resolve()
    response_name = name[:-3] + 'Rsp'
    with stage._transaction_lock(path):
        before = stage._read(path, account); current = deepcopy(before)
        try:
            result = handler(current, values or {})
            payload = {'retcode': 0, **result}
            proto.encode_message(response_name, payload)
            current['material_list'] = [m for m in current['material_list'] if m['num'] > 0]
            stage._save(path, before, current)
        except Rejected as exc: return response_name, {'retcode': exc.code}
        except (ValueError, TypeError, KeyError, IndexError, OSError, OverflowError): return response_name, {'retcode': 1}
        stage._sync(account, current)
        return response_name, payload

def response(name, account, values, account_path=None) -> tuple[str, dict] | None:
    handlers = {'IdentifyStigmataRuneReq': _identify, 'RefineStigmataRuneReq': _refine,
                'SelectNewStigmataRuneReq': _select, 'PromoteStigmataRuneReq': _promote}
    if name not in HANDLED_REQUESTS: return None
    return transaction(name, account, values, account_path, handlers[name])
