# NewsMind

NewsMind是一个基于 FastAPI、Vue 和 Agent技术构建的新闻资讯智能平台

# 当前进度

- [x] FastAPI 工程初始化
- [x] Vue 3 工程初始化
- [x] MySQL 异步连接
- [x] 前后端健康检查
- [x] Alembic 初始化
- [x] 建立用户和新闻底座
- [x] 初始化新闻分类
- [x] 建立认证安全底座
- [x] 用户请求与响应 Schema
- [ ] 用户系统
- [ ] 新闻系统
- [ ] AI 流式问答
- [ ] 新闻 RAG
- [ ] 新闻 Agent

## 启动后端

```powershell
cd backend
uv sync
uv run uvicorn app.main:app --reload