"""Нагрузочная проверка портала: RPS и задержки."""
from __future__ import annotations

import argparse
import statistics
import time
from concurrent.futures import ThreadPoolExecutor

import requests


def worker(session: requests.Session, url: str, timeout: float) -> tuple[int, float]:
    started = time.perf_counter()
    try:
        response = session.get(url, timeout=timeout)
        code = response.status_code
    except Exception:
        code = 0
    return code, (time.perf_counter() - started) * 1000


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:7900/")
    parser.add_argument("--requests", type=int, default=200)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--timeout", type=float, default=10.0)
    args = parser.parse_args()

    session = requests.Session()
    started = time.perf_counter()
    results: list[tuple[int, float]] = []

    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        futures = [pool.submit(worker, session, args.url, args.timeout) for _ in range(args.requests)]
        for future in futures:
            results.append(future.result())

    elapsed = time.perf_counter() - started
    latencies = sorted(ms for _, ms in results)
    ok = sum(1 for code, _ in results if code == 200)

    def pct(value: float) -> float:
        index = min(len(latencies) - 1, int(len(latencies) * value))
        return latencies[index]

    print(f"url:         {args.url}")
    print(f"запросов:    {len(results)}, успешных: {ok}")
    print(f"конкурентно: {args.concurrency}")
    print(f"время:       {elapsed:.2f} с")
    print(f"RPS:         {len(results) / elapsed:.1f}")
    print(f"среднее:     {statistics.mean(latencies):.0f} мс")
    print(f"p50/p95/p99: {pct(0.5):.0f} / {pct(0.95):.0f} / {pct(0.99):.0f} мс")


if __name__ == "__main__":
    main()
