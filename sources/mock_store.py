"""本地模拟商城源：生成随时间波动的价格序列，用于无网络环境下演示完整监控链路。

价格 = 基准价 * (1 + 正弦波动 + 随机噪声)，并随机出现"促销降价"，
方便观察降价提醒、SQLite 存档、汇总报表等全部功能。
"""
from __future__ import annotations

import math
import random
import time

from .base import PriceSource, Product

NAMES = [
    "机械键盘 87 键热插拔", "27 寸 4K 显示器", "无线降噪耳机 Pro",
    "人体工学椅", "1TB NVMe 固态硬盘", "便携咖啡机", "智能手环 8 代",
    "升降电脑桌 1.4m", "4K 运动相机", "桌面充电站 100W",
    "蓝牙音箱 360°", "电竞鼠标 26000DPI", "USB-C 扩展坞 8 合 1",
    "护眼台灯 全光谱", "NAS 双盘位", "便携显示器 15.6 寸",
    "机械轴体 45 颗", "桌面理线器套装", "显示器支架 双屏", "加湿器 静音大雾量",
]


class MockStoreSource(PriceSource):
    """演示用模拟数据源：价格围绕基准价波动，偶发真实降价。"""

    name = "mock"

    def __init__(self, count: int = 20, seed: int | None = None) -> None:
        self.count = count
        self._rng = random.Random(seed)
        self._base: dict[str, float] = {}
        self._drop: dict[str, bool] = {}
        for i, n in enumerate(NAMES[:count]):
            self._base[n] = self._rng.uniform(50, 2000)
            self._drop[n] = False

    def fetch(self) -> list[Product]:
        now = time.time()
        items: list[Product] = []
        for name, base in self._base.items():
            wave = math.sin(now / 300 + self._rng.random() * 6) * 0.03   # 缓慢市场波动 ±3%
            noise = self._rng.gauss(0, 0.01)                            # 随机噪声
            price = base * (1 + wave + noise)
            # 约 8% 概率触发一次"促销降价 15%"，只触发一次，保持降价状态
            if not self._drop[name] and self._rng.random() < 0.08:
                price *= 0.85
                self._drop[name] = True
            items.append(Product(
                product_id=f"mock-{name[:6]}",
                name=name,
                price=round(max(price, 9.9), 2),
                url=f"https://example.com/item/{name[:6]}",
                extra={"category": "数码周边"},
            ))
        return items