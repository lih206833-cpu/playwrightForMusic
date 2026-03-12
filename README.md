# Gequbao Spider

Python + Playwright 爬虫项目：通过 gequbao 搜索页面跳转到歌曲详情页并执行下载。

## Quick Start

1. 创建并激活虚拟环境（可选）
2. 安装依赖
   - `pip install -e .[dev]`
3. 安装 Playwright Chromium
   - `python -m playwright install chromium`
4. 执行下载
   - `python -m gequbao_spider run --keyword "告白气球" --limit 1 --out "C:\\1-LIHUAN\\ai-work\\gequbao\\downloads" --headless`

## Batch Keywords

- TXT/CSV 批量关键词（CSV 默认第一列为关键词，支持 `keyword` 表头）
- 示例：
  - `python -m gequbao_spider run --keywords-file "C:\\1-LIHUAN\\ai-work\\gequbao\\keywords.csv" --limit 1 --queue-concurrency 2 --poll-interval 1.0 --queue-timeout 60000 --jitter-min 0.8 --jitter-max 2.0 --headless`

## Dry Run

- `python -m gequbao_spider run --keyword "告白气球" --limit 1 --dry-run --headless`

## Output

- 下载文件: `downloads/<关键词>/`
- 任务清单: `downloads/manifest.jsonl`
- 日志: `logs/gequbao.log`
