"""Tests for Sakura Samsara Cycle 4 StoryType=2 branch storylines."""
import copy
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from types import ModuleType
import unittest
from unittest.mock import patch

from packager.core import BuildError
from packager import sakura_cycle4_branches
import server19_editor_progress as editor

SRC = Path(__file__).resolve().parents[1]
WORK_RUNTIME = SRC.parents[1] / 'work/save-compat-test-20261206/build/runtime'
TABLES_DIR = SRC.parents[1] / 'work/save-compat-test-20261206/build/client-tables'


def _load_openworld_and_stage():
    stage_spec = importlib.util.spec_from_file_location('_branch_test_stage', SRC / 'server19_stage.py')
    stage_mod = importlib.util.module_from_spec(stage_spec)
    proto_mod = ModuleType('server19_protocol')
    prog_mod = ModuleType('server19_player_progression')
    with patch.dict(sys.modules, {'server19_protocol': proto_mod,
                                  'server19_player_progression': prog_mod}):
        stage_spec.loader.exec_module(stage_mod)

    commissions = ModuleType('server19_commissions')
    commissions.REQUESTS = frozenset()
    cooking = ModuleType('server19_cooking')
    cooking.REQUESTS = frozenset()
    missions = ModuleType('server19_missions')
    class _Rejected(Exception):
        pass
    missions._Rejected = _Rejected
    missions._preflight = lambda account, reward: None
    commissions.missions = missions

    ow_spec = importlib.util.spec_from_file_location('_branch_test_openworld', SRC / 'server19_openworld.py')
    ow_mod = importlib.util.module_from_spec(ow_spec)
    with patch.dict(sys.modules, {
        'server19_stage': stage_mod,
        'server19_commissions': commissions,
        'server19_cooking': cooking,
        'server19_missions': missions,
    }):
        ow_spec.loader.exec_module(ow_mod)
    return ow_mod, stage_mod, missions


def _synthetic_base_catalog():
    rewards = {
        '965022': {'exp': 0, 'scoin': 0, 'hcoin': 0, 'stamina': 0, 'skill_point': 0,
                   'friends_point': 0, 'duty_point': 0,
                   'item_list': [{'id': 20053, 'level': 15, 'num': 1},
                                 {'id': 30020, 'level': 15, 'num': 1},
                                 {'id': 7033, 'level': 0, 'num': 3}]},
        '965023': {'exp': 0, 'scoin': 0, 'hcoin': 0, 'stamina': 0, 'skill_point': 0,
                   'friends_point': 0, 'duty_point': 0,
                   'item_list': [{'id': 10211, 'level': 0, 'num': 3},
                                 {'id': 2005, 'level': 0, 'num': 50},
                                 {'id': 8003, 'level': 0, 'num': 1}]},
        '965024': {'exp': 0, 'scoin': 0, 'hcoin': 0, 'stamina': 0, 'skill_point': 0,
                   'friends_point': 0, 'duty_point': 0,
                   'item_list': [{'id': 10211, 'level': 0, 'num': 3},
                                 {'id': 5552, 'level': 0, 'num': 9},
                                 {'id': 8003, 'level': 0, 'num': 1}]},
        '965050': {'exp': 0, 'scoin': 0, 'hcoin': 0, 'stamina': 0, 'skill_point': 0,
                   'friends_point': 0, 'duty_point': 0,
                   'item_list': [{'id': 5591, 'level': 0, 'num': 15},
                                 {'id': 5552, 'level': 0, 'num': 9},
                                 {'id': 8003, 'level': 0, 'num': 1}]},
    }
    stories = []
    cycles = [
        (1, list(range(101, 112)), 0),
        (2, list(range(201, 208)), 111),
        (3, list(range(301, 309)), 207),
        (4, list(range(401, 412)), 308),
    ]
    for cyc, ids, prev_end in cycles:
        for idx, sid in enumerate(ids):
            pre = [prev_end] if idx == 0 else [ids[idx - 1]]
            rid = 950000 + sid
            area = 102 if 408 <= sid <= 411 else 101
            items = []
            if 401 <= sid <= 411:
                num = 4 if sid <= 404 else 5 if sid <= 407 else 6
                items = [{'id': 5591, 'level': 0, 'num': num}]
            rewards[str(rid)] = {
                'exp': 0, 'scoin': 1000, 'hcoin': 0, 'stamina': 0,
                'skill_point': 0, 'friends_point': 0, 'duty_point': 0,
                'item_list': items,
            }
            stories.append({
                'StoryID': sid,
                'Cycle': cyc,
                'StoryArea': area,
                'StoryType': 1,
                'PreStory': pre,
                'MaxCount': 2 if sid == 308 else 1,
                'HuntRewardEXp': 0,
                'HuntRewardItem': rid,
            })
    return {
        'cycle': {'cycle': 1, 'level': 16, 'endstory': 111, 'finishreward': 965022},
        'cycle_reward': copy.deepcopy(rewards['965022']),
        'second_cycle': {'cycle': 2, 'level': 30, 'needstory': 111, 'endstory': 207, 'finishreward': 965023},
        'second_cycle_reward': copy.deepcopy(rewards['965023']),
        'third_cycle': {'cycle': 3, 'level': 35, 'needstory': 207, 'endstory': 308, 'finishreward': 965024},
        'third_cycle_reward': copy.deepcopy(rewards['965024']),
        'fourth_cycle': {'cycle': 4, 'level': 42, 'needstory': 308, 'endstory': 411, 'finishreward': 965050},
        'fourth_cycle_reward': copy.deepcopy(rewards['965050']),
        'stories': stories,
        'rewards': rewards,
    }


