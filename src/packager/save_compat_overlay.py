"""Apply save-compatibility runtime module and server hooks after reviewed overlays."""
import hashlib
from pathlib import Path
from .core import ROOT, BuildError


SERVER19_TARGET = (
    '    if path.exists():\n'
    '        data = json.loads(path.read_text(encoding="utf-8"))\n'
    '        if data.get("schema") != 1:\n'
)
SERVER19_REPLACEMENT = (
    '    if path.exists():\n'
    '        data = json.loads(path.read_text(encoding="utf-8"))\n'
    '        if data.get("fixture") != "server19-single-avatar-initialization":\n'
    '            import server19_save_compat as compat\n'
    '            with server19_stage._transaction_lock(path):\n'
    '                compat.migrate_file(path, event_log_path=RUN / "server-events.jsonl")\n'
    '                data = json.loads(path.read_text(encoding="utf-8"))\n'
    '        if data.get("schema") != 1:\n'
)

EXBOSS_TARGET = (
    "    begin, end, day = period(now)\n"
    "    state = account.get('exboss_runtime')\n"
    "    if not state or state['begin'] != begin:\n"
)
EXBOSS_REPLACEMENT = (
    "    begin, end, day = period(now)\n"
    "    state = account.get('exboss_runtime')\n"
    "    if isinstance(state, dict) and state.get('bosses') == {}:\n"
    "        import server19_save_compat as compat\n"
    "        candidate, _ = compat.migrate(account)\n"
    "        account.clear()\n"
    "        account.update(candidate)\n"
    "        state = account['exboss_runtime']\n"
    "    if not state or state['begin'] != begin:\n"
)


def _patch_text(path, target, replacement, marker):
    text = path.read_text(encoding='utf-8')
    if marker in text:
        return hashlib.sha256(text.encode('utf-8')).hexdigest()
    count = text.count(target)
    if count != 1:
        raise BuildError(f'Save-compat anchor mismatch ({count}) in {path.name}')
    updated = text.replace(target, replacement, 1)
    path.write_text(updated, encoding='utf-8', newline='\n')
    return hashlib.sha256(path.read_bytes()).hexdigest()


def apply(work):
    runtime = Path(work) / 'runtime'
    compat_src = ROOT / 'server19_save_compat.py'
    compat_bytes = compat_src.read_bytes()
    compat_dst = runtime / 'server19_save_compat.py'
    compat_dst.write_bytes(compat_bytes)
    compat_sha = hashlib.sha256(compat_dst.read_bytes()).hexdigest()
    if compat_sha != hashlib.sha256(compat_bytes).hexdigest():
        raise BuildError('Save-compat module copy mismatch')
    s19_sha = _patch_text(
        runtime / 'server19.py', SERVER19_TARGET, SERVER19_REPLACEMENT,
        'import server19_save_compat as compat',
    )
    ex_sha = _patch_text(
        runtime / 'server19_exboss.py', EXBOSS_TARGET, EXBOSS_REPLACEMENT,
        'import server19_save_compat as compat',
    )
    return {
        'server19_save_compat_sha256': compat_sha,
        'server19_sha256': s19_sha,
        'server19_exboss_sha256': ex_sha,
    }


def apply_fuka_ai_plan_a(work):
    """Experimental Plan A: map Fuka_C1_FK AIArguments tree 3430 (0x0d66) -> 3433 (0x0d69)."""
    path = Path(work) / 'resources/private/data/bh3-server19-baked/_baked/bakedavatardata'
    data = bytearray(path.read_bytes())
    before_sha = hashlib.sha256(data).hexdigest()
    expected_before = '1ea5a5804e16fd6ca6e81c77e594130b53119247109550918c61f7bdd9f73b4d'
    offset = 0x1187d
    before_bytes = bytes.fromhex('cd0d66')
    after_bytes = bytes.fromhex('cd0d69')
    if data[offset:offset + 3] == after_bytes and before_sha != expected_before:
        return {'bakedavatardata_sha256': before_sha, 'already_applied': True}
    if before_sha != expected_before:
        raise BuildError(f'Fuka AI Plan A preimage mismatch: {before_sha}')
    if data[offset:offset + 3] != before_bytes:
        raise BuildError(f'Fuka AI Plan A bytes mismatch at {hex(offset)}: {data[offset:offset+3].hex()}')
    data[offset:offset + 3] = after_bytes
    path.write_bytes(data)
    after_sha = hashlib.sha256(path.read_bytes()).hexdigest()
    return {'before_sha256': before_sha, 'after_sha256': after_sha, 'offset': hex(offset)}
