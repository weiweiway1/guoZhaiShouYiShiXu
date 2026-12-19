# 毕设项目交接文档（最终版）

> 更新日期：2026-11-04｜项目：《基于深度学习的国债收益率时序预测系统设计与实现》
> 用途：任何一次新会话/新机器接手时的唯一入口文档。环境备忘见文末。

---

## 一、项目概览

以中债国债收益率曲线（8 个关键期限：3M/6M/1Y/3Y/5Y/7Y/10Y/30Y，2006-03 至今，
日频）为对象，构建"未来 1/5/10 个交易日收益率水平"的预测系统：
Python 数据管道 + 四种深度模型（LSTM / CNN-LSTM / LSTM-Attention / Transformer）
与三种经典基线（RW / ARIMA / Diebold-Li）在同一 walk-forward 协议下对比，
FastAPI 推理微服务 + Spring Boot 业务服务 + Vue3 前端全栈交付。
**当前状态：全部 Must/Should 需求已实现并验证，论文初稿完成，系统可一键演示。**

架构一句话：Nginx(前端 SPA+反代) → app-server(Spring Boot 3，聚合/缓存/鉴权)
→ model-service(FastAPI，统一推理协议) + pipeline(FastAPI jobs，采集/训练)
→ MySQL 8 / Redis 7 / Artifact 卷（模型工件 + Parquet + 实验图表）。

沿革备注：原题目为 A 股行业指数波动率预测（2026-10-29 换题，决策记录见
需求分析文档第 8 节），旧系统数据（申万 31 指数 89898 行）仍存档于旧 docker 卷
astock-vol_*，可弃。

## 二、成果清单

### 2.1 文档（项目根目录 + cny-yield/docs/ 双份同步）

| 文档 | 版本 | 说明 |
|---|---|---|
| 毕设-01-需求分析.md | v0.3 | 金融域（利率期限结构典型化事实）+ 软件需求（SRS 体例） |
| 毕设-02-概要设计.md | v2.0 | 架构/模块/库表/接口/部署；含题目变更沿革 |
| 毕设-03-详细设计.md | v1.0 | 数据结构/核心算法/协议落地，与真实代码一一对应 |
| 毕设-04-论文.md / .docx | **v2.0（学校结构版，1152 行）** | 按电子科大成都学院规范重构为 8 章制：每章"本章小结"、摘要 300 字+关键词 5 个、绪论六节式（选题背景/研究目的/国内外现状分节/研究内容/组织架构）、需求设计合并第 3 章、算法实现第 4 章、实验第 5 章、系统功能实现第 6 章、系统测试第 7 章、总结展望第 8 章；引用上标 [n] 按首次出现排序、参考文献半角、图表带"资料来源"标注、末尾外文原文（Vaswani 2017 摘要节选）+译文。docx 630KB（5 图嵌入/9 公式/8 表/16 上标引用）。v1.0 存档为 毕设-04-论文-v1.0存档.md |

### 2.2 系统（cny-yield/ monorepo，单份 docker-compose 管理全部容器）

- **容器**（6 个）：cny-mysql / cny-redis / cny-pipeline / cny-model-service /
  cny-app-server / cny-nginx；全部 TZ=Asia/Shanghai；对外仅 nginx:8080 与
  app-server:8081，mysql/redis 仅环回绑定（调试用）。
- **前端页面**（6 个）：仪表盘、曲线分析（状态分段底色/三因子/热力图）、
  收益率预测、模型对比、登录注册、系统管理（ADMIN）。
- **鉴权**：JWT（HS256，2h）；`/api/predict` 需登录、`/api/admin/**` 需 ADMIN；
  种子管理员 **admin / admin123**（首次启动自动创建，务必修改）。
- **调度**：app-server @Scheduled 工作日 17:00 自动触发数据更新链
  （回补→分析重算→推理重载→pred:* 缓存清理）。
- **每日更新链 / 降级 / 缓存三态 / 模型热加载**：均已实现并 E2E 验证
  （含推理超时降级返回最近成功结果并标注数据日期）。

### 2.3 数据与实验（全部真实、入库可查）

- 数据：8 期限 × 5167+ 交易日、无缺口；质量校验：范围越界 / 重复 /
  曲线完整性 / 单日变动 20bp WARN、60bp ERROR（人工复核豁免 --allow-chg-errors）。
- 协议：11 折 walk-forward（8y 训练 + 1y 验证 + 1y 测试，测试段 2015-03~2026-02），
  每模型 66,000 条预测；主指标 RMSE/MAE（bp）+ 方向命中率 + DM 检验（HAC）。
