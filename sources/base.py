"""价格源抽象层：所有数据源实现 PriceSource 接口即可接入监控框架。"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Product:
    """一个可监控的商品条目。"""

    product_id: str          # 稳定唯一标识（跨轮次去重/比对用）
    name: str                # 商品名
    price: float             # 当前价格（人民币）
    url: str = ""            # 商品链接
    extra: dict = field(default_factory=dict)  # 附加字段（分类/评分等）


class PriceSource(ABC):
    """数据源接口。实现 fetch() 返回当前商品快照列表。"""

    name: str = "base"

    @abstractmethod
    def fetch(self) -> list[Product]:
        """抓取一轮商品价格快照。失败应抛异常，由上层重试。"""

    def close(self) -> None:
        """资源清理（会话、连接池等）。"""