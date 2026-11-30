"""Check live scraping, model metrics, alert rules and provisioned Grafana dashboard."""
import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import urllib.parse
import urllib.request


def get(url):
    with urllib.request.urlopen(url, timeout=15) as response:
        return json.load(response)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--replicas', type=int, default=3)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    targets = get('http://127.0.0.1:9090/api/v1/targets')['data']['activeTargets']
    models = [t for t in targets if t['labels'].get('job') == 'model']
    assert len(models) == args.replicas, models
    assert all(t['health'] == 'up' and not t['lastError'] for t in models), models
    active_instances = {t['labels']['instance'] for t in models}
    queries = {
        'replicas': 'up{job="model"}',
        'requests': 'model_requests_total{job="model",status="200"}',
        'inference_count': 'model_inference_seconds_count{job="model"}',
        'prediction_count': 'model_prediction_score_count{job="model"}',
        'rss_bytes': 'process_resident_memory_bytes{job="model"}',
        'cpu_seconds': 'process_cpu_seconds_total{job="model"}',
        'rps': 'sum by (instance) (rate(model_requests_total{job="model"}[1m]))',
        'inference_p95': 'histogram_quantile(0.95, sum by (le) (rate(model_inference_seconds_bucket{job="model"}[1m])))',
        'score_p50': 'histogram_quantile(0.5, sum by (le) (rate(model_prediction_score_bucket{job="model"}[1m])))',
    }
    metrics = {}
    for name, query in queries.items():
        result = get('http://127.0.0.1:9090/api/v1/query?' + urllib.parse.urlencode({'query': query}))
        assert result['status'] == 'success' and result['data']['result'], (name, result)
        # Instant selectors may retain removed target addresses for the lookback window.
        metrics[name] = [row for row in result['data']['result']
                         if row['metric'].get('instance', '') in active_instances
                         or 'instance' not in row['metric']]
        assert metrics[name], (name, result)
        values = [float(row['value'][1]) for row in metrics[name]]
        if name in ('inference_p95', 'score_p50') and all(float(row['value'][1]) == 0 for row in metrics['rps']):
            # Histogram quantiles are undefined when no requests occurred in the window.
            assert all(math.isfinite(value) or math.isnan(value) for value in values)
            continue
        assert all(math.isfinite(value) for value in values), (name, metrics[name])
        if name != 'score_p50':
            assert all(value >= 0 for value in values), (name, metrics[name])
    for name in ('requests', 'inference_count', 'prediction_count', 'rss_bytes', 'cpu_seconds'):
        assert len(metrics[name]) == args.replicas, (name, metrics[name])
    dashboard = get('http://127.0.0.1:3000/api/dashboards/uid/manhwa-operations')['dashboard']
    assert len(dashboard['panels']) == 11
    datasource = get('http://127.0.0.1:3000/api/datasources/uid/prometheus')
    assert datasource['url'] == 'http://prometheus:9090'
    rules = get('http://127.0.0.1:9090/api/v1/rules')['data']['groups']
    assert rules and all(rule['health'] == 'ok' for group in rules for rule in group['rules'])
    evidence = {'captured_at': datetime.now(timezone.utc).isoformat(), 'targets': models,
                'metrics': metrics, 'rules': rules, 'dashboard_title': dashboard['title'],
                'panel_count': len(dashboard['panels']), 'datasource': datasource['url']}
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(evidence, indent=2) + '\n')
    print(f'PASS: {args.replicas} scraped replicas, metrics present, 11 Grafana panels, alert rules healthy')


if __name__ == '__main__':
    main()
