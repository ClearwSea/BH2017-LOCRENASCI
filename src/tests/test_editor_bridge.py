import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
BRIDGE = ROOT / 'android-server-probe/app/src/main/python/editor_entry.py'


def source(name, path, modules):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(result)
    return result


class EditorBridgeTests(unittest.TestCase):
    def test_v17_catalog_exposes_native_validation_fields(self):
        bridge = source('_test_editor_catalog', BRIDGE, {})
        rows = {
            'avatardata': {'avatarID': 101, 'weaponBaseTypeList': [1], 'initialWeapon': 20001,
                           'avatarFragmentID': 5101, 'unlockStar': 1, 'skillList': [1011]},
            'avatarsubskilldata': {'avatarSubSkillId': 10111, 'skillId': 1011, 'maxLv': 10},
            'avatarexdata': {'avatarIDList': [101, 115]},
            'avatarfragmentdata': {'ID': 5101, 'quantityLimit': 100},
            'avatarleveldata': {'level': 1, 'cost': 10},
            'weapondata': {'ID': 20001, 'evoID': 20002, 'rarity': 1, 'maxRarity': 2, 'cost': 3},
            'stigmatadata': {'ID': 30001, 'canRefine': 0, 'baseType': 1, 'setID': 10},
            'equipmentleveldata': {'level': 1, 'Type1': [0, 10]},
            'playerleveldata': {'level': 1, 'avatarLevelLimit': 15},
            'materialdata': {'ID': 40001, 'quantityLimit': 999},
            'stages': {'id': 10101, 'editor_chapter_id': 1, 'unlockPlayerLevel': 2,
                       'editor_min_level': 3, 'unlockStarNum': 2, 'preLevelID': [10100],
                       'challengeList': [123]},
            'cabinleveldata': {'cabinType': 4, 'level': 2, 'playerLevelNeed': 10},
            'cabinextendgradedata': {'cabinType': 4, 'extendGrade': 2, 'cabinLevelMax': 3},
            'cabintechtreedata': {'Cabin': 4, 'UnlockAvatarID': 101, 'UnlockAvatarLevel': 10},
            'dressdata': {'dressID': 101, 'avatarIDList': [101]},
        }
        bridge.CATALOG = {name: [row] for name, row in rows.items()}
        bridge.CATALOG.update(textmap=[], material_presets=[], abyss_floors=33,
                              sakura={'cycle': {'cycle': 1, 'level': 16},
                                      'stories': [{'Cycle': 1, 'StoryID': 1, 'StoryType': 1,
                                                   'Name': 'Opening', 'StorySeriesStep': 1},
                                                  {'Cycle': 1, 'StoryID': 2, 'StoryType': 2}]})
        captain = ModuleType('server19_editor_captain')
        captain.limits = lambda a, c: {'level': {'min': 1, 'max': 80}}
        with patch.dict(sys.modules, {'server19_editor_captain': captain}):
            view = json.loads(bridge.load(None, '{"schema":1,"uid":33}'))
        for name, row in rows.items():
            self.assertEqual(view['catalog'][name], [row], name)
        self.assertEqual(view['catalog']['sakura'], {'cycle': {'cycle': 1, 'level': 16},
                                                    'stories': [{'Cycle': 1, 'StoryID': 1,
                                                                 'Name': 'Opening', 'StorySeriesStep': 1}]})
        self.assertEqual(view['catalog']['abyss_floors'], 33)
        self.assertEqual(set(view['capabilities']), {
            'captain', 'avatar', 'skill', 'costume', 'costume_all', 'equipment_add',
            'equipment_edit', 'equipment_delete', 'equipment_equip', 'equipment_exchange',
            'material', 'materials_batch', 'story_unlock', 'story_max_stars',
            'sakura_set_part', 'abyss_set', 'cabin', 'template',
        })

    def test_progress_alias_dispatches_to_real_backend_and_conflicts_fail(self):
        bridge = source('_test_editor_apply', BRIDGE, {})
        bridge.CATALOG = {'abyss_floors': 33}
        account = '{"schema":1,"uid":33,"main":{"level":1}}'
        with self.assertRaisesRegex(ValueError, '25 级'):
            bridge.apply(account, '{"type":"abyss_set","group":1,"floor":1}')
        with self.assertRaisesRegex(ValueError, 'Conflicting'):
            bridge.apply(account, '{"op":"captain","type":"template"}')

    def test_native_inventory_operations_round_trip_through_bridge(self):
        from test_server19_editor_inventory import fixture

        bridge = source('_test_editor_inventory_round_trip', BRIDGE, {})
        account, bridge.CATALOG = fixture()
        before = json.dumps(account)

        def apply(operation):
            nonlocal account
            account = json.loads(bridge.apply(json.dumps(account), json.dumps(operation)))

        apply({'op': 'avatar', 'avatar_id': 102, 'star': 0})
        self.assertEqual(account['avatar_list'][1]['star'], 0)
        apply({'op': 'avatar', 'avatar_id': 102, 'star': 1, 'fragment': 8,
               'touch_goodfeel': 30, 'stage_goodfeel': 40})
        apply({'op': 'skill', 'avatar_id': 102, 'skill_id': 12, 'sub_skill_id': 121, 'level': 5})
        avatar = account['avatar_list'][1]
        self.assertEqual([avatar[k] for k in ('star', 'fragment', 'touch_goodfeel', 'stage_goodfeel')],
                         [1, 8, 30, 40])
        self.assertEqual(avatar['skill_list'][0]['sub_skill_list'][0]['level'], 5)
        apply({'op': 'equipment_add', 'kind': 'weapon', 'id': 501})
        uid = account['weapon_list'][-1]['unique_id']
        apply({'op': 'equipment_edit', 'unique_id': uid, 'level': 2})
        apply({'op': 'equipment_equip', 'avatar_id': 102, 'slot': 1, 'unique_id': uid})
        apply({'op': 'equipment_delete', 'unique_id': 2})
        self.assertEqual(account['avatar_list'][1]['weapon_unique_id'], uid)
        self.assertEqual([(row['unique_id'], row['level']) for row in account['weapon_list']],
                         [(1, 1), (uid, 2)])
        apply({'op': 'material', 'id': 701, 'num': 50})
        apply({'op': 'materials_batch', 'items': [{'id': 701, 'num': 60}]})
        self.assertEqual(account['material_list'], [{'id': 701, 'num': 60}])
        self.assertEqual(account['unknown'], json.loads(before)['unknown'])

    def test_empty_backup_path_remains_none_through_bridge(self):
        calls = []
        store = ModuleType('server19_editor_store')
        store.save = lambda *args: calls.append(args) or 'saved'
        bridge = source('_test_editor_empty_backup', ROOT / 'android-server-probe/app/src/main/python/editor_entry.py',
                        {'server19_editor_store': store})
        context = SimpleNamespace(getFilesDir=lambda: SimpleNamespace(getAbsolutePath=lambda: 'editor-test-files'))
        with patch.dict(sys.modules, {'server19_editor_store': store}):
            self.assertEqual(bridge.save(context, '{"schema":1}', '', 'hash'), 'saved')
        self.assertIsNone(calls[0][2])

    def test_maxed_recommended_loadout_can_be_equipped_and_saved(self):
        from test_server19_editor_inventory import fixture
        import server19_editor_store as store

        bridge = source('_test_editor_recommended_loadout', BRIDGE, {})
        protocol = ModuleType('server19_protocol')
        stage = source('server19_stage', ROOT / 'server19_stage.py', {'server19_protocol': protocol})
        modules = {'server19_stage': stage, 'server19_protocol': protocol}
        affix = source('server19_stigmata_affix', ROOT / 'server19_stigmata_affix.py', modules)
        modules['server19_stigmata_affix'] = affix
        account, catalog = fixture()
        account.update(uid=33, schema=1)
        weapon = catalog['weapondata'][0]
        weapon.update(evoID=502, maxLv=5)
        catalog['weapondata'].append(dict(weapon, ID=502, evoID=0, maxLv=10))
        for slot in range(1, 4):
            root = dict(ID=610 + slot, evoID=620 + slot, maxLv=5, expType=1,
                        baseType=slot, cost=1, canRefine=1)
            catalog['stigmatadata'].extend((root, dict(root, ID=620 + slot, evoID=0, maxLv=10,
                                                      affixDefault=[0, 1, 0], affixTreeId=1)))
        bridge.CATALOG = catalog
        affix_tables = {
            'affixtreenode': [{'id': 1, 'nodeNumSingle': 1101, 'highQualityScore': 470,
                               'fallbackTimeCount': 10}],
            'affixlist': [{'level': 1, 'affixID': 7}],
        }

        with tempfile.TemporaryDirectory() as root, patch.dict(sys.modules, modules):
            root = Path(root)
            stage.TABLE_DIRECTORY = root
            for name, rows in affix_tables.items():
                (root / name).write_text(json.dumps(rows), encoding='utf-8')
            path = root / 'formal-data/account.json'
            path.parent.mkdir()
            path.write_text(json.dumps(account), encoding='utf-8')
            (root / 'formal-import.json').write_text('{"uid":33}', encoding='utf-8')
            _, expected_hash = store.read(path, root / 'formal-import.json')
            value = json.dumps(account)
            equips = []
            for slot, kind, identity in [(1, 'weapon', 501), (2, 'stigmata', 611),
                                         (3, 'stigmata', 612), (4, 'stigmata', 613)]:
                value = bridge.apply(value, json.dumps(dict(op='equipment_add', kind=kind,
                                                            id=identity, maxed=True, level=5)))
                added = json.loads(value)[kind + '_list'][-1]
                self.assertEqual((added['id'], added['level']), (identity + (1 if slot == 1 else 10), 10))
                if kind == 'stigmata':
                    self.assertIs(added['is_affix_identify'], True)
                    self.assertEqual(added['rune_list'][0]['rune_id'], 7)
                equips.append(dict(op='equipment_equip', avatar_id=101, slot=slot,
                                   unique_id=added['unique_id']))
            for operation in equips:
                value = bridge.apply(value, json.dumps(operation))
            context = SimpleNamespace(getFilesDir=lambda: SimpleNamespace(getAbsolutePath=lambda: str(root)))
            bridge.save(context, value, '', expected_hash)
            saved = json.loads(path.read_bytes())['avatar_list'][0]
            fields = ('weapon_unique_id', 'stigmata_unique_id_1', 'stigmata_unique_id_2', 'stigmata_unique_id_3')
            self.assertEqual([saved[field] for field in fields], [op['unique_id'] for op in equips])

    def test_repeated_load_uses_one_isolated_runtime_and_compact_catalog(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root); calls = []
            probe = ModuleType('probe_entry')
            probe.extract_runtime = lambda context: (calls.append('extract') or (root, root / 'runtime', 'sha'))
            portable = ModuleType('server19_portable')
            def configure(path):
                self.assertTrue(Path(path).is_dir())
                self.assertFalse((Path(path) / 'account.json').exists())
                calls.append('configure')
            portable.configure = configure
            stage = ModuleType('server19_stage')
            def table(name):
                if name == 'textmap':
                    return [{'ID': 'wanted', 'Text': '显示名称'}, {'ID': 'unused', 'Text': '无关文本'}]
                if name == 'avatardata':
                    return [{'avatarID': 101, 'fullName': 'wanted', 'unneeded': 'large data'}]
                return []
            stage._table = table
            progress = ModuleType('server19_editor_progress')
            progress.catalog_from_configured_runtime = lambda: {'stages': [], 'sakura': {'stories': []}, 'abyss_floors': 33}
            presets = ModuleType('server19_editor_material_presets'); presets.build = lambda c, g: []
            gacha = ModuleType('server19_gacha'); gacha.CHANNELS = {}
            captain = ModuleType('server19_editor_captain'); captain.limits = lambda a, c: {'level': {'min': 1, 'max': 80}}
            template = ModuleType('server19_editor_templates')
            template.create = lambda c, kind, uid: {'schema': 1, 'uid': uid, 'main': {'level': 1}}
            modules = {'probe_entry': probe, 'server19_portable': portable, 'server19_stage': stage,
                       'server19_editor_progress': progress, 'server19_editor_material_presets': presets,
                       'server19_gacha': gacha, 'server19_editor_captain': captain, 'server19_editor_templates': template}
            bridge = source('_test_editor_bridge', ROOT / 'android-server-probe/app/src/main/python/editor_entry.py', modules)
            context = SimpleNamespace(getFilesDir=lambda: SimpleNamespace(getAbsolutePath=lambda: str(root)),
                                      getApplicationInfo=lambda: SimpleNamespace(nativeLibraryDir=str(root)))
            with patch.dict(sys.modules, modules):
                first = json.loads(bridge.create(context, 222, 'starter'))
                original = {'schema': 1, 'uid': 333, 'main': {'level': 20},
                            'cabin_list': [{'type': 4, 'level': 3, 'tech_list': [{'pos_x': 1, 'pos_y': 2}]}],
                            'unknown': {'unchanged': True}}
                loaded = json.loads(bridge.load(context, json.dumps(original)))
                second = json.loads(bridge.create(context, 444, 'full_level'))
            self.assertEqual(calls, ['extract', 'configure'])
            self.assertTrue(Path(bridge._CONFIG_DIRECTORY.name).is_dir())
            self.assertEqual([first['account']['uid'], loaded['account']['uid'], second['account']['uid']], [222, 333, 444])
            self.assertEqual(loaded['account'], original)
            self.assertEqual(first['catalog']['textmap'], [{'ID': 'wanted', 'Text': '显示名称'}])
            self.assertNotIn('unneeded', first['catalog']['avatardata'][0])
            bridge._CONFIG_DIRECTORY.cleanup()


class CaptainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        skills = ModuleType('server19_avatar_skills'); skills.cabin4_skill_point_bonus = lambda a: 0; skills.RECOVERY_INTERVAL = 360
        prog = ModuleType('server19_player_progression'); prog.expected_equipment_size_limit = lambda level: 500 + (level - 1) * 20
        cls.captain = source('_test_editor_captain', ROOT / 'server19_editor_captain.py',
                             {'server19_avatar_skills': skills, 'server19_player_progression': prog})
        cls.catalog = {'playerleveldata': [{'level': 1, 'avatarLevelLimit': 15}, {'level': 80, 'avatarLevelLimit': 80}]}

    def test_lower_level_requires_first_lowering_owned_character(self):
        account = {'main': {'level': 80, 'exp': 50, 'skill_point_limit': 50, 'equipment_size_limit': 2080},
                   'avatar_list': [{'avatar_id': 101, 'star': 1, 'level': 80}]}
        with self.assertRaisesRegex(ValueError, '角色等级上限'):
            self.captain.apply(account, self.catalog, {'op': 'captain', 'level': 1})
        self.assertEqual(account['main']['level'], 80)
        account['avatar_list'][0]['level'] = 15
        result = self.captain.apply(account, self.catalog, {'op': 'captain', 'level': 1})
        self.assertEqual(result['main']['exp'], 0)
        self.assertEqual(result['main']['equipment_size_limit'], 2080)

    def test_simultaneous_limit_and_value(self):
        account = {'main': {'level': 1, 'skill_point': 20, 'skill_point_limit': 50, 'equipment_size_limit': 500}}
        result = self.captain.apply(account, self.catalog, {'op': 'captain', 'skill_point_limit': 100, 'skill_point': 90})
        self.assertEqual((result['main']['skill_point_limit'], result['main']['skill_point']), (100, 90))
        self.assertEqual(account['main']['skill_point'], 20)

    def test_lower_level_preserves_cabin_and_enforces_requirement(self):
        account = {'main': {'level': 80, 'skill_point_limit': 50, 'equipment_size_limit': 2080},
                   'avatar_list': [{'star': 1, 'level': 1}],
                   'cabin_list': [{'type': 4, 'level': 3, 'tech_list': [{'pos_x': 2, 'pos_y': 3}]}]}
        catalog = dict(self.catalog, cabinleveldata=[{'cabinType': 4, 'level': 3, 'playerLevelNeed': 30}])
        with self.assertRaisesRegex(ValueError, '舱室 4'):
            self.captain.apply(account, catalog, {'op': 'captain', 'level': 1})
        self.assertEqual(account['cabin_list'][0]['level'], 3)


if __name__ == '__main__':
    unittest.main()
