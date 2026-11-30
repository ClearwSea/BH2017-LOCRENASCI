"""Make the native Memorial Arena level checks inclusive on reviewed ARM."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import zipfile

from .core import BuildError


BEFORE_SHA256 = 'ac426d0216e8031e8afecfa13ce1ac3395d1d7c56bae640ebf529b8a9347c016'
AFTER_SHA256 = '359583a4338891910ada70b97e1c937cc8af8aff0ccc483b584c47e97b5ffd6a'
NATIVE_ENTRY = 'lib/armeabi-v7a/libil2cpp.so'
# File offsets in this exact A32 image. Preserve the rest of each gate,
# including the feature switch and the active schedule checks.
PATCHES = (
    (0x146a0a8, bytes.fromhex('015000c3'), bytes.fromhex('015000a3')),  # IsAvailable: MOVWGT -> MOVWGE
    (0x146a1bc, bytes.fromhex('030000da'), bytes.fromhex('030000ba')),  # IsShowEntry: BLE -> BLT
)


def apply(native):
    native = Path(native)
    data = bytearray(native.read_bytes())
    current = hashlib.sha256(data).hexdigest()
    if current == AFTER_SHA256:
        return current
    if current != BEFORE_SHA256:
        raise BuildError('Memorial Arena requires the reviewed stigmata-compatible ARM library')
    for offset, before, after in PATCHES:
        if data[offset:offset + len(before)] != before:
            raise BuildError('Memorial Arena ARM preimage mismatch at ' + hex(offset))
        data[offset:offset + len(before)] = after
    signature = hashlib.sha256(data).hexdigest()
    if signature != AFTER_SHA256:
        raise BuildError('Memorial Arena ARM output differs from the reviewed library')
    with TemporaryDirectory(dir=native.parent, prefix='memorial-arena-') as folder:
        patched = Path(folder) / native.name
        patched.write_bytes(data)
        patched.replace(native)
    return signature


def verify_apk(apk):
    with zipfile.ZipFile(apk) as package:
        with package.open(NATIVE_ENTRY) as stream:
            signature = hashlib.file_digest(stream, 'sha256').hexdigest()
        if signature != AFTER_SHA256:
            raise BuildError('Signed APK does not contain the reviewed Memorial Arena ARM fix')
        with package.open('assets/runtime.zip') as stream, zipfile.ZipFile(stream) as runtime:
            capabilities = json.loads(runtime.read('build-capabilities.json'))
        if capabilities['native_sha256'] != signature:
            raise BuildError('Signed APK runtime does not recognize the packaged ARM library')
    return signature
