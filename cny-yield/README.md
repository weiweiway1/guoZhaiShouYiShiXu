# cny-yield —— 基于深度学习的国债收益率时序预测系统

毕业设计项目 monorepo。需求与设计文档见 `docs/`。
（沿革：原 astock-vol/A股行业指数波动率系统，2026-10-29 题目变更改版，工程框架复用。）

## 结构

```
cny-yield/
├── app-server/      # Spring Boot 3 主服务（业务 API / 鉴权 / 调度）
├── model-service/   # FastAPI + PyTorch 推理微服务
├── pipeline/        # 曲线采集 / 质量校验 / 特征 / 训练 / 评估（Python 包）
├── frontend/        # Vue3 + ECharts
├── deploy/          # docker-compose.yml（唯一容器编排入口）+ 初始化 SQL
└── docs/            # 需求分析、概要设计
```

## 快速开始

```bash
cd deploy
docker compose up -d                      # 启动 MySQL 8 + Redis 7
docker compose --profile pipeline up -d   # 加启数据管道
docker compose --profile app up -d        # 全栈（app-server / model-service / nginx 前端）
```

全栈启动后，浏览器访问 **http://localhost:8080**（前端 SPA：仪表盘 / 曲线分析 / 收益率预测 / 模型对比）。
MySQL/Redis 端口仅绑定 127.0.0.1 供宿主机开发调试，最终部署可移除。
容器内统一时区 `TZ=Asia/Shanghai`。

## 数据管道（M1）

```bash
# 全量回补中债国债收益率曲线（约 2008 至今，按年分片）
docker compose run --rm pipeline python -m pipeline.backfill --start 2006-01-01

# 增量更新（从库内最后日期所在年续拉）
docker compose run --rm pipeline python -m pipeline.backfill
```

数据源：akshare `bond_china_yield`（中债官网），8 个期限点（3M/6M/1Y/3Y/5Y/7Y/10Y/30Y）。
质量校验：范围越界 / 重复 / 曲线完整性（FR-1.5）/ 单日变动 20bp WARN、60bp ERROR。
失败任务记录在 `task_log` 表，支持断点续传。

## 核心决策（详见 docs/，不要推翻）

1. 预测目标：各期限国债 YTM 未来 h 日水平（h∈{1,5,10}，主 h=5），点估计 + 90% 区间
2. 评估：walk-forward 滚动验证（禁止随机划分），主指标 RMSE/MAE（bp），DM 检验，分状态切片
3. 基线：随机游走（最强朴素基线）/ ARIMA / Diebold-Li；深度模型跨期限 pooled 训练（期限 embedding）
4. 免责声明：仅用于学术研究与风险分析，不构成投资建议
