"""Verify native MLflow predictions, per-request counts and per-row score metrics."""
import json
from pathlib import Path
import unittest

import mlflow.pyfunc
from fastapi.testclient import TestClient

from src.monitoring import create_app


class MonitoringTest(unittest.TestCase):
    def test_metrics_preserve_predictions_and_count_errors_without_health_scrapes(self):
        root = Path(__file__).resolve().parents[1]
        app = create_app(mlflow.pyfunc.load_model(str(root / 'models/serving/model')))
        with TestClient(app) as client:
            payload = (root / 'configs/mlflow-invocations.json').read_bytes()
            response = client.post('/invocations', content=payload,
                                   headers={'Content-Type': 'application/json'})
            self.assertEqual(response.status_code, 200)
            expected = json.loads((root / 'models/serving/expected-predictions.json').read_text())
            for a, b in zip(response.json()['predictions'], expected['predictions'], strict=True):
                self.assertAlmostEqual(a, b, places=10)
            self.assertEqual(client.post('/invocations', content='{}',
                                         headers={'Content-Type': 'application/json'}).status_code, 400)
            client.get('/ping')
            metrics = client.get('/metrics')
            self.assertIn('text/plain', metrics.headers['content-type'])
            text = metrics.text
            self.assertIn('model_requests_total{status="200"} 1.0', text)
            self.assertIn('model_requests_total{status="400"} 1.0', text)
            self.assertIn('model_prediction_score_count 3.0', text)
            self.assertIn('model_inference_seconds_count 1.0', text)
            self.assertIn('model_prediction_score_bucket{le="0.0"} 1.0', text)
            self.assertIn('model_requests_total{status="200"} 1.0', client.get('/metrics').text)


if __name__ == '__main__':
    unittest.main()
