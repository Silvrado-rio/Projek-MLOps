"""Send paced traffic directly to all Compose model replicas (no load balancer)."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import time
import urllib.request

from scripts.verify_lk10 import ROOT, compose


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=float, default=180)
    parser.add_argument('--rps', type=float, default=12, help='Total offered requests per second')
    parser.add_argument('--replicas', type=int, default=3)
    parser.add_argument('--scenario', choices=['baseline', 'shifted'], default='baseline')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if not math.isfinite(args.seconds) or not math.isfinite(args.rps) or min(args.seconds, args.rps, args.replicas) <= 0:
        parser.error('seconds, rps and replicas must be finite positive values')
    urls = ['http://' + compose('port', '--index', str(i), 'api-service', '8080').strip()
            for i in range(1, args.replicas + 1)]
    payload = json.loads((ROOT / 'configs/mlflow-invocations.json').read_text())
    expected = json.loads((ROOT / 'models/serving/expected-predictions.json').read_text())['predictions']
    if args.scenario == 'shifted':
        columns = payload['dataframe_split']['columns']
        for row in payload['dataframe_split']['data']:
            # Deliberately synthetic perturbation, never used as training/evaluation data.
            row[columns.index('follows_growth_7d')] += 10.0
    body = json.dumps(payload).encode()

    def request(url):
        started = time.perf_counter()
        try:
            req = urllib.request.Request(url + '/invocations', data=body,
                                         headers={'Content-Type': 'application/json'})
            with urllib.request.urlopen(req, timeout=15) as response:
                predictions = json.load(response)['predictions']
            assert len(predictions) == len(expected) and all(math.isfinite(v) for v in predictions)
            if args.scenario == 'baseline':
                assert all(math.isclose(a, b, rel_tol=1e-7, abs_tol=1e-9)
                           for a, b in zip(predictions, expected))
            return {'url': url, 'ok': True, 'seconds': time.perf_counter() - started}
        except Exception as error:
            return {'url': url, 'ok': False, 'error': str(error)}

    started_at = datetime.now(timezone.utc).isoformat()
    started = time.monotonic()
    futures = []
    with ThreadPoolExecutor(max_workers=args.replicas * 2) as pool:
        for index in range(math.ceil(args.seconds * args.rps)):
            time.sleep(max(0, started + index / args.rps - time.monotonic()))
            futures.append(pool.submit(request, urls[index % len(urls)]))
        results = [future.result() for future in futures]
    elapsed = time.monotonic() - started
    summary = {
        'scenario': args.scenario, 'started_at': started_at,
        'finished_at': datetime.now(timezone.utc).isoformat(),
        'elapsed_seconds': elapsed, 'offered_rps': args.rps,
        'completed_rps': len(results) / elapsed,
        'requests': len(results), 'success': sum(r['ok'] for r in results),
        'per_replica': {url: sum(r['ok'] and r['url'] == url for r in results) for url in urls},
        'errors': [r for r in results if not r['ok']],
        'distribution': 'Client round-robin over separate replica endpoints; single Docker host',
    }
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary, indent=2))
    if summary['errors']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