def _add_branch_entries(catalog):
    out = copy.deepcopy(catalog)
    for rid, scoin in zip(range(950451, 950458), (21000, 20000, 21000, 22000, 23000, 24000, 25000)):
        out['rewards'][str(rid)] = {
            'exp': 0, 'scoin': scoin, 'hcoin': 0, 'stamina': 0,
            'skill_point': 0, 'friends_point': 0, 'duty_point': 0,
            'item_list': [{'id': 5591, 'level': 0, 'num': 8}],
        }
    for sid in sakura_cycle4_branches.BRANCH_STORY_IDS:
        step = sid % 1000
        out['stories'].append({
            'StoryID': sid,
            'StorySeriesID': 999 + (sid - 100000) // 1000,
            'StorySeriesStep': step,
            'Cycle': 4,
            'StoryArea': 101,
            'StoryType': 2,
            'PreStory': [411] if step == 1 else [sid - 1],
            'MaxCount': 1,
            'HuntRewardEXp': 0,
            'HuntRewardItem': 950450 + step,
        })
    return out


class SakuraCycle4BranchesTests(unittest.TestCase):
    def setUp(self):
        self.ow, self.stage, self.missions = _load_openworld_and_stage()
        self.base_catalog = _synthetic_base_catalog()
        self.branch_catalog = _add_branch_entries(self.base_catalog)

    def test_configure_accepts_37_and_58_stories_and_rejects_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            p37 = tmp_path / 'cat37.json'
            p37.write_text(json.dumps(self.base_catalog), encoding='utf-8')
            self.ow.configure(p37)
            self.assertEqual(len(self.ow._CATALOG['stories']), 37)

            p58 = tmp_path / 'cat58.json'
            p58.write_text(json.dumps(self.branch_catalog), encoding='utf-8')
            self.ow.configure(p58)
            self.assertEqual(len(self.ow._CATALOG['stories']), 58)

            # Tamper PreStory
            bad_pre = copy.deepcopy(self.branch_catalog)
            bad_pre['stories'][37]['PreStory'] = [410]
            p_bad = tmp_path / 'bad_pre.json'
            p_bad.write_text(json.dumps(bad_pre), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Story ordering changed'):
                self.ow.configure(p_bad)

            # Tamper item_list
            bad_item = copy.deepcopy(self.branch_catalog)
            bad_item['rewards']['950451']['item_list'] = [{'id': 5591, 'level': 0, 'num': 99}]
            p_bad_item = tmp_path / 'bad_item.json'
            p_bad_item.write_text(json.dumps(bad_item), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Additional story items require audit'):
                self.ow.configure(p_bad_item)

            # Tamper StoryType
            bad_type = copy.deepcopy(self.branch_catalog)
            bad_type['stories'][37]['StoryType'] = 1
            p_bad_type = tmp_path / 'bad_type.json'
            p_bad_type.write_text(json.dumps(bad_type), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Story ordering changed'):
                self.ow.configure(p_bad_type)

    def test_all_three_branch_lines_protocol_flow_and_wire_encoding(self):
        areas = ModuleType('server19_sakura_areas')
        areas.state = lambda *args: []
        areas.enter = lambda *args: True

        proto_mod = None
        schema_src = WORK_RUNTIME / 'server19_protocol_schema.json'
        if schema_src.is_file():
            with tempfile.TemporaryDirectory() as ptmp:
                (Path(ptmp) / 'server19_protocol_schema.json').write_bytes(schema_src.read_bytes())
                spec = importlib.util.spec_from_file_location('_branch_test_proto', SRC / 'server19_protocol.py')
                # protocol.py locates schema via __file__, so copy script alongside schema in ptmp
                (Path(ptmp) / 'server19_protocol.py').write_bytes((SRC / 'server19_protocol.py').read_bytes())
                spec = importlib.util.spec_from_file_location('_branch_test_proto', Path(ptmp) / 'server19_protocol.py')
                proto_mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(proto_mod)

        with tempfile.TemporaryDirectory() as tmp:
            cat_path = Path(tmp) / 'cat58.json'
            cat_path.write_text(json.dumps(self.branch_catalog), encoding='utf-8')
            self.ow.configure(cat_path)
            acct_path = Path(tmp) / 'account.json'
            mainline_before_411 = (list(range(101, 112)) + list(range(201, 208))
                                   + list(range(301, 309)) + list(range(401, 411)))
            account = {
                'schema': 1, 'uid': 99999,
                'main': {'level': 50, 'scoin': 0, 'hcoin': 0, 'equipment_size_limit': 100},
                'avatar_list': [{'avatar_id': 101, 'star': 1}],
                'material_list': [],
                'openworld_data': {
                    'cycle': 4,
                    'finish_story_id_list': list(mainline_before_411),
                },
            }
            acct_path.write_text(json.dumps(account), encoding='utf-8')
            granted = []

            def fake_grant(acc, drops):
                granted.append(dict(drops))
                for (iid, _lv), count in drops.items():
                    row = next((m for m in acc['material_list'] if m['id'] == iid), None)
                    if row is None:
                        acc['material_list'].append({'id': iid, 'num': count})
                    else:
                        row['num'] += count

            with patch.dict(sys.modules, {'server19_sakura_areas': areas, 'server19_missions': self.missions}), \
                 patch.object(self.ow, '_COMMISSIONS', None), \
                 patch.object(self.ow, '_COOKING', None), \
                 patch.object(self.stage, '_grant_drops', side_effect=fake_grant):
                def req(name, **values):
                    rsp_name, result = self.ow.response(name, account, values, account_path=acct_path)
                    if proto_mod is not None:
                        proto_mod.decode_message(rsp_name, proto_mod.encode_message(rsp_name, result))
                    return result

                # Before 411 is finished, all branch roots must be blocked (retcode=3)
                for root_id in (101001, 102001, 103001):
                    self.assertEqual(req('AcceptOpenworldStoryReq', story_id=root_id)['retcode'], 3)

                # Finish 411
                account['openworld_data']['finish_story_id_list'].append(411)
                acct_path.write_text(json.dumps(account), encoding='utf-8')

                # Concurrent acceptance of all 3 branch roots after 411
                for root_id in (101001, 102001, 103001):
                    self.assertEqual(req('AcceptOpenworldStoryReq', story_id=root_id)['retcode'], 0)
                self.assertEqual(
                    [r['story_id'] for r in account['openworld_data']['cur_story_list']],
                    [101001, 102001, 103001],
                )
                # Sequenced next steps still blocked until predecessor claimed
                self.assertEqual(req('AcceptOpenworldStoryReq', story_id=101002)['retcode'], 3)

                # Complete step 1 of each branch + step 2..7 across all 3 series
                expected_scoin = 0
                expected_5591 = 0
                for step in range(1, 8):
                    step_scoin = 21000 if step == 1 else (18000 + step * 1000)
                    for base_id in (101000, 102000, 103000):
                        sid = base_id + step
                        if step > 1:
                            self.assertEqual(req('AcceptOpenworldStoryReq', story_id=sid)['retcode'], 0)
                        self.assertEqual(req('TakeOpenworldStoryRewardReq', story_id=sid)['retcode'], 1)
                        self.assertEqual(
                            req('SetOpenworldStoryProgressReq', story_id=sid, story_progress=1)['retcode'],
                            0,
                        )
                        rsp = req('TakeOpenworldStoryRewardReq', story_id=sid)
                        self.assertEqual(rsp['retcode'], 0)
                        self.assertEqual(len(rsp['reward_list']), 1)
                        self.assertEqual(rsp['reward_list'][0]['scoin'], step_scoin)
                        self.assertEqual(rsp['reward_list'][0]['item_list'], [{'id': 5591, 'level': 0, 'num': 8}])
                        expected_scoin += step_scoin
                        expected_5591 += 8

                        # Idempotent replay yields empty reward_list without changing balance
                        before_scoin = account['main']['scoin']
                        replay = req('TakeOpenworldStoryRewardReq', story_id=sid)
                        self.assertEqual(replay, {'retcode': 0, 'reward_list': []})
                        self.assertEqual(account['main']['scoin'], before_scoin)

                self.assertEqual(account['main']['scoin'], expected_scoin)
                mat_5591 = next(m['num'] for m in account['material_list'] if m['id'] == 5591)
                self.assertEqual(mat_5591, expected_5591)
                self.assertEqual(len(granted), 21)
                for sid in sakura_cycle4_branches.BRANCH_STORY_IDS:
                    self.assertIn(sid, account['openworld_data']['finish_story_id_list'])
                    self.assertIn(str(sid), account['openworld_runtime']['receipts'])

    def test_editor_progress_preserves_type2_branches(self):
        mainline = (list(range(101, 112)) + list(range(201, 208))
                    + list(range(301, 309)) + list(range(401, 412)))
        receipts = {str(i): {'reward': {'scoin': 10}} for i in mainline + [101001, 102001]}
        source = {
            'main': {'level': 80, 'scoin': 0, 'hcoin': 0},
            'stage_list': [],
            'stage_runtime': {'schema': 1, 'active': None, 'settlements': []},
            'openworld_data': {
                'cycle': 4,
                'finish_story_id_list': mainline + [101001],
                'cur_story_list': [{'story_id': 102001, 'story_progress': 0}],
            },
            'openworld_runtime': {
                'schema': 1, 'active': None, 'avatars': [],
                'receipts': receipts,
                'cycle_receipts': {'1': {'reward': {}}, '2': {'reward': {}}, '3': {'reward': {}}},
            },
        }
        edited, _ = editor.apply(source, {'sakura': self.branch_catalog},
                                 {'op': 'sakura_set_part', 'cycle': 4, 'story_id': 410})
        finished = edited['openworld_data']['finish_story_id_list']
        self.assertIn(101001, finished)
        self.assertNotIn(410, finished)
        self.assertNotIn(411, finished)
        self.assertEqual(edited['openworld_data']['cur_story_list'], [{'story_id': 102001, 'story_progress': 0}])

    def test_unblock_lua_is_idempotent_and_strict(self):
        sample_lf = (b'level.foo = function () end\n'
                     + sakura_cycle4_branches.MARKER
                     + sakura_cycle4_branches.DEFERRED_GUARD
                     + b'\tlocal t = {}\nend\n')
        unblocked = sakura_cycle4_branches.unblock_lua(sample_lf)
        self.assertNotIn(b'Type2 story support is deferred', unblocked)
        self.assertNotIn(b'do return end', unblocked)
        self.assertEqual(unblocked.count(sakura_cycle4_branches.MARKER), 1)
        # Idempotent second call
        self.assertEqual(sakura_cycle4_branches.unblock_lua(unblocked), unblocked)

        # CRLF guard variant
        sample_crlf = (b'level.foo = function () end\r\n'
                       + sakura_cycle4_branches.MARKER
                       + sakura_cycle4_branches.DEFERRED_GUARD_CRLF
                       + b'\tlocal t = {}\r\nend\r\n')
        unblocked_crlf = sakura_cycle4_branches.unblock_lua(sample_crlf)
        self.assertNotIn(b'Type2 story support is deferred', unblocked_crlf)

        # Missing marker fails closed
        with self.assertRaises(BuildError):
            sakura_cycle4_branches.unblock_lua(b'level.foo = function () end\n')

        # Duplicate marker fails closed
        with self.assertRaises(BuildError):
            sakura_cycle4_branches.unblock_lua(sample_lf + b'\n' + sakura_cycle4_branches.MARKER)


if __name__ == '__main__':
    unittest.main()