- **核心结果**（论文口径，库内 experiment_record 可复现）：

| 维度 | 结论 |
|---|---|
| 水平精度 | ARIMA 8.02bp 最优（17/24 切片优于 RW，12 显著）；RW 显著优于全部 DL；CNN-LSTM 10.43 为 DL 最优 |
| **方向预测（核心发现）** | CNN-LSTM 命中率 57.3% 各模型最高；配对 DM：h=1 **63.9% vs ARIMA 52.5%**（+11.4pp，p<0.0001），h=5 显著；DOWN 状态 59.3%；RW≈0 |
| 状态稳定性 | 各状态排序稳定（ARIMA<RW<CNN-LSTM<LSTM）；DL 方向优势集中在 DOWN |

- 图表（6 张，300dpi 中文）：/artifact/figures/ 下 walkforward / pred_overlay /
  state_metrics / dm_heatmap / attention / direction。
- 注册模型 7 个：3 基线 + 4 DL（工件 /artifact/models/*/）；ACTIVE：3 基线 +
  cnn_lstm_v1 + lstm_v1，其余 INACTIVE（管理页可切换）。

## 三、快速启动

```bash
# 0) Windows 侧启动 Docker Desktop（WSL 集成随后自动可用）：
cmd.exe /c start "" "D:\Docker\Docker\Docker Desktop.exe"
# 1) 启动全栈
cd cny-yield/deploy
docker compose up -d                        # mysql + redis
docker compose --profile pipeline up -d     # + pipeline
docker compose --profile app up -d          # + app-server / model-service / nginx
# 2) 浏览器访问 http://localhost:8080（演示入口）
```

首次构建说明：三个镜像（python/java/frontend）需 maven/npm/pip 拉依赖，
国内镜像已配置（aliyun/tuna/npmmirror）；torch 走 pytorch 官方 CPU 源。

## 四、常用运维与复现命令

```bash
cd cny-yield/deploy
# 增量数据更新（等价管理页按钮 / 17:00 定时任务）
docker compose run --rm pipeline python -m pipeline.backfill
# 全量回补（含人工复核豁免：2013 钱荒真实极端点）
docker compose run --rm pipeline python -m pipeline.backfill --start 2006-01-01 --force-full --allow-chg-errors
# 曲线分析预计算（更新链已自动串联，手动补跑用）
docker compose run --rm pipeline python -m pipeline.analysis
# 基线 / DL 实验（11 折 walk-forward；DL 单折约 1-3 分钟，全量约 2 小时）
docker compose run --rm pipeline python -m pipeline.experiments.run_baselines --folds 11
docker compose run -d --rm pipeline python -m pipeline.experiments.run_dl --folds 11   # 长任务建议 -d
# 方向维度配对显著性检验（论文 6.6.1 数字来源）
docker compose run --rm pipeline python -m pipeline.experiments.direction_analysis
# 论文图表再生成
docker compose run --rm pipeline python -m pipeline.experiments.figures
# 图表导出到宿主机
docker compose exec -T pipeline cat /artifact/figures/direction.png > /tmp/direction.png
```

## 五、关键位置

- monorepo：`cny-yield/{pipeline, model-service, app-server, frontend, deploy, docs}`
- 环境变量：`deploy/.env`（开发默认密码）；JWT 密钥在 application*.yml（生产必改）
- 数据库：cny_yield；核心表 yield_curve_daily / curve_analysis_daily /
  model_registry / experiment_record / prediction_result / task_log / user / maturity_dict
- 工件卷：/artifact/{models, parquet, experiments, figures}
- 记忆系统：本机 ~/.codebuddy/.../memory（用户画像/题目变更/容器集中管理/前端优先级/自主决策授权等）

## 六、下一步建议（优先级）

1. **论文定稿**：v2.0 已按学校 8 章结构重构（对照 学校模板/ 下附件3+结构.doc，
   两份 .doc 的提取文本同目录备查；.doc 提取方法：antiword/catdoc 免 root 解包
   或 LibreOffice 免 root 解包 soffice 转换）。剩余人工步骤：①套学校 Word 模板
   样式（标题黑体/正文宋体小四等——附件3 规范）；②Word 自动目录替换静态目录；
   ③补 2~3 篇中文参考文献；④外文翻译按学校要求篇幅可扩节选正文；⑤图 6-2 等
   表头图注位置微调。
2. 可选深化（任一都可直接扩成论文章节）：
   - 特征扩展（R007/DR007/SHIBOR）后重跑 DL——检验"信息集等价"判断；
   - 逐折分位数归档 → 区间覆盖率正式统计；
   - DL 调参与误差分解（偏差-方差）。
3. 生产化（非毕设必需）：密码/JWT 外置、监控告警、压测。

## 七、关键决策（已确认，勿推翻）

1. 预测目标 = YTM 水平（h∈{1,5,10}，主 5）+ 90% 区间；差分建模、水平评估。
2. 架构 = Spring Boot 主服务 + FastAPI 推理微服务（方案 A，前后端分离）。
3. 评估 = walk-forward（禁随机划分）+ 折内标准化 + DM 检验 + 分状态切片。
4. 所有容器统一在一份 docker-compose 管理（profiles 分阶段启用）。
5. 实验数字保持真实（可现场演示 + 入库带版本可查），论文以逻辑与技术阐释为先。

## 八、踩坑与修复记录（论文素材，答辩可讲）

0. **前端登录点击无反应**（2026-11-04）：`stores/auth.js` 把 api 模块的默认导出
  （api 对象）当成 axios 实例用，`http.post is not a function`；且 doLogin 无 catch，
   未捕获的 Promise 异常只进控制台、界面零反馈。教训一：ESM 默认导出/具名导出要分清；
   教训二：**后端 curl 测试覆盖不了前端 JS 运行时错误，SPA 必须做浏览器端 E2E**
   （本次用 playwright-core + CDP 无头浏览器复现点击 3 分钟定位，/tmp/browser-test
   留有测试脚本模板，Windows Edge 可从 WSL 直连 CDP）。
1. ARIMA 选阶 `trend=''` 非法导致静默退化为 RW；statsmodels 参数尾带 σ² 混入
   AR 系数——用差分序列 AR(p) 显式重估修复。
2. run_dl 旧版落库缺 `conn.commit()` 致实验记录丢失——改逐模型即时落库并回填。
3. **每日更新链误删已人工复核的真实极端行情**（2013 钱荒，豁免未持久化）——
   变动级校验限定 data_version，"人工复核+版本快照"闭环（数据治理章节主案例）。
4. nginx 15s 反代超时打断同步 reload——改异步热加载 + proxy_read_timeout 60s
   （"注册中心为准、热加载最终一致"的架构语义）。
5. akshare 东财通道偶发断连——新浪备通道兜底（债券曲线场景未再触发，代码保留）。

## 九、环境备忘

- Docker = Windows 侧 Docker Desktop（D:\Docker\Docker），WSL 集成随其启动自动可用；
  未启动时 `docker` 报 "could not be found in this WSL 2 distro" 属正常现象。
- 宿主机：Ubuntu 22.04 (WSL2)、7.6GB 内存、无 GPU；Python 3.10（无 venv 权限，
  全部容器内运行）；Node 24；Java 未经宿主机安装（app-server 容器内 maven 构建）。
- 关容器收工：`docker compose --profile app --profile pipeline down --remove-orphans`
  （数据卷保留，重启后数据无损）。

## 十、Win11 迁移包（2026-11-15 新增，给别人电脑用）

- 位置：**D:\cny-yield-Win11迁移包\**（约 1.1GB）：源码 + 一键部署.bat +
  backup/（MySQL 全量 SQL + 工件卷 tar）+ images/（5 个镜像离线 tar）。
- 目标机唯一前置：装 Docker Desktop（WSL2 后端）。双击 一键部署.bat 全程离线完成
  部署并自动打开 http://localhost:8080（admin/admin123）。
- 可移植性依据：compose 项目名固定 cny-yield、全相对路径、服务名互访、镜像离线导入。
- 已验证：镜像 load 全通过、SQL 在一次性容器恢复出 41360 行/7 模型、
  工件卷在临时卷完整解出（models/experiments/figures/parquet）。
- 重新打包：`bash cny-yield/deploy/migration/export-bundle.sh <目标目录>`
  （脚本已入库并同步进迁移包内）。
- 注意：本机曾出现 WSL interop 失效（cmd.exe 报 Exec format error，无法从 WSL 启动
  Windows 程序）——修复方法：Windows PowerShell 执行 `wsl --shutdown` 后重开 WSL。
  毕设-04-论文.docx（619KB，5 图嵌入 + Word 原生公式）在项目根目录，pandoc 静态
  二进制在 ~/bin/pandoc（md 改动后可自行重转）。
