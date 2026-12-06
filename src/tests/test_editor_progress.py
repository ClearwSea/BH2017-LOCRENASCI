import copy
import importlib.util
from pathlib import Path
import sys
from types import ModuleType
import unittest
from unittest.mock import patch
import server19_editor_progress as editor
import server19_editor_templates as templates


def load_source(name, modules):
    path = Path(__file__).resolve().parents[1] / (name + '.py')
    spec = importlib.util.spec_from_file_location('_editor_test_' + name, path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)
    return module


stage = load_source('server19_stage', {'server19_protocol': ModuleType('server19_protocol'),
                                      'server19_player_progression': ModuleType('server19_player_progression')})
missions = ModuleType('server19_missions')
missions._confirmed_wins = lambda account: set()
commissions = ModuleType('server19_commissions'); commissions.REQUESTS = frozenset()
cooking = ModuleType('server19_cooking'); cooking.REQUESTS = frozenset()
areas = ModuleType('server19_sakura_areas'); areas.state = lambda *args: []
service = load_source('server19_openworld', {'server19_stage': stage,
                      'server19_commissions': commissions, 'server19_cooking': cooking})
endless = load_source('server19_endless', {'server19_stage': stage,
                      'server19_protocol': ModuleType('server19_protocol')})


def row(i, pre=(), stars=0, difficulty=1, kind='story', chapter=1):
    return dict(id=i, chapterId=chapter, difficulty=difficulty, unlockPlayerLevel=1,
                unlockStarNum=stars, maxProgress=1, preLevelID=list(pre), challengeList=[{}, {}, {}], kind=kind)


def base():
    return {'main': {'level': 80, 'scoin': 123, 'hcoin': 12}, 'stage_list': [],
            'stage_runtime': {'schema': 1, 'active': None, 'settlements': []},
            'mission_runtime': {'claimed_ids': [987]}, 'unknown': {'keep': True}}


def unvisited_template(level):
    catalog = {'playerleveldata': [{'level': 1, 'stamina': 80}],
               'avatardata': [{'avatarID': 101, 'unlockStar': 1, 'initialWeapon': 20001}]}
    account = templates.create(catalog, 'starter', uid=43210)
    account['main']['level'] = level
    return account


