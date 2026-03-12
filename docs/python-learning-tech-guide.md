# Gequbao 爬虫项目技术文档（Python 学习版 / 并发 V2）

## 1. 文档目的

这份文档面向 Python 学习者，重点讲解一个真实爬虫项目如何从“单关键词串行下载”升级到“批量关键词 + 并发排队轮询下载”。

你会学到：

- 如何把脚本做成可维护的工程（CLI、模型、测试、日志）
- 如何用 `asyncio + async_playwright` 做并发自动化
- 如何处理复杂下载链路（下载按钮 base64、排队弹窗、备用直链）
- 如何用 Pydantic、Tenacity、Pytest 做稳定性保障

项目目录：`C:\1-LIHUAN\ai-work\gequbao`

---

## 2. 当前版本能力（V2）

### 2.1 功能能力

1. 单关键词下载（兼容旧用法）
2. 批量关键词下载（TXT/CSV）
3. 歌曲任务并发执行（默认并发 2）
4. 排队弹窗轮询获取备用 MP3 直链
5. 统一结果清单输出：`downloads/manifest.jsonl`

### 2.2 批量关键词规则

- TXT：每行一个关键词
- CSV：默认第一列为关键词
- 首行若为 `keyword` 自动视作表头跳过
- 空行忽略，`#` 开头注释忽略
- 去重保序（大小写不敏感）

---

## 3. 技术栈与作用

- Python 3.11+
- `playwright`：浏览器自动化（异步版）
- `typer`：命令行入口与参数校验
- `pydantic`：配置模型与业务结果模型
- `tenacity`：关键步骤重试
- `pytest`：单元+集成测试
- `asyncio`（标准库）：并发调度与限流

---

## 4. 代码结构与职责

```text
gequbao/
├─ pyproject.toml
├─ README.md
├─ docs/
│  └─ python-learning-tech-guide.md
├─ src/
│  └─ gequbao_spider/
│     ├─ cli.py
│     ├─ crawler.py
│     ├─ downloader.py
│     ├─ keywords.py
│     ├─ models.py
│     └─ __main__.py
└─ tests/
   ├─ test_models.py
   ├─ test_downloader.py
   ├─ test_crawler_helpers.py
   ├─ test_keywords.py
   ├─ test_concurrency.py
   └─ test_integration_live.py
```

模块职责：

- `cli.py`：解析命令参数、构建配置、执行 crawler、写 manifest
- `keywords.py`：批量关键词加载与清洗去重
- `models.py`：`SpiderTaskConfig` / `DownloadResult` / `DownloadStatus`
- `crawler.py`：搜索、任务展开、并发调度、排队轮询、下载执行
- `downloader.py`：路径与文件名处理、同步/异步下载落盘

---

## 5. 关键技术讲解（结合源码）

## 5.1 Pydantic 配置模型

`SpiderTaskConfig` 的核心字段：

- 基础字段：`keyword`、`keywords_file`、`limit`、`dry_run`
- 下载控制：`timeout_ms`、`retries`
- 并发控制：`queue_concurrency`、`poll_interval_s`、`queue_timeout_ms`
- 防封参数：`jitter_min_s`、`jitter_max_s`

校验点：

- 并发最小值 >= 1
- 轮询间隔 > 0
- `jitter_min_s <= jitter_max_s`

学习点：

- 把“参数正确性”前置到模型层，减少运行时隐性错误。

## 5.2 关键词文件解析（`keywords.py`）

入口函数：`load_keywords(keyword, keywords_file)`

设计要点：

- `--keyword` 与 `--keywords-file` 互斥
- 两者至少提供一个
- 批量读取后执行规范化：
  - `strip()`
  - 注释/空行过滤
  - `casefold()` 去重保序

学习点：

- 输入规范化是批处理稳定性的第一道防线。

## 5.3 异步并发调度（`crawler.py`）

核心函数：`run_with_concurrency_limit(items, concurrency, worker)`

机制：

- 用 `asyncio.Semaphore` 限制并发上限
- 用 `slot_pool` 分配 worker 槽位编号（方便日志追踪）
- `asyncio.gather` 并发执行任务

学习点：

- 这是“受控并发”模板，可复用于爬虫、API 批处理、任务队列消费者。

## 5.4 两阶段执行模型

`GequbaoCrawler.run_async()` 采用两阶段：

1. **阶段 A（任务展开）**  
   逐关键词搜索并采集歌曲链接（按 `limit`）
2. **阶段 B（并发执行）**  
   将单曲链接展开为 `SongTask`，按并发槽执行下载流程

收益：

- 任务数量明确后再并发，调度更可控
- 某关键词失败不影响其他关键词继续执行

## 5.5 排队弹窗轮询（非阻塞等待思想）

流程：

