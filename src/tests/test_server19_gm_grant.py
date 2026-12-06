from copy import deepcopy
from importlib.machinery import SourceFileLoader
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from types import ModuleType
import unittest
from unittest.mock import patch

from packager import release_021, stigmata_cultivation_overlay, v030_verified_content


DATA = release_021.DATA
CULTIVATION = DATA / 'stigmata_cultivation_v1'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path, loader=SourceFileLoader(name, str(path)))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def cultivation_gm_entry():
    manifest = json.loads((CULTIVATION / 'manifest.json').read_bytes())
    return next(row for row in manifest['files'] if row['path'] == 'runtime/server19_gm_overlay.py')


class GMGrantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        modules = {name: ModuleType(name) for name in (
            'server19_protocol', 'server19_exboss', 'server19_initialization',
            'server19_supply_rotation', 'server19_avatar_skills', 'server19_battle_lab',
            'server19_stigmata_affix')}
        modules['server19_exboss'].describe_current = lambda *args: {}
        modules['server19_stigmata_affix'].CULTIVATION_MATERIAL_IDS = ()
        with patch.dict(sys.modules, modules):
            cls.stage = load('test_grant_stage', DATA.parent / 'server19_stage.py')
            sys.modules['server19_stage'] = cls.stage
            cls.shop = load('test_grant_shop', DATA / 'runtime/server19_shop.py')
            cls.shop.WEAPONS_TABLE = {20001: {'evoID': 20002, 'maxLv': 5},
                                      20002: {'evoID': 20003, 'maxLv': 10},
                                      20003: {'evoID': 0, 'maxLv': 15}}
            cls.shop.STIGMATAS_TABLE = {30001: {'evoID': 30002, 'maxLv': 5},
                                        30002: {'evoID': 30003, 'maxLv': 10},
                                        30003: {'evoID': 0, 'maxLv': 15}}
            cls.shop.ROOT = DATA / 'runtime'
            sys.modules['server19_shop'] = cls.shop
            cls.layers = [load('test_grant_v021', DATA / 'runtime/server19_gm_overlay.py'),
                          load('test_grant_cultivation', CULTIVATION / cultivation_gm_entry()['payload'])]

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'account.json'
        self.account = {'uid': 1, 'schema': 1, 'main': {'level': 1, 'scoin': 0},
                        'weapon_list': [], 'stigmata_list': []}

    def dispatch(self, layer, **request):
        with (patch.object(layer, 'SLOTS', {}),
              patch.object(self.shop, 'build_shop_list_payload', return_value={})):
            return layer.dispatch(self.account, self.path, request, now=1794772860)

    def test_single_default_and_batch_maxed_persist_native_forms(self):
        for layer in self.layers:
            with self.subTest(layer=layer.__name__):
                self.account.update(weapon_list=[], stigmata_list=[])
                self.path.write_text(json.dumps(self.account))
                self.dispatch(layer, action='grant', item=20002, quantity=1)
                self.dispatch(layer, action='grant', item=30002, quantity=1, maxed=True)
                _, packets = self.dispatch(layer, action='grant_template',
                                           items=[20001, 30001, 30002, 30003], maxed=True)
                saved = json.loads(self.path.read_bytes())
                self.assertEqual(saved, self.account)
                self.assertEqual([(w['id'], w['level']) for w in saved['weapon_list']],
                                 [(20002, 1), (20003, 15)])
                self.assertEqual([(s['id'], s['level']) for s in saved['stigmata_list']], [(30003, 15)] * 4)
                self.assertEqual(len({row['unique_id'] for row in saved['weapon_list'] + saved['stigmata_list']}), 6)
                self.assertEqual(dict(packets)['GetEquipmentDataRsp']['stigmata_list'], saved['stigmata_list'])

    def test_batch_failures_preserve_save_and_live_account(self):
        for layer in self.layers:
            for uids, items, error in (
                    ([1], [20001, 30001], '空位不足'),
                    ([], [20001, 999999], '有效装备'),
                    ([], [20001, 30001], 'evolution chain'),
                    ([19998], [20001, 20001], '原生仓库')):
                with self.subTest(layer=layer.__name__, uids=uids, items=items):
                    self.account['weapon_list'] = [{'id': 20001, 'unique_id': uid} for uid in uids]
                    before = deepcopy(self.account)
                    self.path.write_text(json.dumps(before))
                    raw = self.path.read_bytes()
                    capacity = 2 if uids != [19998] else 3
                    broken = {30001: {'evoID': 30001, 'maxLv': 5}}
                    with (patch.object(layer.progression, 'expected_equipment_size_limit', return_value=capacity),
                          patch.object(self.shop, 'STIGMATAS_TABLE', broken),
                          self.assertRaisesRegex(ValueError, error)):
                        self.dispatch(layer, action='grant_template', items=items, maxed=True)
                    self.assertEqual(self.path.read_bytes(), raw)
                    self.assertEqual(self.account, before)

    def test_release_hashes_and_later_overlay_contract(self):
        index = json.loads((DATA / 'index.json').read_bytes())
        for section in ('runtime', 'resources'):
            for name, record in index[section].items():
                self.assertEqual(release_021.digest((DATA / section / name).read_bytes()), record['after'], name)
        self.assertEqual(v030_verified_content.GENERATED_PREIMAGES['runtime/server19_gm_overlay.py'],
                         index['runtime']['server19_gm_overlay.py']['after'])
        entry = cultivation_gm_entry()
        payload = (CULTIVATION / entry['payload']).read_bytes()
        self.assertEqual(release_021.digest(payload), entry['after'])
        self.assertEqual(len(payload), entry['size'])
        self.assertEqual(release_021.digest((CULTIVATION / 'manifest.json').read_bytes()),
                         stigmata_cultivation_overlay.MANIFEST_SHA256)

    def test_replenish_reports_quantities_limit_and_already_full(self):
        for layer in self.layers:
            with self.subTest(layer=layer.__name__):
                self.account['material_list'] = [{'id': 8001, 'num': 7}, {'id': 8002, 'num': 20}]
                self.path.write_text(json.dumps(self.account))
                group = {'id': 'stigmata_cultivation', 'name': '圣痕培养材料',
                         'items': [{'id': 8001, 'num': 100}, {'id': 8002, 'num': 10}]}
                materials = {8001: {'quantityLimit': 12}, 8002: {'quantityLimit': 99}}
                catalog = {'items': {str(i): {'available': True, 'kind': '材料道具'} for i in materials}}
                with (patch.object(layer, 'MATERIAL_PRESETS', [group]),
                      patch.object(layer, 'CATALOG', catalog),
                      patch.object(self.shop, 'MATERIALS_TABLE', materials)):
                    reply, packets = self.dispatch(layer, action='replenish', group=group['id'])
                    self.assertEqual((reply['added_count'], reply['added_total'], reply['already_full']),
                                     (1, 5, False))
                    self.assertIn('5', reply['message'])
                    self.assertEqual(reply['replenish_items'], [
                        {'id': 8001, 'added': 5, 'quantity': 12, 'target': 12, 'limit': 12},
                        {'id': 8002, 'added': 0, 'quantity': 20, 'target': 10, 'limit': 99},
                    ])
                    saved = json.loads(self.path.read_bytes())
                    self.assertEqual(saved['material_list'], [{'id': 8001, 'num': 12}, {'id': 8002, 'num': 20}])
                    self.assertEqual(dict(packets)['GetEquipmentDataRsp']['material_list'], saved['material_list'])
                    raw = self.path.read_bytes()
                    reply, _ = self.dispatch(layer, action='replenish', group=group['id'])
                    self.assertEqual((reply['added_count'], reply['added_total'], reply['already_full']),
                                     (0, 0, True))
                    self.assertIn('达到补足目标', reply['message'])
                    self.assertEqual(self.path.read_bytes(), raw)
