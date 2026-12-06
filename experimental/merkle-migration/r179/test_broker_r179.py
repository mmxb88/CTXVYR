import unittest
from broker_r179 import policy

class PolicyTests(unittest.TestCase):
    def test_one_agent(self):self.assertEqual(policy([61002],61001),frozenset({61002}))
    def test_two_agents(self):self.assertEqual(policy([61002,61003],61001),frozenset({61002,61003}))
    def test_root_service(self):self.assertRaises(ValueError,policy,[61002],0)
    def test_root_agent(self):self.assertRaises(ValueError,policy,[0],61001)
    def test_same_service_agent(self):self.assertRaises(ValueError,policy,[61001],61001)
    def test_duplicate_agent(self):self.assertRaises(ValueError,policy,[61002,61002],61001)
    def test_empty(self):self.assertRaises(ValueError,policy,[],61001)
    def test_three_agents(self):self.assertRaises(ValueError,policy,[61002,61003,61004],61001)
    def test_negative(self):self.assertRaises(ValueError,policy,[-1],61001)
