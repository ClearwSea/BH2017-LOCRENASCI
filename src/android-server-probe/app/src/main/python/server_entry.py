"""手机正式运行入口；不执行测试或创建账户 / Imported-account Android host."""
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import time
import traceback
import tempfile
import io
import types
import zipfile

SERVERS = None


def inspect_packaged_save(context, raw):
    """Load the bundled compatibility module in memory before any save writes."""
    if 'server19_save_compat' not in sys.modules:
        from java import jarray, jbyte
        stream = context.getAssets().open('runtime.zip')
        buf = jarray(jbyte)(65536)
        data = io.BytesIO()
        try:
            while True:
                count = stream.read(buf)
                if count < 0: break
                data.write(bytes(buf)[:count])
        finally:
            stream.close()
        with zipfile.ZipFile(data) as archive:
            source = archive.read('server19_save_compat.py')
        module = types.ModuleType('server19_save_compat')
        exec(compile(source, 'server19_save_compat.py', 'exec'), module.__dict__)
        sys.modules['server19_save_compat'] = module
    return inspect_save(raw)


def migrate_formal_save(files_dir, expected_sha256, *, backup_dir=None):
    """Prepare migration on a copy and update the formal account and receipt.

    Caller must hold the account lock. This provides exception rollback; a
    process crash between the two replacements still needs recovery handling.
    """
    import server19_save_compat as compat
    files = Path(str(files_dir))
    account, receipt = files / 'formal-data/account.json', files / 'formal-import.json'
    old, old_receipt = account.read_bytes(), receipt.read_bytes()
    if hashlib.sha256(old).hexdigest() != expected_sha256:
        raise ValueError('存档已改变，请重新检查')
    identity = json.loads(old_receipt)
    if identity.get('uid') != json.loads(old).get('uid'):
        raise ValueError('存档身份与导入记录不符')
    with tempfile.TemporaryDirectory(prefix='.compat-preview-', dir=account.parent) as folder:
        trial = Path(folder) / 'account.json'
        trial.write_bytes(old)
        result = compat.migrate_file(trial, backup_dir=backup_dir)
        if not result['changed']:
            return json.dumps(result)
        updated = trial.read_bytes()
        value = json.loads(updated)
        identity['uid'] = value['uid']
        identity['sha256'] = hashlib.sha256(updated).hexdigest()
        new_receipt = (json.dumps(identity, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
        staged_receipt = Path(folder) / 'receipt-new'
        staged_receipt.write_bytes(new_receipt)
        rollback_account = Path(folder) / 'account-old'
        rollback_account.write_bytes(old)
        if account.read_bytes() != old or receipt.read_bytes() != old_receipt:
            raise ValueError('存档已改变，请重新检查')
        os.replace(trial, account)
        try:
            os.replace(staged_receipt, receipt)
        except BaseException:
            os.replace(rollback_account, account)
            raise
        return json.dumps(result)


def inspect_save(raw):
    """Inspect supplied account bytes without opening or changing the save."""
    import server19_save_compat as compat
    try:
        value = json.loads(raw)
        issues = compat.inspect_account(value)
        # Exercise the same in-memory conversion and post-check as commit.
        _, preview_issues = compat.migrate_account(value)
        if issues != preview_issues:
            raise ValueError('Save compatibility inspection changed during preview')
        return json.dumps({'status': 'needs_migration' if issues else 'ok',
                           'uid': value['uid'], 'issues': list(issues)}, ensure_ascii=False)
    except (ValueError, TypeError, KeyError, OverflowError) as error:
        return json.dumps({'status': 'error', 'error': str(error)}, ensure_ascii=False)


def stop():
    """Drain the current transaction without changing gameplay or settling a battle."""
    global SERVERS
    if SERVERS is None:
        return
    import server19_portable as portable
    import server19_battle_session as sessions
    portable.stop(SERVERS)
    with sessions.LOCK:
        for session in sessions.OWNERS.values():
            session.retired = True
    SERVERS = None
    import process_guard
    process_guard.release()
    print('Integrated game task removed; server drained', flush=True)


def run(context):
    global SERVERS
    files = Path(str(context.getFilesDir().getAbsolutePath()))
    try:
        import process_guard
        process_guard.acquire(context)
        # Fail closed rather than silently booting a fresh or probe account.
        data = files / 'formal-data'
        account = data / 'account.json'
        receipt = json.loads((files / 'formal-import.json').read_bytes())
        raw = account.read_bytes()
        initial = json.loads(raw)
        if initial['uid'] != receipt['uid'] or initial['schema'] != 1:
            raise ValueError('Imported account identity/schema mismatch')
        from probe_entry import extract_runtime
        files, runtime, archive_sha = extract_runtime(context)
        os.environ['BH3_PACKAGED_NATIVE_LIBRARY'] = str(context.getApplicationInfo().nativeLibraryDir) + '/libil2cpp.so'
        log = (data / 'server-console.log').open('a', encoding='utf-8', buffering=1)
        sys.stdout = sys.stderr = log
        import server19_portable as portable
        server, verified = portable.configure(data)
        SERVERS = portable.start(server, 21018, 21019)
        report = dict(status='ready', mode='formal', pid=os.getpid(), uid=os.getuid(),
                      started=time.time(), ports=[21018,21019], verified_files=verified,
                      pointer_bits=struct.calcsize('P')*8, runtime_zip_sha256=archive_sha,
                      account_path=str(account), account_start_sha256=hashlib.sha256(raw).hexdigest())
        server.event('android_formal_ready', **report)
        (files / 'formal-ready.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        return json.dumps(report)
    except BaseException:
        import process_guard
        process_guard.release()
        (files / 'formal-error.txt').write_text(traceback.format_exc(), encoding='utf-8')
        raise
