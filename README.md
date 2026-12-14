# 每日新闻看板

每天早上自动抓取 25 个新闻源的 RSS,由 Claude 筛选、合并同一事件的多家报道,生成一页简体中文的晨间简报。

- 看板:https://jiran-dengke.github.io/news-dashboard/
- 往期:页面最下面的“往期”,或者 `output/archive/`

## 怎么运行

GitHub Actions 每天韩国时间 7:00 左右运行 `.github/workflows/daily.yml`:抓新闻 → 生成 `output/index.html` → 提交回仓库 → 发布到 GitHub Pages。
也可以在仓库的 Actions 页面里手动点 “Run workflow”。

需要一个仓库 Secret:`CLAUDE_CODE_OAUTH_TOKEN`(在自己的电脑上运行 `claude setup-token` 得到)。令牌失效后看板会退回成未经筛选的原始标题,页面顶上会有提示;重新生成令牌、更新 Secret 即可。

## 本机运行

```sh
uv run --script build.py            # 正常生成
uv run --script build.py --no-ai    # 跳过 AI,只生成原始标题
```

增删新闻源:改 `feeds.py`。
