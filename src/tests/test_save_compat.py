import copy
import json
from pathlib import Path
import unittest
import tempfile
import os
import sys
from unittest.mock import patch

import server19_save_compat as compat


class SaveCompatTest(unittest.TestCase):
    @unittest.skipUnless(os.environ.get('BH3_PROTOCOL_RUNTIME'), 'generated protocol data unavailable')
    def test_real_exboss_requests_on_memory_copy(self):
        protocol_dir = os.environ['BH3_PROTOCOL_RUNTIME']
        sys.path.insert(0, protocol_dir)
        try:
            import server19_protocol
        finally:
            sys.path.pop(0)
        import server19_exboss as ex
        sample = os.environ.get('BH3_LEGACY_SAVE_SAMPLE')
        if not sample or not Path(sample).is_file():
            self.skipTest('local read-only sample unavailable')
        path = Path(sample)
        raw = path.read_bytes()
        account = json.loads(raw)
        now = account['exboss_runtime']['begin'] + 60
        self.assertEqual(ex._handle('GetExBossScheduleReq', account, {}, now)['retcode'], 0)
        self.assertEqual(ex._handle('GetExBossInfoReq', account, {}, now)['retcode'], 0)
        self.assertEqual(path.read_bytes(), raw)
    def test_file_migration_backup_and_log(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); path = root / 'account.json'; log = root / 'events.jsonl'
            account = {'schema': 1, 'uid': 1, 'main': {},
                       'stage_list': [{'id': 10101, 'is_done': True}]}
            raw = json.dumps(account).encode(); path.write_bytes(raw)
            result = compat.migrate_file(path, backup_dir=root / 'backup', event_log_path=log)
            self.assertTrue(result['changed'])
            self.assertEqual((root / 'backup' / 'account.json').read_bytes(), raw)
            self.assertFalse(json.loads(path.read_bytes())['is_first_login'])
            self.assertEqual(json.loads(log.read_bytes())['event'], 'save_compat_migrated')
            self.assertFalse(compat.migrate_file(path)['changed'])
            self.assertEqual(list(root.glob('.save-compat-*')), [])

    def test_file_logging_failure_restores_original(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); path = root / 'account.json'
            raw = json.dumps({'schema': 1, 'uid': 1, 'main': {},
                              'stage_list': [{'is_done': True}]}).encode()
            path.write_bytes(raw)
            with self.assertRaises(OSError):
                compat.migrate_file(path, event_log_path=root / 'missing' / 'events.jsonl')
            self.assertEqual(path.read_bytes(), raw)
            self.assertEqual(list(root.glob('.save-compat-*')), [])

    def test_file_replace_failure_preserves_original(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); path = root / 'account.json'
            raw = json.dumps({'schema': 1, 'uid': 1, 'main': {},
                              'stage_list': [{'is_done': True}]}).encode()
            path.write_bytes(raw)
            with patch.object(compat.os, 'replace', side_effect=OSError('injected')):
                with self.assertRaises(OSError): compat.migrate_file(path)
            self.assertEqual(path.read_bytes(), raw)
            self.assertEqual(list(root.glob('.save-compat-*')), [])
    def test_real_legacy_exboss_read_only(self):
        sample = os.environ.get('BH3_LEGACY_SAVE_SAMPLE')
        if not sample or not Path(sample).is_file():
            self.skipTest('local read-only sample unavailable')
        path = Path(sample)
        raw = path.read_bytes()
        account = json.loads(raw)
        before = copy.deepcopy(account)
        candidate, changes = compat.migrate_account(account)
        compat.validate_inventory(candidate)
        self.assertEqual(account, before)
        self.assertEqual(path.read_bytes(), raw)
        self.assertIn(compat.EXBOSS, changes)
        self.assertEqual(candidate['save_compat']['legacy_exboss'], before['exboss_runtime'])
        self.assertEqual(len(candidate['exboss_runtime']['bosses']), 3)
        self.assertEqual(compat.inspect_account(candidate), ())

    def test_reject_nonempty_legacy_state(self):
        state = {'begin': compat.EPOCH, 'end': compat.EPOCH + compat.WEEK,
                 'active': None, 'enter_times': 0, 'claimed': [], 'bosses': {},
                 'locks': {}, 'attempts': [], 'pending': [123], 'rank_config': None}
        account = {'schema': 1, 'uid': 1, 'main': {'level': 80}, 'exboss_runtime': state}
        before = copy.deepcopy(account)
        with self.assertRaises(ValueError):
            compat.migrate(account)
        self.assertEqual(account, before)

    def test_no_exboss_is_unchanged(self):
        account = {'schema': 1, 'uid': 1, 'main': {'level': 80}}
        candidate, changes = compat.migrate(account)
        self.assertEqual(candidate, account)
        self.assertEqual(changes, ())
        self.assertIsNot(candidate, account)

    def test_inventory_rejects_duplicate_and_negative(self):
        account = {'schema': 1, 'uid': 1, 'main': {},
                   'weapon_list': [{'unique_id': 7}, {'unique_id': 7}]}
        with self.assertRaises(ValueError):
            compat.validate_inventory(account)
        account['weapon_list'] = []
        account['material_list'] = [{'id': 1, 'num': -1}]
        with self.assertRaises(ValueError):
            compat.validate_inventory(account)

    def test_login_and_venture_are_migrated_without_mutation(self):
        account = {'schema': 1, 'uid': 1, 'main': {'level': 40},
                   'stage_list': [{'id': 10101, 'is_done': True}],
                   'venture_state': {'day': '2020-01-01', 'task_ids': []},
                   'venture_offer_day': '2020-01-02', 'venture_offer_ids': []}
        before = copy.deepcopy(account)
        candidate, issues = compat.migrate_account(account)
        self.assertEqual(account, before)
        self.assertEqual(set(issues), {'first-login-v1', 'venture-residue-v1'})
        self.assertFalse(candidate['is_first_login'])
        self.assertEqual(candidate['save_compat']['legacy_venture_state'], before['venture_state'])
        self.assertEqual(compat.inspect_account(candidate), ())

    def test_ambiguous_login_and_unknown_policy_fail(self):
        account = {'schema': 1, 'uid': 1, 'main': {}}
        with self.assertRaises(ValueError): compat.inspect_account(account)
        account['is_first_login'] = False
        account['mission_runtime'] = {'schema': 1, 'source_policy': 'unknown'}
        with self.assertRaisesRegex(ValueError, 'Unknown runtime policy'): compat.inspect_account(account)

    def test_early_endless_defaults_and_ambiguous_claims(self):
        state = {'begin': 100, 'end': 200, 'group': 1, 'progress': 0,
                 'max_progress': 0, 'progress_time': 100, 'items': {}}
        account = {'schema': 1, 'uid': 1, 'main': {}, 'is_first_login': False,
                   'endless_runtime': state}
        candidate, issues = compat.migrate_account(account)
        self.assertIn('endless-missing-fields-v1', issues)
        self.assertEqual(candidate['endless_runtime']['claimed_floors'], [])
        self.assertEqual(compat.inspect_account(candidate), ())
        state.update(progress=1, max_progress=1)
        with self.assertRaises(ValueError): compat.migrate_account(account)

    def test_fragment_stacks_preserve_unknown_and_merge(self):
        account = {'schema': 1, 'uid': 1, 'main': {}, 'is_first_login': False,
                   'avatar_list': [{'avatar_id': 101, 'fragment': 4}],
                   'material_list': [{'id': 10101, 'num': 3}, {'id': 10101, 'num': 2},
                                     {'id': 999999, 'num': 7}]}
        result, issues = compat.migrate_account(account, now=compat.EPOCH)
        self.assertIn('fragment-stacks-v1', issues)
        self.assertEqual(result['avatar_list'][0]['fragment'], 9)
        self.assertEqual(result['material_list'], [{'id': 999999, 'num': 7}])
        self.assertEqual(account['avatar_list'][0]['fragment'], 4)
        self.assertEqual(compat.inspect_account(result, now=compat.EPOCH), ())

    def test_future_climate_is_archived_and_unbound(self):
        old = {'version': 1, 'begin': compat.EPOCH + 30 * 86400, 'seed': 1731}
        state = {'begin': 100, 'end': 200, 'group': 1, 'progress': 0,
                 'max_progress': 0, 'progress_time': 100, 'items': {},
                 **copy.deepcopy(compat.ENDLESS_DEFAULTS),
                 'display_temperature': 123, 'climate_opponents': []}
        account = {'schema': 1, 'uid': 1, 'main': {}, 'is_first_login': False,
                   'endless_climate': old, 'endless_runtime': state}
        result, issues = compat.migrate_account(account, now=compat.EPOCH)
        self.assertIn('climate-clock-rollback-v1', issues)
        self.assertEqual(result['save_compat']['legacy_climate'], old)
        self.assertNotIn('endless_climate', result)
        self.assertNotIn('display_temperature', result['endless_runtime'])
