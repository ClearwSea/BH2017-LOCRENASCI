"""Apply reviewed ARM compatibility fixes for Valkyrie Accipiter (Fuka 601).

- D1-A: Skip GameObject.SetActive on root Avatar Transforms in
  AvatarManager::SetAvatarWeaponVisibility (fixes StoryMode exit activating
  off-field Fuka 601 out-of-bounds in T-pose).
- D1-B: Guard null AttackDistance SharedFloat in
  BTreeAvatarAIController::SetActive when AvatarSupporterBehavior_Fuka_C1 is
  absent in 1.9.
"""
import base64
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import zipfile
import zlib

from .core import BuildError, ROOT, read_json

SPEC_PATH = ROOT / 'rules/fuka-story-ai-compat.json'
NATIVE_ENTRY = 'lib/armeabi-v7a/libil2cpp.so'


def apply(native):
    native = Path(native)
    spec = read_json(SPEC_PATH)
    if spec.get('schema') != 1:
        raise BuildError('Unsupported fuka compatibility recipe')
    data = bytearray(native.read_bytes())
    current = hashlib.sha256(data).hexdigest()
    if current == spec['after_sha256'] and len(data) == spec['after_size']:
        return current
    if len(data) != spec['before_size'] or current != spec['before_sha256']:
        raise BuildError('Fuka compatibility requires the reviewed Memorial Arena ARM library')
    end = 0
    for row in spec['ranges']:
        offset = row['offset']
        before = bytes.fromhex(row['before'])
        after = bytes.fromhex(row['after'])
        if offset < end or len(after) != len(before) or data[offset:offset + len(before)] != before:
            raise BuildError('Fuka compatibility ARM preimage mismatch at ' + hex(offset))
        end = offset + len(before)
        data[offset:end] = after
    data.extend(zlib.decompress(base64.b64decode(spec['tail_zlib_b64'], validate=True)))
    signature = hashlib.sha256(data).hexdigest()
    if len(data) != spec['after_size'] or signature != spec['after_sha256']:
        raise BuildError('Fuka compatibility ARM output differs from reviewed artifact')
    with TemporaryDirectory(dir=native.parent, prefix='fuka-compat-') as folder:
        patched = Path(folder) / native.name
        patched.write_bytes(data)
        patched.replace(native)
    return signature


def verify_apk(apk):
    spec = read_json(SPEC_PATH)
    with zipfile.ZipFile(apk) as package:
        with package.open(NATIVE_ENTRY) as stream:
            signature = hashlib.file_digest(stream, 'sha256').hexdigest()
        if signature != spec['after_sha256']:
            raise BuildError('Signed APK does not contain the reviewed V0.3.1 ARM library')
        with package.open('assets/runtime.zip') as stream, zipfile.ZipFile(stream) as runtime:
            capabilities = json.loads(runtime.read('build-capabilities.json'))
        if capabilities['native_sha256'] != signature:
            raise BuildError('Signed APK runtime does not recognize the packaged ARM library')
    return signature
