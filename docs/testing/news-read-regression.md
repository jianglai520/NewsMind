# 新闻查询回归检查

## 前置条件

- 使用本地开发库，演示种子已执行。
- FastAPI 在 http://127.0.0.1:8000 运行。
- 演示数据未被人工修改。
- 命令在 C:\Users\如玧\Desktop\NewsMind\backend 执行。
- 以下 ID 对应当前开发库，重建数据后以最新种子输出为准。

## 隔离测试与静态检查

```powershell
Set-Location 'C:\Users\如玧\Desktop\NewsMind\backend'
.\.venv\Scripts\python.exe -B -m pytest -q --tb=short -p no:cacheprovider tests
.\.venv\Scripts\python.exe -B -m ruff check --no-cache app tests
```

## 真实 HTTP 检查

```powershell
.\.venv\Scripts\python.exe -B -m app.scripts.check_news_read_api --public-category-id 9 --hidden-category-id 10 --public-news-id 1 --hidden-news-ids 13 14 15 16 17
$LASTEXITCODE
```

参数依次表示公开分类、停用分类、公开新闻与五种隐藏样本。
五种隐藏样本为草稿、未来发布、空发布时间、归档和停用分类新闻。
必须使用真实种子样本的 ID，不能用任意不存在的 ID 替代。

## 预期结果

- 本阶段全量 169 项测试通过，Ruff 通过。
- HTTP 检查退出码为 0。
- 公开列表三页条数为 10、2、0，总数均为 12。
- 停用演示分类不出现在分类列表，其新闻列表为空。
- 公开详情为 200，五种隐藏详情为 404。
- 非法参数为 422，重复读取详情不增加 views。
- 时间以 Z 结束，分页字段为 list、total、hasMore。
- 新闻卡片不包含正文和内部状态，详情包含正文与来源字段。

## 使用边界

- 本脚本只发送 GET，不负责初始化或修复数据。
- 本脚本不替代隔离测试，不属于并发或性能测试。
- 后续新增测试后，更新本记录中的全量测试数量。
- 不记录 .env、数据库连接串、Token、密码或密钥。
