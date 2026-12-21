"""Small load test: many parallel GET requests, then a summary.

Usage: python3 demo/load_test.py [URL] [REQUESTS] [WORKERS]
Default: http://localhost:8080/api/devices 2000 20
Needs only Python 3 (standard library).
Exit code 1 when any request did not get 200, so it also works as a check.
"""
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor


def one_request(url):
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            response.read()
            status = response.status
            backend = response.headers.get("X-Backend", "?")
    except urllib.error.HTTPError as error:
        status = error.code
        backend = error.headers.get("X-Backend", "?")
        error.close()
    except OSError:
        status = "error"
        backend = "-"
    return status, backend, time.perf_counter() - start


def percentile(sorted_values, share):
    return sorted_values[min(len(sorted_values) - 1, int(len(sorted_values) * share))]


def main():
    url = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8080/api/devices"
    total = int(sys.argv[2]) if len(sys.argv) > 2 else 2000
    workers = int(sys.argv[3]) if len(sys.argv) > 3 else 20

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(one_request, [url] * total))
    elapsed = time.perf_counter() - started

    times = sorted(result[2] for result in results)
    print(f"{total} requests, {workers} at a time, {elapsed:.1f} s, {total / elapsed:.0f} req/s")
    print(f"latency: median {percentile(times, 0.5) * 1000:.0f} ms, 95% {percentile(times, 0.95) * 1000:.0f} ms")
    print("status:", dict(Counter(result[0] for result in results)))
    print("answered by:")
    for backend, count in Counter(result[1] for result in results).most_common():
        print(f"  {backend}: {count}")

    failed = sum(1 for result in results if result[0] != 200)
    if failed:
        print(f"FAILED: {failed} of {total} requests did not get 200")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
