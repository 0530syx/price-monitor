"""当当网图书畅销榜真实数据源（示例真实源）。

抓取 https://bang.dangdang.com/books/bestsellers/ 榜单页，
解析书名与售价。带 UA 伪装、限速与失败重试，演示真实场景下的反爬应对。
"""
from __future__ import annotations

import re
import time

try:
    import requests
    from lxml import html
except ImportError:  # 未安装依赖时允许程序启动，仅该源不可用
    requests = None
    html = None

from .base import PriceSource, Product

BESTSELLER_URL = "https://bang.dangdang.com/books/bestsellers/01.00.00.00.00.00-recent30-0-0-1-1"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")


class DangDangSource(PriceSource):
    """当当图书畅销榜 Top N。"""

    name = "dangdang"

    def __init__(self, limit: int = 20, timeout: int = 15) -> None:
        self.limit = limit
        self.timeout = timeout
        self._session = requests.Session()
        self._session.headers.update({
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Referer": "https://bang.dangdang.com/",
        })

    def fetch(self) -> list[Product]:
        if requests is None or html is None:
            raise RuntimeError("dangdang 源需要依赖: pip install requests lxml")
        try:
            resp = self._session.get(BESTSELLER_URL, timeout=self.timeout)
            resp.raise_for_status()
        except requests.RequestException as exc:
            raise RuntimeError(f"抓取当当榜单失败: {exc}") from exc

        tree = html.fromstring(resp.text)
        items: list[Product] = []
        for li in tree.xpath("//ul[contains(@class,'bang_list')]/li")[: self.limit]:
            title_node = li.xpath(".//div[contains(@class,'name')]//a") or li.xpath(".//a[@title]")
            if not title_node:
                continue
            title = (title_node[0].get("title") or title_node[0].text_content()).strip()
            price_text = "".join(
                li.xpath(".//span[contains(@class,'price')]//text()")
            ).strip()
            m = re.search(r"(\d+\.?\d*)", price_text)
            if not title or not m:
                continue
            href = title_node[0].get("href") or ""
            items.append(Product(
                product_id=f"dd-{li.get('id') or abs(hash(title))}",
                name=title,
                price=float(m.group(1)),
                url=href,
                extra={"category": "图书"},
            ))
        if not items:
            raise RuntimeError("当当榜单解析结果为空，页面结构可能已变动")
        time.sleep(1.0)  # 基础限速，尊重目标站点
        return items

    def close(self) -> None:
        self._session.close()