"""商品价格监控爬虫 — 主程序

功能：
  - 多线程并发采集多个商品的价格快照
  - SQLite 持久化历史价格（按商品 + 时间戳）
  - 自动对比上次价格，触发降价提醒（控制台 / 可选 Webhook）
  - 定时循环运行（--repeat --interval），失败自动重试

用法示例：
  # 跑一轮（模拟源，5 秒一轮观察降价效果）
  python monitor.py --source mock --interval 5 --repeat --limit 20

  # 真实源：当当图书畅销榜，每小时一轮
  python monitor.py --source dangdang --interval 3600 --repeat --limit 20

  # 单轮、带 webhook 通知
  python monitor.py --source dangdang --once --webhook https://sctapi.ftqq.com/KEY.send
"""
from __future__ import annotations

import argparse
import concurrent.futures as futures
import logging
import sqlite3
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from sources.base import PriceSource, Product
from sources.dangdang import DangDangSource
from sources.mock_store import MockStoreSource

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("price-monitor")

SOURCES: dict[str, type[PriceSource]] = {
    "mock": MockStoreSource,
    "dangdang": DangDangSource,
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id TEXT NOT NULL,
    name       TEXT NOT NULL,
    price      REAL NOT NULL,
    url        TEXT DEFAULT '',
    extra      TEXT DEFAULT '',
    ts         REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_product_ts ON snapshots(product_id, ts);
CREATE TABLE IF NOT EXISTS alerts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id TEXT NOT NULL,
    name       TEXT NOT NULL,
    old_price  REAL,
    new_price  REAL,
    ts         REAL NOT NULL
);
"""


class PriceMonitor:
    """核心监控器：采集 -> 存档 -> 降价检测 -> 通知。"""

    def __init__(
        self,
        source: PriceSource,
        db_path: str = "prices.db",
        alert_ratio: float = 0.05,
        webhook: str | None = None,
        max_workers: int = 4,
    ) -> None:
        self.source = source
        self.db_path = Path(db_path)
        self.alert_ratio = alert_ratio
        self.webhook = webhook
        self.max_workers = max_workers
        # SQLite 连接必须按线程隔离，线程池 worker 各自持有连接
        self._local = threading.local()
        self._local.conn = sqlite3.connect(self.db_path)
        self._local.conn.executescript(_SCHEMA)
        self._local.conn.commit()

    @property
    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.db_path)
            conn.executescript(_SCHEMA)
            conn.commit()
            self._local.conn = conn
        return conn

    # ---------- 存储 ----------
    def _save(self, product: Product) -> None:
        self._conn.execute(
            "INSERT INTO snapshots(product_id, name, price, url, extra, ts) "
            "VALUES (?,?,?,?,?,?)",
            (product.product_id, product.name, product.price, product.url,
             str(product.extra), time.time()),
        )
        self._conn.commit()

    def _last_price(self, product_id: str) -> float | None:
        row = self._conn.execute(
            "SELECT price FROM snapshots WHERE product_id=? "
            "ORDER BY ts DESC LIMIT 1", (product_id,)
        ).fetchone()
        return row[0] if row else None

    def _log_alert(self, product: Product, old: float) -> None:
        self._conn.execute(
            "INSERT INTO alerts(product_id, name, old_price, new_price, ts) "
            "VALUES (?,?,?,?,?)",
            (product.product_id, product.name, old, product.price, time.time()),
        )
        self._conn.commit()

    # ---------- 通知 ----------
    def _notify(self, product: Product, old: float) -> None:
        msg = (f"[降价提醒] {product.name}\n"
               f"  价格: {old:.2f} -> {product.price:.2f} "
               f"(-{(1 - product.price / old) * 100:.1f}%)\n"
               f"  链接: {product.url or 'N/A'}")
        log.warning(msg)
        if self.webhook:
            self._post_webhook(msg)

    def _post_webhook(self, text: str) -> None:
        try:
            import requests
            requests.post(self.webhook, json={"text": text}, timeout=10)
        except Exception as exc:  # noqa: BLE001 通知失败不影响主流程
            log.error("webhook 发送失败: %s", exc)

    # ---------- 采集 ----------
    def _collect_one(self, product: Product) -> tuple[Product, float | None, bool]:
        """采集并持久化单个商品；返回 (商品, 上次价, 是否降价)。"""
        old = self._last_price(product.product_id)
        self._save(product)
        dropped = old is not None and old > 0 and product.price < old * (1 - self.alert_ratio)
        if dropped:
            self._log_alert(product, old)
        return product, old, dropped

    def run_once(self) -> dict:
        """执行一轮采集，返回统计信息。"""
        try:
            products = self.source.fetch()
        except Exception as exc:  # noqa: BLE001
            log.error("本轮抓取失败: %s", exc)
            return {"ok": False, "error": str(exc), "scanned": 0, "alerts": 0}

        alerts = 0
        with futures.ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            for product, _old, dropped in pool.map(self._collect_one, products):
                if dropped:
                    alerts += 1
                    self._notify(product, _old)

        log.info("本轮完成: 扫描 %d 个商品, 降价提醒 %d 条", len(products), alerts)
        return {"ok": True, "scanned": len(products), "alerts": alerts}

    def run_forever(self, interval: int) -> None:
        log.info("进入定时模式，每 %d 秒一轮。Ctrl+C 退出", interval)
        try:
            while True:
                self.run_once()
                time.sleep(interval)
        except KeyboardInterrupt:
            log.info("已停止")

    def close(self) -> None:
        self.source.close()
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            conn.close()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="商品价格监控爬虫")
    p.add_argument("--source", choices=sorted(SOURCES), default="dangdang",
                   help="数据源（mock=本地模拟演示, dangdang=当当畅销榜）")
    p.add_argument("--limit", type=int, default=20, help="采集条数上限")
    p.add_argument("--interval", type=int, default=3600, help="定时循环间隔（秒）")
    p.add_argument("--repeat", action="store_true", help="定时循环，默认跑一轮即退出")
    p.add_argument("--db", default="prices.db", help="SQLite 数据库路径")
    p.add_argument("--alert-ratio", type=float, default=0.05,
                   help="降价提醒阈值（默认 5%%）")
    p.add_argument("--webhook", default=None, help="降价通知 Webhook URL（可选）")
    p.add_argument("--workers", type=int, default=4, help="采集线程数")
    p.add_argument("--once", action="store_true", help="显式单轮模式")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    src_cls = SOURCES[args.source]
    source = src_cls(limit=args.limit) if args.source == "dangdang" else src_cls(count=args.limit)

    monitor = PriceMonitor(
        source=source,
        db_path=args.db,
        alert_ratio=args.alert_ratio,
        webhook=args.webhook,
        max_workers=args.workers,
    )
    try:
        if args.repeat and not args.once:
            monitor.run_forever(args.interval)
        else:
            monitor.run_once()
    finally:
        monitor.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())