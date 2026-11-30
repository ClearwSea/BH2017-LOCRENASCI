"""ORDER-3A isolated runtime tests. Set BH3_TEST_RUNTIME and BH3_TEST_SCRATCH."""
import copy
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(os.environ['BH3_TEST_RUNTIME']).resolve()
SCRATCH = Path(os.environ['BH3_TEST_SCRATCH']).resolve()
assert ROOT.is_relative_to(SCRATCH) and SCRATCH.name in ('b3-3a-test', 'b4-4e-test')
sys.path.insert(0, str(ROOT))
os.environ['BH3_PACKAGED_NATIVE_LIBRARY'] = str(SCRATCH / 'native.so')
import server19_portable
server, _verified_count = server19_portable.configure(SCRATCH / 'portable-data')
import server19 as server
import server19_stage as stage
import server19_protocol as proto
import server19_stigmata_affix as affix
import server19_stigmata_title as title
import server19_equipment as equip
import server19_shop as shop
import server19_gm_overlay as gm

IDS = list(affix.CULTIVATION_MATERIAL_IDS)
UID = 20001

def desc(cost):
    return {'item_list': [{'type': 1, 'id_or_unique_id': k, 'num': v} for k, v in cost.items()]}

def counts(account):
    return {r['id']: r['num'] for r in account['material_list']}