class EditorProgressTests(unittest.TestCase):
    def setUp(self):
        self.catalog = {'stages': [row(1), row(2, [1]), row(3, [2], 4)], 'abyss_floors': 33}

    def test_unlock_and_star_gate(self):
        original = base(); before = copy.deepcopy(original)
        edited, _ = editor.apply(original, self.catalog, {'op': 'story_unlock', 'stage_id': 3})
        self.assertEqual(original, before)
        records = {r['id']: r for r in edited['stage_list']}
        self.assertEqual(set(records), {1, 2})
        self.assertTrue(records[1]['is_done'] and records[2]['is_done'])
        self.assertEqual(sum(len(r['challenge_index_list']) for r in records.values()), 4)
        self.assertEqual(edited['stage_runtime']['settlements'], [])
        self.assertEqual(edited['mission_runtime'], original['mission_runtime'])
        configs = {r['id']: r for r in self.catalog['stages']}
        with patch.dict(sys.modules, {'server19_missions': missions}), \
             patch.object(stage, 'stage_config', side_effect=lambda i: configs[i]), \
             patch.object(missions, '_confirmed_wins', return_value=set()):
            self.assertEqual(stage.chapter_star_count(edited, 1, 1), 4)
            records[1]['challenge_index_list'] = []
            self.assertEqual(stage.chapter_star_count(edited, 1, 1), 1)

    def test_preserve_existing_target_and_later(self):
        source = base()
        source['stage_list'] = [{'id': 3, 'is_done': True, 'progress': 1, 'challenge_index_list': [0]},
                                {'id': 88, 'opaque': 42}]
        edited, _ = editor.apply(source, self.catalog, {'op': 'story_unlock', 'stage_id': 3})
        self.assertEqual(edited['stage_list'][:2], source['stage_list'])

    def test_real_win_count(self):
        source = base()
        source['stage_list'] = [{'id': 1, 'is_done': True, 'progress': 1, 'challenge_index_list': [0, 2]}]
        with patch.dict(sys.modules, {'server19_missions': missions}), \
             patch.object(stage, 'stage_config', return_value=self.catalog['stages'][0]), \
             patch.object(missions, '_confirmed_wins', return_value={1}):
            self.assertEqual(stage.chapter_star_count(source, 1, 1), 2)

    def test_max_stars_scoped_no_claim(self):
        catalog = {'stages': [row(1), row(2, difficulty=2), row(3, kind='extra')]}
        source = base()
        edited, _ = editor.apply(source, catalog, {'op': 'story_max_stars', 'chapter_id': 1, 'difficulty': 1, 'kind': 'story'})
        self.assertEqual([r['id'] for r in edited['stage_list']], [1])
        self.assertEqual(edited['stage_list'][0]['challenge_index_list'], [0, 1, 2])
        self.assertEqual(edited['stage_runtime'], source['stage_runtime'])
        self.assertEqual(edited['mission_runtime'], source['mission_runtime'])

    def test_extra_story_uses_navigation_chapter_not_native_zero(self):
        first, second = row(20, chapter=0, kind='extra'), row(21, chapter=0, kind='extra')
        first['editor_chapter_id'], second['editor_chapter_id'] = 1, 2
        catalog = {'stages': [first, second]}
        edited, _ = editor.apply(base(), catalog, {'op': 'story_max_stars', 'chapter_id': 1,
                                                  'difficulty': 1, 'kind': 'extra'})
        self.assertEqual([r['id'] for r in edited['stage_list']], [20])

    def fixture(self):
        source = base()
        source['openworld_data'] = {'cycle': 1, 'finish_story_id_list': [101, 102],
             'cur_story_list': [], 'servant_level': 0, 'spawn_point': 'client-owned'}
        source['openworld_runtime'] = {'schema': 1, 'active': None, 'avatars': [],
             'receipts': {'101': {'reward': {'scoin': 10}}, '102': {'reward': {'scoin': 10}}},
             'cycle_receipts': {'1': {'reward': {}}}, 'area_teams': [1]}
        catalog = {'sakura': {'cycle': {'level': 16}, 'stories': [
            {'StoryID': 101, 'Cycle': 1, 'PreStory': [0], 'MaxCount': 1},
            {'StoryID': 102, 'Cycle': 1, 'PreStory': [101], 'MaxCount': 1},
            {'StoryID': 103, 'Cycle': 1, 'PreStory': [102], 'MaxCount': 1}]}}
        return source, catalog

    def test_rewind_and_replay(self):
        source, catalog = self.fixture()
        edited, _ = editor.apply(source, catalog, {'op': 'sakura_set_part', 'cycle': 1, 'story_id': 102})
        self.assertEqual(edited['openworld_data']['finish_story_id_list'], [101])
        self.assertEqual(edited['openworld_runtime']['receipts'], source['openworld_runtime']['receipts'])
        self.assertEqual(edited['openworld_runtime']['cycle_receipts'], source['openworld_runtime']['cycle_receipts'])
        edited['openworld_data']['cur_story_list'] = [{'story_id': 102, 'story_progress': 0}]
        with patch.dict(sys.modules, {'server19_sakura_areas': areas}), \
             patch.object(service, '_CATALOG', catalog['sakura']), patch.object(service, '_COMMISSIONS', None), \
             patch.object(service, '_COOKING', None), patch.object(areas, 'state', return_value=[]):
            self.assertEqual(service._handle('TakeOpenworldStoryRewardReq', edited, {'story_id': 102}), {'retcode': 1})
            edited['openworld_data']['cur_story_list'][0]['story_progress'] = 1
            response = service._handle('TakeOpenworldStoryRewardReq', edited, {'story_id': 102})
        self.assertEqual(response, {'retcode': 0, 'reward_list': []})
        self.assertEqual(edited['openworld_data']['finish_story_id_list'], [101, 102])
        self.assertEqual(edited['openworld_data']['cur_story_list'], [])
        self.assertEqual(edited['main'], source['main'])
        self.assertEqual(edited['openworld_runtime']['receipts'], source['openworld_runtime']['receipts'])

    def test_sakura_initializes_unvisited_template(self):
        _, catalog = self.fixture()
        catalog['sakura']['second_cycle'] = {'level': 30, 'needstory': 103}
        catalog['sakura']['stories'].append(
            {'StoryID': 201, 'Cycle': 2, 'PreStory': [103], 'MaxCount': 1})
        op = {'op': 'sakura_set_part', 'cycle': 2, 'story_id': 201}
        source = unvisited_template(30)
        before = copy.deepcopy(source)
        with patch.dict(sys.modules, {'server19_sakura_areas': areas, 'server19_openworld': service}), \
             patch.object(service, '_CATALOG', catalog['sakura']):
            defaults = service._world({})
            runtime = service._runtime({})
            for fields in ({}, {'openworld_data': defaults}, {'openworld_runtime': runtime}):
                with self.subTest(existing=tuple(fields)):
                    edited, _ = editor.apply(dict(source, **fields), catalog, op)
                    expected = dict(defaults, cycle=2, finish_story_id_list=[101, 102, 103])
                    self.assertEqual(edited['openworld_data'], expected)
                    self.assertEqual(edited['openworld_runtime'], runtime)
                    self.assertEqual(edited['openworld_editor_skipped'], [101, 102, 103])
                    self.assertEqual(service._handle('GetOpenworldReq', edited, {}),
                                     dict(expected, retcode=0, data_type=0))
                    self.assertEqual(service._handle('AcceptOpenworldStoryReq', edited, {'story_id': 201}),
                                     {'retcode': 0})
                    self.assertEqual(edited['openworld_data']['cur_story_list'],
                                     [{'story_id': 201, 'story_progress': 0}])
            with self.assertRaisesRegex(ValueError, '舰长等级不足'):
                editor.apply(unvisited_template(29), catalog, op)
            active = dict(runtime, active={'area_id': 101})
            with self.assertRaisesRegex(ValueError, '离开轮回地图'):
                editor.apply(dict(source, openworld_runtime=active), catalog, op)
        self.assertEqual(source, before)

    def test_legacy_unknown_reward_rewind_rejected(self):
        source, catalog = self.fixture(); del source['openworld_runtime']['receipts']['102']
        before = copy.deepcopy(source)
        with self.assertRaisesRegex(ValueError, '缺少领奖记录'):
            editor.apply(source, catalog, {'op': 'sakura_set_part', 'cycle': 1, 'story_id': 102})
        self.assertEqual(source, before)

    def test_editor_skipped_can_revisit(self):
        source, catalog = self.fixture()
        source['openworld_data']['finish_story_id_list'] = [101]
        del source['openworld_runtime']['receipts']['102']
        forward, _ = editor.apply(source, catalog, {'op': 'sakura_set_part', 'cycle': 1, 'story_id': 103})
        self.assertEqual(forward['openworld_editor_skipped'], [102])
        back, _ = editor.apply(forward, catalog, {'op': 'sakura_set_part', 'cycle': 1, 'story_id': 102})
        self.assertNotIn('102', back['openworld_runtime']['receipts'])

    def test_legacy_cycle_claim_without_receipt_is_not_replayed(self):
        source, catalog = self.fixture()
        source['openworld_data']['has_take_finish_reward_cycle'] = 1
        source['openworld_runtime']['cycle_receipts'] = {}
        with self.assertRaisesRegex(ValueError, '结算奖励缺少回执'):
            editor.apply(source, catalog, {'op': 'sakura_set_part', 'cycle': 1, 'story_id': 102})

    def test_abyss_preserves_claims(self):
        source = base()
        source['endless_runtime'] = {'begin': 100, 'end': 300, 'group': 2, 'progress': 10,
             'max_progress': 20, 'progress_time': 100, 'active': None, 'claimed_floors': [1, 2, 3]}
        edited, _ = editor.apply(source, self.catalog, {'op': 'abyss_set', 'group': 3, 'floor': 5}, now=200)
        self.assertEqual(edited['endless_runtime']['progress'], 4)
        self.assertEqual(edited['endless_runtime']['max_progress'], 20)
        self.assertEqual(edited['endless_runtime']['claimed_floors'], [1, 2, 3])
        before = copy.deepcopy(source)
        with self.assertRaises(ValueError):
            editor.apply(source, self.catalog, {'op': 'abyss_set', 'group': 3, 'floor': 34}, now=200)
        self.assertEqual(source, before)

    def test_abyss_initializes_unvisited_template_and_rolls_over(self):
        source = unvisited_template(25)
        before = copy.deepcopy(source)
        op = {'op': 'abyss_set', 'group': 3, 'floor': 5}
        now = 1796630400  # 2026-12-07 16:00 Asia/Shanghai
        begin, end = endless.calendar(now)
        runtime_catalog = {'floors': 33, 'item_ids': [70001, 70016]}
        with patch.dict(sys.modules, {'server19_endless': endless}), \
             patch.object(endless, 'CATALOG', runtime_catalog):
            defaults = endless.state(copy.deepcopy(source), now)
            expected = dict(defaults, group=3, progress=4, max_progress=4, progress_time=now)
            edited, _ = editor.apply(source, self.catalog, op, now=now)
            self.assertEqual(edited['endless_runtime'], expected)
            self.assertEqual((expected['begin'], expected['end']), (1796587200, 1796846400))
            self.assertNotIn('endless_rewards', edited)
            response = endless.data(edited, edited['endless_runtime'], now)
            self.assertEqual((response['group_level'], response['begin_time'], response['end_time']),
                             (3, begin, end))

            edited['endless_runtime']['claimed_floors'] = [1]
            previous = copy.deepcopy(edited)
            rolled, _ = editor.apply(edited, self.catalog, op, now=end)
            next_defaults = endless.state(copy.deepcopy(source), end)
            self.assertEqual(rolled['endless_runtime'],
                             dict(next_defaults, group=3, progress=4, max_progress=4, progress_time=end))
            self.assertEqual([r['begin_time'] for r in rolled['endless_rewards']], [begin])
            self.assertEqual(edited, previous)

            edited['endless_runtime']['active'] = {'team': [101]}
            for timestamp in (now, end):
                with self.subTest(timestamp=timestamp), self.assertRaisesRegex(ValueError, '结束深渊战斗'):
                    editor.apply(edited, self.catalog, op, now=timestamp)
            with self.assertRaisesRegex(ValueError, '25 级'):
                editor.apply(unvisited_template(24), self.catalog, op, now=now)
        self.assertEqual(source, before)

    def test_starter_template_uid_and_first_login_are_explicit(self):
        catalog = {'playerleveldata': [{'level': 1, 'stamina': 80}],
                   'avatardata': [{'avatarID': 101, 'unlockStar': 1, 'initialWeapon': 20001}]}
        starter = templates.create(catalog, 'starter', uid=43210)
        first = templates.create(catalog, 'starter_first_login', uid=43211)
        self.assertEqual((starter['uid'], first['uid']), (43210, 43211))
        self.assertEqual((starter['is_first_login'], first['is_first_login']), (False, True))
        self.assertEqual(starter['stage_list'][0]['progress'], 0)
        self.assertEqual(starter['guide_id_list'], [])
        first['avatar_list'][0]['level'] = 9
        self.assertEqual(starter['avatar_list'][0]['level'], 1)
        with self.assertRaises(ValueError):
            templates.create(catalog, 'starter', uid=0)

    def test_full_level_and_story_edits_close_chapter1_mission_chain(self):
        stages = [row(10100 + i, pre=[10100 + i - 1] if i > 1 else ()) for i in range(1, 31)]
        catalog = {
            'playerleveldata': [{'level': 1, 'stamina': 50, 'avatarLevelLimit': 15},
                                {'level': 80, 'stamina': 160, 'avatarLevelLimit': 80}],
            'avatardata': [{'avatarID': 101, 'unlockStar': 1, 'avatarFragmentID': 10101,
                            'skillList': [], 'initialWeapon': 20001, 'weaponBaseTypeList': [1]}],
            'avatarexdata': [],
            'dressdata': [],
            'weapondata': [{'ID': 20001, 'maxLv': 5, 'expType': 1, 'baseType': 1, 'cost': 1}],
            'equipmentleveldata': [{'level': 1, 'Type1': [0, 100]}],
            'avatarleveldata': [{'level': i, 'cost': 10} for i in range(1, 81)],
            'avatarfragmentdata': [{'ID': 10101, 'quantityLimit': 999}],
            'stages': stages,
            'tutorialdata': [{'id': 1010}, {'id': 9081}],
            'stagetutorialdata': [{'tutorialId': 10001}, {'tutorialId': 10002}],
        }
        starter_plain = templates.create(catalog, 'starter', uid=54320)
        self.assertEqual(starter_plain['guide_id_list'], [])
        full = templates.create(catalog, 'full_level', uid=54321)
        self.assertEqual(starter_plain['main']['equipment_size_limit'], 500)
        self.assertEqual(full['main']['equipment_size_limit'], 2080)
        self.assertEqual(full['guide_id_list'], [1010, 9081, 10001, 10002])
        self.assertEqual(full['mission_runtime']['source_policy'], 'deployed24_scoped_story_manual_claim')
        self.assertEqual(full['mission_runtime']['claimed_ids'], list(range(10001, 10031)))
        self.assertEqual(full['mission_runtime']['receipts'], [])

        account = {'main': {'level': 80, 'scoin': 0, 'hcoin': 0}, 'stage_list': [],
                   'stage_runtime': {'schema': 1, 'active': None, 'settlements': []},
                   'mission_runtime': {'schema': 1, 'source_policy': 'deployed24_scoped_story_manual_claim',
                                       'claimed_ids': [10001], 'receipts': [{'mission_id': 10001}]},
                   'mission_data': {'mission_list': [{'mission_id': 10007, 'status': 2, 'progress': 0}]}}
        unlocked, _ = editor.apply(account, {'stages': stages}, {'op': 'story_unlock', 'stage_id': 10108})
        self.assertEqual(unlocked['mission_runtime']['claimed_ids'], list(range(10001, 10008)))
        self.assertEqual(unlocked['mission_runtime']['receipts'], [{'mission_id': 10001}])
        self.assertEqual(unlocked['mission_data']['mission_list'], [])

        maxed, _ = editor.apply(unlocked, {'stages': stages},
                                {'op': 'story_max_stars', 'chapter_id': 1, 'difficulty': 1, 'kind': 'story'})
        self.assertEqual(maxed['mission_runtime']['claimed_ids'], list(range(10001, 10031)))
        self.assertEqual(maxed['mission_runtime']['receipts'], [{'mission_id': 10001}])


if __name__ == '__main__':
    unittest.main()
