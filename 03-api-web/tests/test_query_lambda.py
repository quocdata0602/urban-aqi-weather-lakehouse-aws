"""Unit tests for Query Lambda (03-api-web/lambda_query/lambda_function.py)."""

from decimal import Decimal
import importlib.util
import json
from pathlib import Path
import unittest

MODULE_PATH = Path(__file__).resolve().parents[1] / "lambda_query" / "lambda_function.py"
SPEC = importlib.util.spec_from_file_location("query_lambda", MODULE_PATH)
query_lambda = importlib.util.module_from_spec(SPEC)
assert SPEC is not None and SPEC.loader is not None
SPEC.loader.exec_module(query_lambda)


class FakeTable:
    def __init__(self, query_items_by_city=None):
        self.query_items_by_city = query_items_by_city or {}

    def query(self, KeyConditionExpression=None):
        # Extract city value from boto3 ConditionExpression when possible, else inspect _values
        city = None
        if hasattr(KeyConditionExpression, "_values"):
            city = KeyConditionExpression._values[1]
        return {"Items": self.query_items_by_city.get(city, [])}


class FakeDynamoDBResource:
    def __init__(self, query_items_by_city=None, batch_items=None):
        self.query_items_by_city = query_items_by_city or {}
        self.batch_items = batch_items or []

    def Table(self, name):
        return FakeTable(self.query_items_by_city)

    def batch_get_item(self, RequestItems):
        table_name = next(iter(RequestItems.keys()))
        return {
            "Responses": {table_name: list(self.batch_items)},
            "UnprocessedKeys": {},
        }


