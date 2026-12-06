"""Bounded projection for the independently audited chapter-three monster.

This helper does not establish the complete chapter resource closure.  It is
deliberately not connected to the build until that closure has been audited.
"""
import hashlib
import struct

from .core import BuildError
from .material_training import adapt_ability_data

IDENTITY = ('UL_030_Config', 'Scaled01')
BEFORE = '282f67eb89b901c6ed3dc9f9904420a7d88fe59c4d1629f5d035d3a33c4a7184'
AFTER = 'ef43e99e4f8ef90f5fdf6d8adc46a5e827067aa20aa829810f513fb870235537'
EDITS = ((0, 3, b'\xdc\x00\x13'), (859, 860, b''),
         (286, 289, b'\xdc\x00\x10'), (324, 325, b''),
         (328, 331, b'\xdc\x00\x10'), (366, 367, b''),
         (370, 373, b'\xdc\x00\x10'), (404, 405, b''))


def project_known_monster(payload, stringmap):
    """Project exactly the fingerprinted root, or accept its exact output."""
    try:
        strings = stringmap.decode('utf-8').split('\x1f')
        key, variant = (strings.index(name) for name in IDENTITY)
        indexed, _, count = struct.unpack_from('<III', payload)
        if indexed != 0:
            raise ValueError('not a named container')
        pos = 12
        entries = [struct.unpack_from('<II', payload, pos + 8*i) for i in range(count)]
        pos += 8*count
        n, = struct.unpack_from('<I', payload, pos)
        pos += 4
        overrides = [struct.unpack_from('<III', payload, pos + 12*i) for i in range(n)]
        pos += 12*n
        size, = struct.unpack_from('<I', payload, pos)
        pos += 4
        data = payload[pos:]
        offsets = [x[1] for x in entries] + [x[2] for x in overrides]
        matches = [off for k, v, off in overrides if (k, v) == (key, variant)]
        if (size != len(data) or len(matches) != 1 or not offsets or
                min(offsets) != 0 or len(set(offsets)) != len(offsets) or
                any(off >= size for off in offsets)):
            raise ValueError('invalid container or target identity')
        start = matches[0]
        end = min((off for off in offsets if off > start), default=size)
        digest = hashlib.sha256(data[start:end]).hexdigest()
        if digest == AFTER:
            return payload
        if digest != BEFORE:
            raise ValueError('monster root fingerprint changed')
        result = adapt_ability_data(payload, stringmap, {IDENTITY: (BEFORE, AFTER, EDITS)})
        if project_known_monster(result, stringmap) != result:
            raise ValueError('projection is not idempotent')
        return result
    except (ValueError, UnicodeDecodeError, struct.error, IndexError) as exc:
        raise BuildError('Chapter three monster projection failed: ' + str(exc)) from exc


def fix_level_3_1_wait_field_timing(text):
    """Remove the 5-second sleep between remove_barrier('Barrier01') and wait_field('Field03_1')."""
    before = (
        '\t\t\t{"remove_barrier", "Barrier01"},\n'
        '\t\t\t{"barrier", 9, "Spawn24_1",name = "Barrier02"},\n'
        '\t\t\t{"add_time", 90},\n'
        '\t\t\t{5},\n'
        '\t\t\t{"wait_field", "Field03_1"},'
    )
    after = (
        '\t\t\t{"remove_barrier", "Barrier01"},\n'
        '\t\t\t{"barrier", 9, "Spawn24_1",name = "Barrier02"},\n'
        '\t\t\t{"add_time", 90},\n'
        '\t\t\t{"wait_field", "Field03_1"},'
    )
    norm = text.replace('\r\n', '\n')
    if after in norm:
        return text
    if before not in norm:
        raise BuildError('level_3_1.lua Barrier01/Field03_1 anchor not found')
    updated = norm.replace(before, after, 1)
    return updated.replace('\n', '\r\n') if '\r\n' in text else updated


EFFECT_PATTERN_ALIASES = {
    # (target_missing_24_name, source_19_sibling_name)
    'assets/bin/Data/1de682554a491d44190cc0ad6794e88c': [
        ('Avatar_Bronya_BQ_ProtectShield_Hit_Blue', 'Bronya_BQ_ProtectShield_Hit'),
    ],
    'assets/bin/Data/d188eb8c3cd949a41bffcaa912008b70': [
        ('Ability_PowerUpBlack', 'Ability_DamageUp_Red'),
    ],
    'assets/bin/Data/799118a0ac2f8f74ca7bb0cd953fef11': [
        ('Avatar_Sakura_Signal_ShowClear_Dress_03', 'Avatar_Sakura_Signal_ShowClear'),
    ],
    'assets/bin/Data/7e4f5e5f5c0bc084ab67e3db5a00887b': [
        ('Mei_WS_Mirror_Disappear_Dress02', 'Mei_WS_Mirror_Disappear'),
        ('Mei_WS_Mirror_Explode_Dress02', 'Mei_WS_Mirror_Explode'),
    ],
}


def _ustr(value):
    raw = value.encode('utf-8')
    out = struct.pack('<i', len(raw)) + raw
    return out + bytes(-len(out) % 4)


def _read_ustr(raw, pos):
    (length,) = struct.unpack_from('<i', raw, pos)
    pos += 4
    text = raw[pos : pos + length].decode('utf-8')
    pos += (length + 3) & ~3
    return text, pos


