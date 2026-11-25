"""Independent deterministic smoke; never invokes persistence."""
import math
import unittest
from app.personal_assistant.semantic_algorithms import (
    levenshtein_distance, normalized_entropy, shannon_entropy,
    hybrid_entity_similarity, SimilarityWeights, choose_risk_sensitive_action,
)
from app.personal_assistant.semantic_roles import SemanticRepresentation, build_business_proposal

class IndependentSmoke(unittest.TestCase):
    def test_distance(self):
        self.assertEqual(levenshtein_distance('kitten', 'sitting'), 3)
        self.assertEqual(levenshtein_distance('é', 'e\u0301'), 0)

    def test_entropy(self):
        self.assertAlmostEqual(shannon_entropy([.5, .5]), math.log(2))
        self.assertAlmostEqual(normalized_entropy([.5, .5]), 1)
        with self.assertRaises(ValueError):
            shannon_entropy([.2, .2])

    def test_similarity(self):
        weights = SimilarityWeights(.25, .25, .25, .25)
        self.assertAlmostEqual(hybrid_entity_similarity({'lexical': .8, 'edit': .4}, weights), .6)
        self.assertIsNone(hybrid_entity_similarity({}, weights))

    def test_hard_constraint(self):
        self.assertEqual(choose_risk_sensitive_action({}, {}, hard_constraints_pass=False).action, 'REJECT')

    def test_temporal_title_preserved(self):
        text = 'Đổi tên học thành Gặp lúc 9 giờ'
        roles = [{'role': r, 'text': t, 'source': 'current', 'slot': 'none'} for r,t in
                 [('ACTION','Đổi tên'), ('TARGET_ENTITY','học'), ('REPLACEMENT_TITLE','Gặp lúc 9 giờ')]]
        proposal = build_business_proposal(SemanticRepresentation(intent='calendar.update', roles=roles), text)
        self.assertEqual(proposal.changes.title, 'Gặp lúc 9 giờ')
        self.assertIsNone(proposal.changes.start_text)

    def test_ungrounded_clarifies(self):
        rep = SemanticRepresentation(intent='calendar.update', roles=[dict(role='ACTION',text='fabricated',source='current',slot='none')])
        result = build_business_proposal(rep, 'Sửa lịch')
        self.assertEqual(result.intent, 'unknown')
        self.assertEqual(result.changes.model_fields_set, set())

if __name__ == '__main__':
    unittest.main()
