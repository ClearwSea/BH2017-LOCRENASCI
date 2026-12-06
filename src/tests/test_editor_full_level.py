import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import server19_editor_inventory as inventory
import server19_editor_templates as templates
from server19_player_progression import expected_equipment_size_limit


ASSETS = Path(__file__).resolve().parents[1] / 'android-server-probe/app/src/main/assets'


class FullLevelTemplateTests(unittest.TestCase):
    def test_partial_catalog_still_maxes_available_skills(self):
        catalog = {
            'playerleveldata': [{'level': 1, 'stamina': 50, 'avatarLevelLimit': 1}],
            'avatardata': [{'avatarID': 101, 'unlockStar': 1, 'skillList': [11],
                            'initialWeapon': 20001, 'weaponBaseTypeList': [1]}],
            'avatarsubskilldata': [{'avatarSubSkillId': 111, 'skillId': 11, 'maxLv': 5},
                                   {'avatarSubSkillId': 121, 'skillId': 12, 'maxLv': 9}],
        }
        account = templates.create(catalog, 'full_level', uid=1)
        avatar = account['avatar_list'][0]
        self.assertEqual(avatar['star'], 5)
        self.assertEqual(avatar['skill_list'], [{
            'skill_id': 11,
            'sub_skill_list': [{'sub_skill_id': 111, 'level': 5, 'is_mask': False}],
        }])
        self.assertEqual(avatar['weapon_unique_id'], 1)
        self.assertEqual(account['stigmata_list'], [])
        self.assertEqual(account['main']['equipment_size_limit'], 500)

    @unittest.skipUnless(os.environ.get('BH3_FULL_LEVEL_TEST_RUNTIME'),
                         'Set BH3_FULL_LEVEL_TEST_RUNTIME to a deployed runtime directory')
    def test_runtime_roster_matches_both_ui_assets(self):
        runtime = Path(os.environ['BH3_FULL_LEVEL_TEST_RUNTIME'])
        tables = runtime / '.local-baseline/server19-dev/metadata-cg-icons-corrected/_exceloutputasset'
        overrides = {'stigmatadata': runtime / 'server19-run/sakura-20261025/candidate-v1'
                     / '_exceloutputasset/stigmatadata'}
        names = ('playerleveldata', 'avatardata', 'avatarsubskilldata', 'avatarexdata',
                 'dressdata', 'weapondata', 'stigmatadata', 'equipmentleveldata',
                 'avatarleveldata')
        # The protocol schema ships with the runtime and may be absent from source.
        spec = importlib.util.spec_from_file_location('server19_protocol', runtime / 'server19_protocol.py')
        protocol = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {'server19_protocol': protocol}):
            spec.loader.exec_module(protocol)
            import server19_stage as stage
            with patch.object(stage, 'TABLE_DIRECTORY', tables), patch.object(stage, 'TABLE_OVERRIDES', overrides):
                catalog = {name: stage._table(name) for name in names}
                affix_ids = {row['affixID'] for row in stage._table('affixlist')}
                account = templates.create(catalog, 'full_level', uid=12345)

        prototype = json.loads((ASSETS / 'prototype-data.json').read_bytes())
        story = json.loads((ASSETS / 'story-data.json').read_bytes())
        recommendations = {row['id']: row['adv']['superior']
                           for row in [*prototype['valkyries'], story['avatar601']]}
        self.assertEqual(len(recommendations), 27)
        self.assertEqual(set(recommendations), set(map(int, prototype['avatars'])))
        avatars = {row['avatarID']: row for row in catalog['avatardata']}
        self.assertCountEqual([row['avatar_id'] for row in account['avatar_list']], recommendations.keys())
        captain = max(catalog['playerleveldata'], key=lambda row: row['level'])
        self.assertEqual(account['main']['level'], captain['level'])
        items = inventory._inventory(account)
        self.assertEqual((len(account['weapon_list']), len(account['stigmata_list'])), (54, 81))
        self.assertGreaterEqual(account['main']['equipment_size_limit'],
                                max(len(items), expected_equipment_size_limit(captain['level'])))
        worn = set()
        for avatar in account['avatar_list']:
            identity = avatar['avatar_id']
            with self.subTest(avatar=identity):
                self.assertEqual((avatar['star'], avatar['level']), (5, captain['avatarLevelLimit']))
                expected = {
                    (row['skillId'], row['avatarSubSkillId']): row['maxLv']
                    for row in catalog['avatarsubskilldata']
                    if row['skillId'] in avatars[identity]['skillList']
                }
                actual = {(skill['skill_id'], sub['sub_skill_id']): sub['level']
                          for skill in avatar['skill_list'] for sub in skill['sub_skill_list']}
                self.assertTrue(expected)
                self.assertEqual(actual, expected)
                for slot, key in enumerate(('weapon', 'st1', 'st2', 'st3'), 1):
                    uid = avatar[inventory.SLOTS[slot]]
                    self.assertNotIn(uid, worn)
                    worn.add(uid)
                    kind, item = items[uid]
                    self.assertEqual(kind, 'weapon' if slot == 1 else 'stigmata')
                    roots = [row['id'] for row in prototype['catalog']
                             if row['name'] == recommendations[identity][key] and row.get('gear')]
                    self.assertEqual(len(roots), 1)
                    table = {row['ID']: row for row in catalog[
                        'weapondata' if slot == 1 else 'stigmatadata']}
                    expected_id = roots[0]
                    while table[expected_id]['evoID']:
                        expected_id = table[expected_id]['evoID']
                    if identity == 601 and slot == 1:
                        self.assertEqual(expected_id, 20613)
                    meta = table[expected_id]
                    self.assertEqual((item['id'], item['level']), (expected_id, meta['maxLv']))
                    self.assertEqual(meta['rarity'], meta['maxRarity'])
                    inventory._equip_check(account, catalog, avatar, slot, uid)
                    if meta.get('canRefine'):
                        self.assertTrue(item['is_affix_identify'])
                        self.assertEqual(item['slot_num'], len(item['rune_list']))
                        self.assertGreater(meta['affixDefault'][item['slot_num']], 0)
                        self.assertTrue(all(rune['rune_id'] in affix_ids for rune in item['rune_list']))
        self.assertEqual(len(worn), 108)