class CultivationTests(unittest.TestCase):
    def setUp(self):
        self.path = SCRATCH / ('account-' + self._testMethodName + '.json')
        self.item = {'unique_id': UID, 'id': 30007, 'level': 1, 'exp': 0, 'is_protected': False,
                     'is_affix_identify': True, 'slot_num': 0, 'rune_list': [], 'wait_select_rune_list': [],
                     'refine_value': 0, 'promote_times': 0, 'title_level': 0, 'title_exp': 0, 'title_id': 0}
        self.a = {'schema': 1, 'uid': 1024, 'main': {'level': 80, 'scoin': 1000000, 'hcoin': 0,
                  'equipment_size_limit': 500}, 'stigmata_list': [self.item], 'weapon_list': [],
                  'avatar_list': [], 'material_list': [{'id': i, 'num': 1000} for i in IDS],
                  'cabin_list': [{'type': 4, 'level': 7, 'tech_list': [{'pos_x': 0, 'pos_y': -4}]}],
                  'has_got_item_id_list': []}
        self.tree = affix.tree_for(affix.metadata(self.item))
        self.save()

    def save(self): self.path.write_text(json.dumps(self.a, ensure_ascii=False), encoding='utf-8')
    def call(self, name, values, expected=0, module=server):
        before = self.path.read_bytes(); mem = copy.deepcopy(self.a)
        result = module.response(name, self.a, values, account_path=self.path)
        self.assertEqual(result[1]['retcode'], expected, (name, values, result))
        if expected:
            self.assertEqual(self.path.read_bytes(), before)
            self.assertEqual(self.a, mem)
        return result[1]
    def current(self): return self.a['stigmata_list'][0]
    def cost(self, key): return dict(affix.cost_list(self.tree[key]))
    def refine(self, kind, field):
        cost = self.cost(field); before = counts(self.a)
        r = self.call('RefineStigmataRuneReq', {'unique_id':UID,'type':kind,'consume_item_list':desc(cost)})
        after = counts(self.a)
        for k,v in cost.items(): self.assertEqual(after.get(k,0), before[k]-v)
        return r

    def test_01_get_config_wire(self):
        n,r=server.response('GetConfigReq',self.a,{})
        wire=proto.encode_message(n,r); decoded=proto.decode_message(n,wire)
        for k,v in affix.CONFIG_FIELDS.items(): self.assertEqual(decoded[k],v)

    def test_02_identify(self):
        self.current()['is_affix_identify']=False;self.save()
        self.call('IdentifyStigmataRuneReq',{'unique_id':UID})
        x=self.current();self.assertTrue(x['is_affix_identify']);self.assertIn(x['slot_num'],(0,1,2));self.assertEqual(len(x['rune_list']),x['slot_num'])

    def test_03_refine_zero_and_old_save(self):
        for k in ('is_affix_identify','slot_num','rune_list','wait_select_rune_list','refine_value','promote_times','title_id','title_level','title_exp'):self.current().pop(k,None)
        self.save();r=self.refine(1,'refineCost_0to1');self.assertEqual(self.current()['slot_num'],1);self.assertEqual(len(self.current()['rune_list']),1);self.assertEqual(r['rune_list'],self.current()['rune_list'])

    def test_04_refine_one_and_select_both(self):
        self.refine(1,'refineCost_0to1');old=copy.deepcopy(self.current()['rune_list']);self.refine(1,'refineCost_1');self.call('SelectNewStigmataRuneReq',{'unique_id':UID,'is_select':False});self.assertEqual(self.current()['rune_list'],old);self.assertFalse(self.current()['wait_select_rune_list'])
        self.refine(1,'refineCost_1');new=copy.deepcopy(self.current()['wait_select_rune_list']);self.call('SelectNewStigmataRuneReq',{'unique_id':UID,'is_select':True});self.assertEqual(self.current()['rune_list'],new);self.assertFalse(self.current()['wait_select_rune_list'])

    def test_05_add_slot_and_double_refine(self):
        self.refine(1,'refineCost_0to1');self.refine(2,'refineCost_1to2');self.assertEqual(self.current()['slot_num'],2);self.assertEqual(len(self.current()['wait_select_rune_list']),2)
        self.call('SelectNewStigmataRuneReq',{'unique_id':UID,'is_select':True});self.refine(1,'refineCost_2');self.assertEqual(len(self.current()['wait_select_rune_list']),2)

    def test_06_promote_to_limit(self):
        self.refine(1,'refineCost_0to1');self.current()['rune_list'][0]['strength_percent']=0;self.save()
        for i in range(10):
            prior=counts(self.a)[8001];self.call('PromoteStigmataRuneReq',{'unique_id':UID});self.assertEqual(counts(self.a)[8001],prior-1);self.assertEqual(self.current()['rune_list'][0]['strength_percent'],(i+1)*10);self.assertEqual(self.current()['promote_times'],i+1)
        self.call('PromoteStigmataRuneReq',{'unique_id':UID},6)

    def test_07_double_constraints_samples(self):
        self.refine(1,'refineCost_0to1');self.refine(2,'refineCost_1to2');self.call('SelectNewStigmataRuneReq',{'unique_id':UID,'is_select':True})
        rows={r['affixID']:r for r in stage._table('affixlist')}
        for _ in range(30):
            self.refine(1,'refineCost_2');r=self.current()['wait_select_rune_list'];self.assertEqual(len({x['rune_id'] for x in r}),2)
            groups=[rows[x['rune_id']]['uniqueGroup'] for x in r if rows[x['rune_id']]['uniqueGroup']];self.assertEqual(len(groups),len(set(groups)))
            for x in r:self.assertTrue(0<=x['strength_percent']<=100)
            self.call('SelectNewStigmataRuneReq',{'unique_id':UID,'is_select':True})

    def test_08_ten_refines_pity(self):
        self.refine(1,'refineCost_0to1')
        for i in range(10):
            self.refine(1,'refineCost_1');self.assertEqual(self.current()['refine_value'],(i+1)%10)
            if i==9:self.assertEqual(self.current()['wait_select_rune_list'][0]['strength_percent'],100)
            self.call('SelectNewStigmataRuneReq',{'unique_id':UID,'is_select':False})

    def test_09_title_exp_each_and_cap(self):
        for identity,amount in ((8301,100),(8302,500),(8303,2000),(8304,10000)):
            with self.subTest(identity=identity):
                self.current()['title_exp']=0;self.save();self.call('LevelUpStigmataTitleReq',{'unique_id':UID,'consume_item_list':desc({identity:1})});self.assertEqual(self.current()['title_exp'],min(amount,2000))

    def test_10_title_evo_0_1_2(self):
        rows={r['qualityId']:r for r in stage._table('affix_titlelevel')}
        for target in (1,2):
            self.call('LevelUpStigmataTitleReq',{'unique_id':UID,'consume_item_list':desc({8303:1})});self.assertEqual(self.current()['title_exp'],2000)
            before=counts(self.a);self.call('EvoStigmataTitleReq',{'unique_id':UID});x=self.current();self.assertEqual(x['title_level'],target);self.assertEqual(x['title_exp'],0);self.assertIn(x['title_id'],[v['item1'] for v in rows[target]['randomAffixTitleByBreak']])
            for c in rows[1]['breakMaterialNeed']:self.assertEqual(counts(self.a)[c['item1']],before[c['item1']]-c['item2'])

    def test_11_title_inherit_reset(self):
        self.current().update(title_level=1,title_id=101001,title_exp=77);self.save();rows={r['qualityId']:r for r in stage._table('affix_titlelevel')};before=counts(self.a);coins=self.a['main']['scoin'];self.call('InheritStigmataTitleReq',{'unique_id':UID,'level':2});self.assertEqual(self.current()['title_level'],2);self.assertEqual(self.current()['title_exp'],0);self.assertIn(self.current()['title_id'],[x['item1'] for x in rows[2]['randomAffixTitleByInherit']]);self.assertEqual(self.a['main']['scoin'],coins-rows[2]['inheritNeedCoin'])
        for x in rows[2]['inheritItemNeed']:self.assertEqual(counts(self.a)[x['item1']],before[x['item1']]-x['item2'])
        old=self.current()['title_id'];coins=self.a['main']['scoin'];before=counts(self.a);self.call('ResetStigmataTitleReq',{'unique_id':UID});self.assertNotEqual(self.current()['title_id'],old);self.assertEqual(self.a['main']['scoin'],coins-rows[2]['resetNeedCoin'])
        for x in rows[2]['resetItemNeed']:self.assertEqual(counts(self.a)[x['item1']],before[x['item1']]-x['item2'])

    def test_12_missing_and_duplicate_identify(self):
        for name in tuple(affix.HANDLED_REQUESTS|title.HANDLED_REQUESTS):
            with self.subTest(name=name):self.call(name,{'unique_id':39999},2)
        self.call('IdentifyStigmataRuneReq',{'unique_id':UID},3)

    def test_13_refine_errors(self):
        self.current()['is_affix_identify']=False;self.save();self.call('RefineStigmataRuneReq',{'unique_id':UID,'type':1},3)
        self.current().update(is_affix_identify=True,id=30001);self.save();self.call('RefineStigmataRuneReq',{'unique_id':UID,'type':1},4)
        self.current().update(id=30007,wait_select_rune_list=[{'rune_id':10201,'strength_percent':1}]);self.save();self.call('RefineStigmataRuneReq',{'unique_id':UID,'type':1},5)
        self.current()['wait_select_rune_list']=[];self.save();self.call('SelectNewStigmataRuneReq',{'unique_id':UID,'is_select':True},3)
        self.a['material_list']=[x for x in self.a['material_list'] if x['id']!=8101];self.save();self.call('RefineStigmataRuneReq',{'unique_id':UID,'type':1,'consume_item_list':desc(self.cost('refineCost_0to1'))},10)

    def test_14_title_errors(self):
        self.current()['title_exp']=2000;self.save();self.call('LevelUpStigmataTitleReq',{'unique_id':UID,'consume_item_list':desc({8301:1})},3)
        self.current()['title_exp']=0;self.save();self.call('LevelUpStigmataTitleReq',{'unique_id':UID,'consume_item_list':desc({8101:1})},4)
        self.call('EvoStigmataTitleReq',{'unique_id':UID},3)
        self.current().update(title_level=1,title_id=101001);self.save();self.call('InheritStigmataTitleReq',{'unique_id':UID,'level':9},6)
        self.a['main']['scoin']=0;self.save();self.call('InheritStigmataTitleReq',{'unique_id':UID,'level':1},4);self.call('ResetStigmataTitleReq',{'unique_id':UID},4)

    def test_15_atomic_save_failure(self):
        before=self.path.read_bytes();memory=copy.deepcopy(self.a)
        with patch.object(stage.os,'replace',side_effect=OSError('injected')): r=server.response('RefineStigmataRuneReq',self.a,{'unique_id':UID,'type':1,'consume_item_list':desc(self.cost('refineCost_0to1'))},account_path=self.path)
        self.assertEqual(r[1]['retcode'],1);self.assertEqual(self.path.read_bytes(),before);self.assertEqual(self.a,memory)

    def test_16_shop_17(self):
        for gid,identity in zip(range(900100,900117),IDS):
            with self.subTest(gid=gid):
                before=counts(self.a)[identity];coin=self.a['main']['scoin'];self.call('BuyGoodsReq',{'shop_id':8,'goods_id':gid});self.assertEqual(self.a['main']['scoin'],coin-500);self.assertEqual(counts(self.a)[identity],before+100)

    def test_17_gm_preset(self):
        self.a['material_list']=[];gm.replenish(self.a,'stigmata_cultivation');self.assertEqual(set(counts(self.a)),set(IDS));self.assertTrue(all(v==100 for v in counts(self.a).values()))

    def test_18_recycle_no_slot_and_one_slot(self):
        meta=affix.metadata(self.current());self.assertEqual(affix.recycle_materials_for_disjoin(self.current(),meta),[])
        self.current()['slot_num']=1;self.assertEqual(affix.recycle_materials_for_disjoin(self.current(),meta),[(x['item1'],x['item2']) for x in affix.row('affixrecycle','recycleId',meta['recycleID'])['materialList']])

    def test_19_disjoin_both(self):
        for slot in (0,1):
            with self.subTest(slot=slot):
                self.setUp();item=self.current();item.update(slot_num=slot,title_level=1,title_id=101001);self.save();meta=affix.metadata(item);expected={}
                for x in meta['disjoinAddMaterial']:expected[x['ID']]=expected.get(x['ID'],0)+x['Num']
                for x in affix.row('affix_titlelevel','qualityId',1)['disjointGetMaterials']:expected[x['item1']]=expected.get(x['item1'],0)+x['item2']
                if slot:
                    for k,v in affix.recycle_materials_for_disjoin(item,meta):expected[k]=expected.get(k,0)+v
                before=counts(self.a);r=self.call('IslandDisjoinEquipmentReq',{'type':4,'unique_id':UID,'disjoin_type':1});after=counts(self.a)
                for k,v in expected.items():self.assertEqual(after.get(k,0)-before.get(k,0),v)

    def test_20_evolution_preserves_fields(self):
        x=self.current();meta=affix.row('stigmatadata','ID',30001);x.update(id=30001,level=meta['maxLv'],slot_num=1,rune_list=[{'rune_id':10201,'strength_percent':50}],wait_select_rune_list=[{'rune_id':10202,'strength_percent':75}],refine_value=4,promote_times=2,title_level=1,title_exp=500,title_id=101001)
        keys=('is_affix_identify','slot_num','rune_list','wait_select_rune_list','refine_value','promote_times','title_level','title_exp','title_id');before={k:copy.deepcopy(x[k]) for k in keys}
        req={int(k):int(v) for k,v in (r.split(':') for r in meta['evoMaterial'])}; existing=counts(self.a)
        for k,v in req.items():
            if k not in existing:self.a['material_list'].append({'id':k,'num':v+10})
        self.save();r=self.call('EquipmentEvoReq',{'main_item':{'type':4,'id_or_unique_id':UID},'consume_item_list':desc(req)},module=equip);self.assertEqual({k:self.current()[k] for k in keys},before)


    def test_21_promote_limit_with_unfilled_rune(self):
        self.current().update(slot_num=1,rune_list=[{'rune_id':10201,'strength_percent':90}],promote_times=10);self.save()
        self.call('PromoteStigmataRuneReq',{'unique_id':UID},6)

    def test_22_promote_cap_at_100(self):
        self.current().update(slot_num=1,rune_list=[{'rune_id':10201,'strength_percent':95}],promote_times=0);self.save()
        self.call('PromoteStigmataRuneReq',{'unique_id':UID});self.assertEqual(self.current()['rune_list'][0]['strength_percent'],100)

    def test_23_refine_duplicate_and_unnecessary(self):
        item={'type':1,'id_or_unique_id':8101,'num':1}
        self.call('RefineStigmataRuneReq',{'unique_id':UID,'type':1,'consume_item_list':{'item_list':[item,item]}},8)
        self.call('RefineStigmataRuneReq',{'unique_id':UID,'type':1,'consume_item_list':desc({8001:1})},9)

    def test_24_promote_missing_material_and_unidentified(self):
        self.current().update(slot_num=1,rune_list=[{'rune_id':10201,'strength_percent':30}],is_affix_identify=False);self.save()
        self.call('PromoteStigmataRuneReq',{'unique_id':UID},4)
        self.current()['is_affix_identify']=True;self.a['material_list']=[x for x in self.a['material_list'] if x['id']!=8001];self.save()
        self.call('PromoteStigmataRuneReq',{'unique_id':UID},3)

    def test_25_evo_missing_material(self):
        self.current()['title_exp']=2000;self.a['material_list']=[x for x in self.a['material_list'] if x['id']!=8302];self.save()
        self.call('EvoStigmataTitleReq',{'unique_id':UID},4)

    def test_26_title_materials_missing(self):
        self.a['material_list']=[x for x in self.a['material_list'] if x['id']!=8303];self.save()
        self.call('LevelUpStigmataTitleReq',{'unique_id':UID,'consume_item_list':desc({8303:1})},4)
        self.current().update(title_level=1,title_id=101001);self.a['material_list']=[x for x in self.a['material_list'] if x['id'] not in (8201,8002)];self.save()
        self.call('InheritStigmataTitleReq',{'unique_id':UID,'level':1},3);self.call('ResetStigmataTitleReq',{'unique_id':UID},3)

    def test_27_level_gate(self):
        self.a['main']['level']=0;self.current().update(slot_num=1,rune_list=[{'rune_id':10201,'strength_percent':30}],title_level=1,title_id=101001);self.save()
        for name,code,extra in [('RefineStigmataRuneReq',16,{'type':1}),('PromoteStigmataRuneReq',7,{}),('LevelUpStigmataTitleReq',5,{}),('EvoStigmataTitleReq',6,{}),('InheritStigmataTitleReq',7,{}),('ResetStigmataTitleReq',5,{})]:
            with self.subTest(name=name):self.call(name,{'unique_id':UID,**extra},code)


    def test_28_refine_nonexistent_equipment_retcode(self):
        entries=desc(self.cost('refineCost_0to1'))['item_list']
        entries.append({'type':3,'id_or_unique_id':12345,'num':0})
        self.call('RefineStigmataRuneReq',{'unique_id':UID,'type':1,'consume_item_list':{'item_list':entries}},9)

    def test_31_add_slot_zero_initial_title(self):
        self.refine(2, 'refineCost_0to1')
        item = self.current()
        self.assertEqual(item['slot_num'], 1)
        self.assertEqual(len(item['rune_list']), 1)
        self.assertEqual(item['title_level'], 0)
        self.assertEqual(item['title_id'], 0)

    def test_30_refine_initial_title(self):
        for slot in (0, 1, 2):
            with self.subTest(slot=slot):
                self.setUp()
                self.current().update(slot_num=slot, rune_list=[{'rune_id':10201,'strength_percent':50}] * slot)
                self.save(); self.refine(1, 'refineCost_0to1' if slot == 0 else 'refineCost_' + str(slot))
                self.assertEqual(self.current()['title_level'], 0)
                self.assertEqual(self.current()['title_id'], 0)
                self.current().update(title_id=101001, title_exp=77, title_level=1)
                self.save()
                if slot: self.call('SelectNewStigmataRuneReq', {'unique_id':UID,'is_select':False})
                self.refine(1, 'refineCost_' + str(max(1, slot)))
                self.assertEqual(self.current()['title_id'], 101001)
                self.assertEqual(self.current()['title_exp'], 77)
                self.assertEqual(self.current()['title_level'], 1)

    def test_29_refine_protected_equipment_retcode(self):
        self.a['weapon_list']=[{'unique_id':2,'id':20001,'level':1,'exp':0,'is_protected':True}];self.save()
        entries=desc(self.cost('refineCost_0to1'))['item_list']
        entries.append({'type':3,'id_or_unique_id':2,'num':0})
        self.call('RefineStigmataRuneReq',{'unique_id':UID,'type':1,'consume_item_list':{'item_list':entries}},9)

if __name__ == '__main__': unittest.main(verbosity=2)
