"""Add Prometheus metrics to MLflow 3.5's native scoring application."""
from time import perf_counter

import mlflow.pyfunc
import numpy as np
from fastapi import Request
from fastapi.responses import Response
from mlflow.pyfunc.scoring_server import init
from prometheus_client import (
    CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Histogram, ProcessCollector,
    generate_latest,
)


def create_app(model):
    registry = CollectorRegistry()
    ProcessCollector(registry=registry)
    requests = Counter('model_requests_total', 'POST /invocations requests by HTTP status',
                       ['status'], registry=registry)
    latency = Histogram('model_inference_seconds', 'Time spent in model.predict per batch',
                        buckets=(.001, .0025, .005, .01, .025, .05, .1, .25, .5, 1, 2.5, 5),
                        registry=registry)
    scores = Histogram('model_prediction_score', 'Predicted seven-day log follower growth per row',
                       buckets=(-1, -.1, -.01, 0, .01, .05, .1, .25, .5, 1, 2, 5),
                       registry=registry)
    original_predict = model.predict

    def observed_predict(data, params=None):
        started = perf_counter()
        try:
            predictions = original_predict(data, params=params)
        finally:
            latency.observe(perf_counter() - started)
        values = np.asarray(predictions, dtype=float).ravel()
        if not np.isfinite(values).all():
            raise ValueError('Model returned nonfinite prediction scores')
        for value in values:
            scores.observe(float(value))
        return predictions

    model.predict = observed_predict
    app = init(model)

    @app.middleware('http')
    async def count_requests(request: Request, call_next):
        if request.method != 'POST' or request.url.path != '/invocations':
            return await call_next(request)
        status = '500'
        try:
            response = await call_next(request)
            status = str(response.status_code)
            return response
        finally:
            requests.labels(status=status).inc()

    @app.get('/metrics', include_in_schema=False)
    def metrics():
        return Response(generate_latest(registry), headers={'Content-Type': CONTENT_TYPE_LATEST})

    return app


def app():
    return create_app(mlflow.pyfunc.load_model('/opt/ml/model'))