def _parse_pattern_group(raw):
    pos = 28  # MonoBehaviour header: m_GameObject(12) + m_Enabled(4) + m_Script(12)
    name, pos = _read_ustr(raw, pos)
    group_name, pos = _read_ustr(raw, pos)
    count_offset = pos
    (count,) = struct.unpack_from('<i', raw, pos)
    pos += 4
    patterns = []
    for _ in range(count):
        pname, pos = _read_ustr(raw, pos)
        random_one = bool(raw[pos])
        pos += 4
        (sub_count,) = struct.unpack_from('<i', raw, pos)
        pos += 4
        subs = []
        for _ in range(sub_count):
            prefab_path, pos = _read_ustr(raw, pos)
            predicate, pos = _read_ustr(raw, pos)
            (op_type,) = struct.unpack_from('<i', raw, pos)
            pos += 4
            string_arg, pos = _read_ustr(raw, pos)
            (fcount,) = struct.unpack_from('<i', raw, pos)
            pos += 4
            floats = list(struct.unpack_from(f'<{fcount}f', raw, pos))
            pos += 4 * fcount
            subs.append({
                'prefabPath': prefab_path,
                'predicate': predicate,
                'opEntry': {'type': op_type, 'stringArg': string_arg, 'floatArgs': floats},
            })
        patterns.append({'name': pname, 'randomOneFromSubs': random_one, 'subEffects': subs})
    if pos != len(raw):
        raise ValueError(f'unconsumed trailing bytes in EffectPatternGroup: {pos} != {len(raw)}')
    return name, group_name, count_offset, patterns


def _encode_pattern(pattern):
    out = _ustr(pattern['name']) + bytes([int(pattern['randomOneFromSubs'])]) + bytes(3)
    out += struct.pack('<i', len(pattern['subEffects']))
    for sub in pattern['subEffects']:
        op = sub['opEntry']
        out += _ustr(sub['prefabPath']) + _ustr(sub['predicate'])
        out += struct.pack('<i', op['type']) + _ustr(op['stringArg'])
        out += struct.pack('<i', len(op['floatArgs']))
        out += b''.join(struct.pack('<f', x) for x in op['floatArgs'])
    return out


def merge_effect_pattern_aliases(asset_bytes, alias_pairs):
    """Clone verified 1.9 sibling EffectPatterns under missing 2.4 names (idempotent)."""
    import UnityPy

    sf = UnityPy.load(asset_bytes).file
    raw = sf.objects[1].get_raw_data()
    _, _, count_offset, patterns = _parse_pattern_group(raw)
    by_name = {p['name']: p for p in patterns}
    added = []
    already = []
    for target_name, source_name in alias_pairs:
        if target_name in by_name:
            already.append(target_name)
            continue
        if source_name not in by_name:
            raise BuildError(f'Missing 1.9 sibling EffectPattern {source_name!r} for {target_name!r}')
        cloned = dict(by_name[source_name])
        cloned['name'] = target_name
        added.append(cloned)
    if not added:
        return asset_bytes, {'added': [], 'already_present': already, 'count': len(patterns)}
    new_raw = (
        raw[:count_offset]
        + struct.pack('<i', len(patterns) + len(added))
        + raw[count_offset + 4 :]
        + b''.join(_encode_pattern(p) for p in added)
    )
    sf.objects[1].set_raw_data(new_raw)
    saved = sf.save()
    _, _, _, after_patterns = _parse_pattern_group(UnityPy.load(saved).file.objects[1].get_raw_data())
    if len(after_patterns) != len(patterns) + len(added):
        raise BuildError('EffectPatternGroup roundtrip count mismatch')
    return saved, {'added': [p['name'] for p in added], 'already_present': already, 'count': len(after_patterns)}


def apply_unity_effects(client19_apk, unity_overrides):
    """Merge missing 2.4 playable EffectPattern aliases into 1.9 unity-overrides."""
    import zipfile
    from pathlib import Path

    overrides = Path(unity_overrides)
    overrides.mkdir(parents=True, exist_ok=True)
    receipt = {}
    with zipfile.ZipFile(client19_apk, 'r') as z19:
        for rel_path, alias_pairs in EFFECT_PATTERN_ALIASES.items():
            dest = overrides / Path(rel_path).name
            src_bytes = dest.read_bytes() if dest.exists() else z19.read(rel_path)
            updated, info = merge_effect_pattern_aliases(src_bytes, alias_pairs)
            dest.write_bytes(updated)
            info['sha256'] = hashlib.sha256(updated).hexdigest()
            receipt[rel_path] = info
    return receipt


def apply(work):
    """Apply the audited chapter-three monster projection and level_3_1 timing fix."""
    from pathlib import Path
    work_path = Path(work)
    baked = work_path / 'resources/private/data/bh3-server19-baked/_baked'
    monster_path = baked / 'bakedmonsterdata'
    stringmap_path = baked / 'stringmap.txt'
    before_sha = hashlib.sha256(monster_path.read_bytes()).hexdigest()
    updated = project_known_monster(monster_path.read_bytes(), stringmap_path.read_bytes())
    monster_path.write_bytes(updated)
    after_sha = hashlib.sha256(monster_path.read_bytes()).hexdigest()

    lua_path = work_path / 'resources/private/data/bh3-server19-resources/lua/levels/extrastory_theresa/level_3_1.lua'
    lua_before = hashlib.sha256(lua_path.read_bytes()).hexdigest()
    lua_updated = fix_level_3_1_wait_field_timing(lua_path.read_text(encoding='utf-8'))
    lua_path.write_text(lua_updated, encoding='utf-8', newline='')
    lua_after = hashlib.sha256(lua_path.read_bytes()).hexdigest()
    return {
        'before_sha256': before_sha,
        'after_sha256': after_sha,
        'target': '/'.join(IDENTITY),
        'level_3_1_before_sha256': lua_before,
        'level_3_1_after_sha256': lua_after,
    }