1. 先尝试 `expect_download`
2. 失败后进入排队弹窗轮询
3. 每 `poll_interval_s` 扫描一次直链选择器
4. 命中 `.mp3` 直链则立即进入下载
5. 超过 `queue_timeout_ms` 则任务失败，不阻塞全局

学习点：

- 与“固定 sleep 30 秒”相比，轮询模型更鲁棒，且更适合并发场景。

## 5.6 Base64 下载链接解析

站点下载按钮 `href` 可能是 base64 编码字符串。  
项目通过 `_decode_base64_url()` 自动解析：

- 支持普通 base64 与 urlsafe base64
- 只接受解码后 `http/https` 链接

学习点：

- 真实项目中经常需要做“链接层的逆向还原”。

## 5.7 防封策略实现

默认“稳妥档”：

- 并发 `2`
- 点击前随机抖动 `0.8~2.0s`
- 轮询间隔 `1s`

学习点：

- 工程上优先稳定而非极限速度。

---

## 6. CLI 用法（V2）

## 6.1 安装

```bash
cd C:\1-LIHUAN\ai-work\gequbao
python -m pip install -e .[dev]
python -m playwright install chromium
```

## 6.2 单关键词 dry-run

```bash
python -m gequbao_spider run --keyword "告白气球" --limit 1 --dry-run --headless
```

## 6.3 单关键词真实下载

```bash
python -m gequbao_spider run --keyword "告白气球" --limit 1 --out "C:\1-LIHUAN\ai-work\gequbao\downloads" --headless
```

## 6.4 批量关键词 dry-run

```bash
python -m gequbao_spider run --keywords-file "C:\1-LIHUAN\ai-work\gequbao\keywords.csv" --limit 1 --queue-concurrency 2 --poll-interval 1.0 --queue-timeout 60000 --jitter-min 0.8 --jitter-max 2.0 --dry-run --headless
```

## 6.5 关键参数

- `--keyword`：单关键词
- `--keywords-file`：批量关键词文件（TXT/CSV）
- `--limit`：每关键词抓取歌曲数量
- `--queue-concurrency`：并发任务上限
- `--poll-interval`：排队轮询间隔（秒）
- `--queue-timeout`：排队超时（毫秒）
- `--jitter-min / --jitter-max`：点击前随机延迟窗口
- `--dry-run`：只跑流程不落音频文件

---

## 7. 输出与日志

- 音频输出：`downloads/<关键词>/xxx.mp3`
- 清单输出：`downloads/manifest.jsonl`（单文件追加）
- 日志输出：`logs/gequbao.log`

并发日志会包含：

- `task_id`
- `keyword`
- `slot`
- `status=QUEUING/READY/DOWNLOADING/DONE/FAILED`
- `queue_wait_seconds`

---

## 8. 测试设计（V2）

单元测试覆盖：

- 模型校验与序列化（含 jitter 窗口校验）
- 文件名清洗、路径去重、fallback HTML 防误下载
- base64 解析
- 关键词文件解析
- 并发上限控制

集成测试策略：

- 在线测试默认跳过（`RUN_LIVE_TESTS != 1`）
- 包含单关键词 dry-run 与批量 dry-run 两类集成测试

命令：

```bash
python -m pytest --basetemp .pytest_tmp
```

---

## 9. 常见问题与排查

1. `keyword or keywords_file must be provided`
- 需要传 `--keyword` 或 `--keywords-file` 其中之一

2. `keyword and keywords_file are mutually exclusive`
- 两个参数不能同时传

3. `download capture failed and no fallback href available`
- 排队弹窗中未出现可用直链，或站点行为变化

4. `no music links found from search page`
- 关键词无结果，或页面结构变更

5. `fallback URL returned HTML page`
- 回退链接不是音频直链（是中间页）

---

## 10. 学习路线建议

1. 先跑单关键词 `--dry-run`，理解页面定位与跳转
2. 再跑单关键词真实下载，观察 fallback 链路
3. 跑批量 `--keywords-file`，观察任务展开逻辑
4. 调整 `--queue-concurrency` 和 `--jitter-*`，体会吞吐与稳定性的权衡
5. 阅读 `run_with_concurrency_limit()`，复用到自己的并发项目

---

## 11. 进一步扩展方向

1. CSV 第二列支持每关键词独立 `limit`
2. 批次级 manifest（`manifest_yyyyMMdd_HHmmss.jsonl`）
3. 指标输出（成功率、平均排队时长、平均下载时长）
4. 代理/IP 池与速率限制器
5. 任务失败重试持久化（断点续跑）

---

## 12. 合规提醒

- 请只下载你有合法授权的内容
- 遵守目标站点服务条款与当地法律法规
- 控制并发与请求频率，避免给站点造成压力
