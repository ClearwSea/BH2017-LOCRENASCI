import copy
import unittest


class DifficultyMissionSyncTest(unittest.TestCase):
    def test_graph_order_idempotence_receipts_and_missing_stage(self):
        import server19_editor_progress as progress
        stages = {10101: {'maxProgress': 1}, 10102: {'maxProgress': 1}, 20101: {'maxProgress': 1}}
        graph = [dict(mission_id=10001, stage_id=10101, predecessor=0, min_level=1),
                 dict(mission_id=10002, stage_id=10102, predecessor=10001, min_level=1),
                 dict(mission_id=11001, stage_id=20101, predecessor=10002, min_level=1)]
        saved = {i: {'id': i, 'is_done': True, 'progress': 1} for i in stages}
        receipt = {'mission_id': 10001, 'preserve': ['original']}
        account = {'main': {'level': 80}, 'mission_runtime': {'schema': 1,
                   'source_policy': 'deployed24_scoped_story_manual_claim',
                   'claimed_ids': [10001], 'receipts': [receipt]},
                   'stage_editor_stars': {'10101': [0], '20101': [0]},
                   'material_list': [{'id': 1, 'num': 10}],
                   'stage_runtime': {'schema': 1, 'active': None, 'settlements': []}}
        original = copy.deepcopy(account)
        catalog = {'story_mission_graph': graph}
        progress._sync_completed_story_missions(account, saved, stages, catalog)
        self.assertEqual(account['mission_runtime']['claimed_ids'], [10001])
        progress._sync_completed_story_missions(account, saved, stages, catalog, [10102])
        self.assertEqual(account['mission_runtime']['claimed_ids'], [10001, 10002, 11001])
        self.assertEqual(account['mission_runtime']['receipts'], original['mission_runtime']['receipts'])
        self.assertEqual(account['material_list'], original['material_list'])
        self.assertEqual(account['stage_runtime'], original['stage_runtime'])
        after = copy.deepcopy(account)
        progress._sync_completed_story_missions(account, saved, stages, catalog, [10102])
        self.assertEqual(account, after)

    def test_graph_without_supported_prerequisite_does_not_invent_it(self):
        import server19_editor_progress as progress
        account = {'main': {'level': 80}, 'stage_editor_stars': {'20101': [0]}}
        catalog = {'story_mission_graph': [dict(mission_id=11001, stage_id=20101, predecessor=10036, min_level=1)]}
        progress._sync_completed_story_missions(account, {20101: {'is_done': True, 'progress': 1}},
                                                {20101: {'maxProgress': 1}}, catalog)
        self.assertNotIn('mission_runtime', account)
