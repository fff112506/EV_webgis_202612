import unittest
import pandas as pd
import numpy as np

from app.schemas.community_scenario import CommunityScenarioParameters
from app.services.community_scenario import calculate_home_balance


class TestCommunityScenario(unittest.TestCase):

    def test_home_balance(self):
        data = pd.DataFrame([{
            "community_id": 1,
            "estimated_households": 1000,
            "estimated_parking": 800,
            "model_eligible": True
        }])

        result = calculate_home_balance(
            data, CommunityScenarioParameters()
        ).iloc[0]

        self.assertTrue(result["balance_available"])

        # 需求守恒
        self.assertAlmostEqual(
            result["total_demand"],
            result["home_supply"] + result["external_demand"]
        )

        # 容量约束
        self.assertLessEqual(
            result["home_supply"],
            result["effective_capacity"]
        )

        # 私人充电设施不能超出车辆数量
        self.assertLessEqual(
            result["private_chargers"],
            result["estimated_nev"]
        )

    def test_missing_data(self):
        data = pd.DataFrame([{
            "estimated_households": None,
            "estimated_parking": 800,
            "model_eligible": True
        }])

        result = calculate_home_balance(
            data, CommunityScenarioParameters()
        ).iloc[0]

        self.assertFalse(result["balance_available"])
        self.assertTrue(np.isnan(result["total_demand"]))

    def test_zero_demand(self):
        data = pd.DataFrame([{
            "estimated_households": 0,
            "estimated_parking": 0,
            "model_eligible": True
        }])

        result = calculate_home_balance(
            data, CommunityScenarioParameters()
        ).iloc[0]

        self.assertEqual(result["total_demand"], 0)
        self.assertEqual(result["balance_status"], "no_demand")


if __name__ == "__main__":
    unittest.main()