class TestQueryLambda(unittest.TestCase):
    def test_classify_aqi_us_epa_all_levels(self):
        cases = [
            (0, "good", "#00E400"),
            (50, "good", "#00E400"),
            (51, "moderate", "#FFFF00"),
            (100, "moderate", "#FFFF00"),
            (101, "unhealthy_sensitive", "#FF7E00"),
            (150, "unhealthy_sensitive", "#FF7E00"),
            (151, "unhealthy", "#FF0000"),
            (200, "unhealthy", "#FF0000"),
            (201, "very_unhealthy", "#8F3F97"),
            (300, "very_unhealthy", "#8F3F97"),
            (301, "hazardous", "#7E0023"),
            (450, "hazardous", "#7E0023"),
            (None, "unknown", "#9CA3AF"),
            (-5, "unknown", "#9CA3AF"),
            (True, "unknown", "#9CA3AF"),
        ]
        for aqi_val, expected_level, expected_color in cases:
            with self.subTest(aqi_val=aqi_val):
                res = query_lambda.classify_aqi_us_epa(aqi_val)
                self.assertEqual(res["level"], expected_level)
                self.assertEqual(res["color"], expected_color)
                self.assertTrue(res["advice"])

    def test_get_city_v1_and_v2_decimal_and_null_safe(self):
        # Provide unsorted 26 history items to test ascending sort & 24-item cap
        raw_history = [
            {
                "timestamp": f"2026-12-08T{hour:02d}:00:00+07:00",
                "aqi": Decimal(str(50 + hour)),
                "pm25_aqi": None if hour == 0 else Decimal(str(50 + hour)),
                "temperature_2m": Decimal("22.5"),
                "relative_humidity_2m": Decimal("70"),
                "wind_speed_10m": Decimal("8.0"),
                "precipitation": Decimal("0"),
            }
            for hour in reversed(range(24))
        ]
        raw_history.extend(
            [
                {
                    "timestamp": "2026-12-07T22:00:00+07:00",
                    "aqi": Decimal("40"),
                    "temperature_2m": Decimal("21.0"),
                    "relative_humidity_2m": Decimal("75"),
                    "wind_speed_10m": Decimal("6.0"),
                    "precipitation": Decimal("0"),
                },
                {
                    "timestamp": "2026-12-07T23:00:00+07:00",
                    "aqi": Decimal("45"),
                    "temperature_2m": Decimal("21.2"),
                    "relative_humidity_2m": Decimal("74"),
                    "wind_speed_10m": Decimal("6.5"),
                    "precipitation": Decimal("0"),
                },
            ]
        )

        ddb = FakeDynamoDBResource(
            query_items_by_city={
                "hanoi": [
                    {
                        "city": "hanoi",
                        "type": "CURRENT",
                        "timestamp": "2026-12-08T23:00:00+07:00",
                        "aqi": Decimal("156"),
                        "pm25_aqi": Decimal("156"),
                        "pm10_aqi": Decimal("72.5"),
                        "o3_aqi": Decimal("28.4"),
                        "no2_aqi": Decimal("19.6"),
                        "so2_aqi": None,
                        # co_aqi intentionally omitted to ensure normalize_current_item sets None
                        "temperature_2m": Decimal("22.8"),
                        "relative_humidity_2m": Decimal("72"),
                        "wind_speed_10m": Decimal("8.4"),
                        "wind_direction_10m": Decimal("45"),
                        "precipitation": Decimal("0.0"),
                        "surface_pressure": Decimal("1016.2"),
                        "updated_at": "2026-12-08T23:01:00+07:00",
                    },
                    {
                        "city": "hanoi",
                        "type": "HISTORY_24H",
                        "updated_at": "2026-12-08T23:01:00+07:00",
                        "items": raw_history,
                    },
                ]
            }
        )

        v1_event = {"httpMethod": "GET", "queryStringParameters": {"city": "HaNoi"}}
        v2_event = {
            "requestContext": {"http": {"method": "GET"}},
            "queryStringParameters": {"city": "hanoi"},
        }

        for ev in (v1_event, v2_event):
            resp = query_lambda.lambda_handler(ev, None, dynamodb_resource=ddb)
            self.assertEqual(resp["statusCode"], 200)
            self.assertEqual(resp["headers"]["Access-Control-Allow-Origin"], "*")
            body = json.loads(resp["body"])
            self.assertEqual(body["city"], "hanoi")
            self.assertEqual(body["city_name"], "Hà Nội")
            self.assertEqual(body["current"]["aqi"], 156)
            self.assertIsInstance(body["current"]["pm10_aqi"], float)
            self.assertIsNone(body["current"]["so2_aqi"])
            self.assertIsNone(body["current"]["co_aqi"])
            self.assertEqual(body["current"]["epa"]["level"], "unhealthy")
            self.assertEqual(len(body["history_24h"]), 24)
            self.assertEqual(body["history_24h"][0]["timestamp"], "2026-12-08T00:00:00+07:00")
            self.assertEqual(body["history_24h"][-1]["timestamp"], "2026-12-08T23:00:00+07:00")
            self.assertIsNone(body["history_24h"][0]["pm25_aqi"])

    def test_get_all_cities_and_missing_query_param(self):
        # Provide batch_items out of order; verify response keeps canonical ALLOWED_CITIES order
        batch_items = [
            {"city": "cantho", "type": "CURRENT", "aqi": Decimal("45"), "pm25_aqi": None},
            {"city": "hanoi", "type": "CURRENT", "aqi": Decimal("156"), "pm25_aqi": Decimal("156")},
            {"city": "danang", "type": "CURRENT", "aqi": Decimal("38"), "pm25_aqi": Decimal("38")},
        ]
        ddb = FakeDynamoDBResource(batch_items=batch_items)

        for ev in (
            {"httpMethod": "GET", "queryStringParameters": {"city": "all"}},
            {"httpMethod": "GET", "queryStringParameters": None},
        ):
            resp = query_lambda.lambda_handler(ev, None, dynamodb_resource=ddb)
            self.assertEqual(resp["statusCode"], 200)
            body = json.loads(resp["body"])
            self.assertEqual(body["count"], 3)
            self.assertEqual([c["city"] for c in body["cities"]], ["hanoi", "danang", "cantho"])
            self.assertIsNone(body["cities"][2]["pm25_aqi"])

    def test_options_cors_preflight(self):
        for ev in (
            {"httpMethod": "OPTIONS"},
            {"requestContext": {"http": {"method": "OPTIONS"}}},
        ):
            resp = query_lambda.lambda_handler(ev, None, dynamodb_resource=FakeDynamoDBResource())
            self.assertEqual(resp["statusCode"], 200)
            self.assertEqual(resp["headers"]["Access-Control-Allow-Methods"], "GET,OPTIONS")

    def test_invalid_city_returns_400(self):
        resp = query_lambda.lambda_handler(
            {"httpMethod": "GET", "queryStringParameters": {"city": "nhatrang"}},
            None,
            dynamodb_resource=FakeDynamoDBResource(),
        )
        self.assertEqual(resp["statusCode"], 400)
        body = json.loads(resp["body"])
        self.assertIn("allowed_cities", body)

    def test_missing_city_data_returns_404(self):
        resp = query_lambda.lambda_handler(
            {"httpMethod": "GET", "queryStringParameters": {"city": "cantho"}},
            None,
            dynamodb_resource=FakeDynamoDBResource(query_items_by_city={}),
        )
        self.assertEqual(resp["statusCode"], 404)


if __name__ == "__main__":
    unittest.main()
