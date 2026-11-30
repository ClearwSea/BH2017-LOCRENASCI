"""Apply the matched ARM helpers and baked data for the stigmata backport."""
import base64
import hashlib
import zlib

from .core import BuildError, ROOT, read_json
from .material_training import adapt_ability_data


def apply(work):
    spec = read_json(ROOT / 'rules/stigmata-battle-compat.json')
    if spec['schema'] != 1:
        raise BuildError('Unsupported stigmata compatibility recipe')

    native_path = work / 'native/libil2cpp.so'
    baked_dir = work / 'resources/private/data/bh3-server19-baked/_baked'
    strings_path = baked_dir / 'stringmap.txt'
    ability_path = baked_dir / 'bakedabilitydata'
    native_spec, baked_spec = spec['native'], spec['baked']
    native = bytearray(native_path.read_bytes())
    strings = strings_path.read_bytes()
    abilities = ability_path.read_bytes()
    if (len(native) != native_spec['before_size']
            or hashlib.sha256(native).hexdigest() != native_spec['before_sha256']
            or hashlib.sha256(strings).hexdigest() != baked_spec['stringmap_before_sha256']
            or hashlib.sha256(abilities).hexdigest() != baked_spec['ability_before_sha256']):
        raise BuildError('Stigmata compatibility requires the reviewed ARM and resource inputs')

    end = 0
    for row in native_spec['ranges']:
        offset = row['offset']
        before = bytes.fromhex(row['before'])
        after = bytes.fromhex(row['after'])
        if (offset < end or len(after) != len(before)
                or native[offset:offset + len(before)] != before):
            raise BuildError('Stigmata native patch differs at ' + hex(offset))
        end = offset + len(before)
        native[offset:end] = after
    native.extend(zlib.decompress(base64.b64decode(native_spec['tail_zlib_b64'], validate=True)))

    suffix = '\x1f'.join(baked_spec['string_suffix']).encode('utf-8')
    strings = strings + b'\x1f' + suffix
    edits = {
        name: (row['before'], row['after'], tuple(
            (start, end, bytes.fromhex(value)) for start, end, value in row['edits']
        ))
        for name, row in baked_spec['edits'].items()
    }
    abilities = adapt_ability_data(abilities, strings, edits)
    if (len(native) != native_spec['after_size']
            or hashlib.sha256(native).hexdigest() != native_spec['after_sha256']
            or hashlib.sha256(strings).hexdigest() != baked_spec['stringmap_after_sha256']
            or hashlib.sha256(abilities).hexdigest() != baked_spec['ability_after_sha256']):
        raise BuildError('Stigmata compatibility output differs from the reviewed artifacts')

    native_path.write_bytes(native)
    strings_path.write_bytes(strings)
    ability_path.write_bytes(abilities)
    return len(edits)

def apply_affixes(work):
    baked = work / 'resources/private/data/bh3-server19-baked/_baked'
    path = baked / 'bakedabilitydata'
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != 'ff2431cb0cdde403bd2c530d6e72e5ec0101e9fc0c312627c1787096f2afd96b':
        raise BuildError('Cultivation affixes require the completed 35 Equip roots')
    rules = read_json(ROOT / 'packager/affix_baked_compat.json')
    edits = {name: (row['before'], row['after'], [
        (left, right, bytes.fromhex(value)) for left, right, value in row['edits']
    ]) for name, row in rules.items()}
    result = adapt_ability_data(raw, (baked / 'stringmap.txt').read_bytes(), edits)
    if len(edits) != 25 or hashlib.sha256(result).hexdigest() != '13aa731370edf58f934c91f36632adcae77ebf2d58b2864d0d9af5b656ac055c':
        raise BuildError('Unified stigmata ability fingerprint mismatch')
    path.write_bytes(result)
    return len(edits)
