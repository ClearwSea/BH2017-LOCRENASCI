import json
from pathlib import Path
import sys
import unittest
import tempfile
import hashlib
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'android-server-probe/app/src/main/python'))
import server_entry


class LauncherSavePrecheckTest(unittest.TestCase):
    def test_formal_migration_and_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); (root / 'formal-data').mkdir()
            account = root / 'formal-data/account.json'; receipt = root / 'formal-import.json'
            raw = json.dumps({'schema': 1, 'uid': 7, 'main': {},
                              'stage_list': [{'is_done': True}]}).encode()
            account.write_bytes(raw); receipt.write_text('{"uid":7}', encoding='utf-8')
            with self.assertRaises(ValueError): server_entry.migrate_formal_save(root, 'wrong')
            self.assertEqual(account.read_bytes(), raw)
            result = json.loads(server_entry.migrate_formal_save(root, hashlib.sha256(raw).hexdigest()))
            self.assertTrue(result['changed'])
            saved = account.read_bytes(); metadata = json.loads(receipt.read_bytes())
            self.assertEqual(metadata['uid'], 7)
            self.assertEqual(metadata['sha256'], hashlib.sha256(saved).hexdigest())
            self.assertEqual(json.loads(server_entry.inspect_save(saved))['status'], 'ok')

    def test_receipt_replace_failure_restores_account(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); (root / 'formal-data').mkdir()
            account = root / 'formal-data/account.json'; receipt = root / 'formal-import.json'
            raw = json.dumps({'schema': 1, 'uid': 7, 'main': {},
                              'stage_list': [{'is_done': True}]}).encode()
            previous_receipt = b'{"uid":7}'
            account.write_bytes(raw); receipt.write_bytes(previous_receipt)
            real_replace = server_entry.os.replace
            def fail_receipt(source, target):
                if Path(target) == receipt: raise OSError('injected')
                return real_replace(source, target)
            with patch.object(server_entry.os, 'replace', side_effect=fail_receipt):
                with self.assertRaises(OSError):
                    server_entry.migrate_formal_save(root, hashlib.sha256(raw).hexdigest())
            self.assertEqual(account.read_bytes(), raw)
            self.assertEqual(receipt.read_bytes(), previous_receipt)
    def test_known_issue_is_reported_without_modifying_bytes(self):
        raw = json.dumps({'schema': 1, 'uid': 7, 'main': {},
                          'stage_list': [{'is_done': True}]}).encode()
        before = raw[:]
        result = json.loads(server_entry.inspect_save(raw))
        self.assertEqual(result['uid'], 7)
        self.assertEqual(result['status'], 'needs_migration')
        self.assertIn('first-login-v1', result['issues'])
        self.assertEqual(raw, before)

    def test_unknown_policy_is_rejected(self):
        raw = json.dumps({'schema': 1, 'uid': 7, 'main': {}, 'is_first_login': False,
                          'mission_runtime': {'schema': 1, 'source_policy': 'unknown'}}).encode()
        self.assertEqual(json.loads(server_entry.inspect_save(raw))['status'], 'error')

    def test_valid_account_is_silent(self):
        raw = json.dumps({'schema': 1, 'uid': 7, 'main': {}, 'is_first_login': False}).encode()
        self.assertEqual(json.loads(server_entry.inspect_save(raw))['status'], 'ok')
