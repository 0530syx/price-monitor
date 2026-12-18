# 商品价格监控爬虫 (price-monitor)

多线程商品价格监控工具：定时抓取商品价格 → SQLite 持久化历史 → 自动对比价格变动 → 降价提醒（控制台 / Webhook）。支持多数据源扩展与反爬应对（UA 伪装、限速、重试）。

## 功能特性

- ✅ 多线程并发采集，单轮 20 个商品毫秒级完成
- ✅ SQLite 存储历史价格快照，支持任意时间范围回溯
- ✅ 自动降价检测（可配置触发阈值，默认降价 5% 提醒）
- ✅ 定时循环模式（`--repeat --interval`），失败自动记录不中断
- ✅ 通知渠道：控制台日志 + 可选 Webhook（Server 酱 / 企业微信机器人等）
- ✅ 数据源插件化：实现 `PriceSource` 接口即可接入任意站点
- ✅ 内置两个数据源：当当图书畅销榜（真实源）、本地模拟商城（无网演示）

## 快速开始

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 无网络演示：本地模拟商城，每 5 秒一轮，观察降价提醒
python monitor.py --source mock --interval 5 --repeat --limit 20

# 3. 真实源：当当图书畅销榜 Top20，每小时一轮
python monitor.py --source dangdang --interval 3600 --repeat --limit 20

# 4. 单轮运行 + 推送降价到 Webhook（如 Server 酱）
python monitor.py --source dangdang --once --webhook https://sctapi.ftqq.com/你的KEY.send
```

## 参数说明

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--source` | `dangdang` | 数据源：`mock` / `dangdang` |
| `--limit` | `20` | 每轮采集商品数上限 |
| `--interval` | `3600` | 定时模式轮询间隔（秒） |
| `--repeat` | 关 | 开启定时循环（不开启则跑一轮退出） |
| `--db` | `prices.db` | SQLite 数据库路径 |
| `--alert-ratio` | `0.05` | 降价提醒阈值（5% = 价格跌幅超过 5% 才提醒） |
| `--webhook` | 无 | 降价通知的 Webhook URL |
| `--workers` | `4` | 采集线程数 |

## 运行效果

```
14:43:36 [WARNING] [降价提醒] 无线降噪耳机 Pro
  价格: 584.39 -> 481.24 (-17.7%)
  链接: https://example.com/item/无线降噪耳机
```

## 项目结构

```
price_monitor/
├── monitor.py            # 主程序：CLI、监控器、存储、通知
├── sources/
│   ├── base.py           # 数据源抽象（Product 模型 + PriceSource 接口）
│   ├── mock_store.py     # 模拟商城源（无网演示）
│   └── dangdang.py       # 当当图书畅销榜真实源
├── requirements.txt
└── prices.db             # 运行时自动生成
```

## 扩展新数据源（30 秒接入）

继承 `PriceSource` 实现 `fetch()` 即可：

```python
from sources.base import PriceSource, Product

class MyStoreSource(PriceSource):
    name = "mystore"

    def fetch(self) -> list[Product]:
        # 抓取你的目标站点，返回商品快照列表
        return [Product(product_id="p1", name="商品A", price=99.0, url="...")]
```

然后在 `monitor.py` 的 `SOURCES` 字典注册一行：`"mystore": MyStoreSource`。

## 数据表结构

- `snapshots(id, product_id, name, price, url, extra, ts)` — 历史价格快照
- `alerts(id, product_id, name, old_price, new_price, ts)` — 降价提醒流水

## 注意事项

- 抓取公开站点请遵守目标站点 robots.txt 与服务条款，本工具内置基础限速
- 长时间运行建议配合 `supervisor` / 计划任务等工具守护进程