# 国债收益率时序预测系统的离线实现

本目录是演示应用和毕业论文的对应代码。完整包已含运行环境及构建产物。以下命令用于复核与二次开发，均在本目录执行。

## 数据与模型

原始来源为[中债国债收益率曲线历史查询](https://yield.chinabond.com.cn/cbweb-pbc-web/pbc/showHistory?locale=cn_ZH)。`curve.csv` 是按日期排序的八期限曲线，单位为百分数。下载脚本 `download.py` 按年份请求，每次运行会更新快照文件。只有更换数据时才需在工作副本中运行。训练缓存和单页版都不需要网络。

`features.js` 从 61 行曲线得到 60 次变化及期限、曲线、日历特征。`export.cjs` 输出训练输入，`train.py` 只在 CUDA 上拟合模型。训练、验证、测试分别为 29,160、3,920 和 7,824 个期限与日期组合。步长均为 1、5、10 个有效观测日。分位数的变动单位为基点，实际水平由起点收益率加上变动除以 100 得到。`intervals.py` 比较固定和滚动基准。

训练段的最远标签截至 2020 年末，验证起点在 2021 至 2022 年且最远标签不跨到 2023 年，测试起点从 2023 年开始。标准化统计仅使用训练段。模型保存在 `model.json`，同时包含参数、标准化常量和验证损失记录。`test.csv.gz` 为逐笔结果，`metrics.json` 为固定样本汇总。请在工作副本中更改数据或重新训练，以免覆盖交付记录。

## 开发环境

复现实验使用 Python 3.11、NumPy 2.4.6、pandas 2.2.3、PyTorch 2.11.0+cu130 和 NVIDIA RTX 4090。仅开发或重训需要这些依赖。Node.js 24 需要在 PATH 中，随包 `runtime` 已提供 Node.js 24.24.0 的 Windows x64、macOS arm64/x64 和 Linux x64 文件。

```bash
python -m pip install -r requirements.txt
python audit.py
python verify.py
python build.py
node --disable-warning=ExperimentalWarning ../artifact/release/service/server.cjs
```

`audit.py` 从实际行情复核标签日期和基准。不要加 `-O`，它会关闭 Python 的断言。`verify.py` 比较所有测试起点的 JavaScript 推理与 GPU 导出值。上述检查和构建无需 GPU。离线演示无需执行 pip。

`build.py` 生成 `../artifact/release/` 下的 HTML、service、mysql 和启动脚本。脚本依赖同级 `runtime`，分发时把完整包中的该目录一并复制过去。只改页面可执行 `python build.py --ui`。如已改变行情或权重，先在新工作目录重建全部产物，避免把旧 local.sqlite 的追加行带入新快照。

```bash
node acceptance.cjs ../artifact/release/service
node acceptance.cjs ../artifact/release/service --benchmark
```

验收脚本使用临时副本，覆盖预测与核对、无效日期、访问控制、数据追加、重启和还原。计时按每类请求预热 10 次再采集 100 次。

## 在 GPU 上重新拟合

预先在开发环境安装匹配显卡驱动的 CUDA 版 PyTorch。本次使用的构建版本记录在 `metrics.json`。然后运行以下命令。

```bash
python -c "import torch; print(torch.__version__); assert torch.cuda.is_available()"
python train.py
python audit.py
python verify.py
python build.py
```

脚本没有 CPU 训练回退。不同硬件、驱动和软件版本可能产生浮点差异。日常推理使用随包的参数，普通电脑可以运行。

## 文件职责

| 模块 | 职责 |
| --- | --- |
| ui.js、market.js、forecast.js、app.js、style.css | 导航、图表、历史回放、预测和管理 |
| engine.js | 按日期截取窗口，查询、导出、批量推理与可选追加 |
| server.cjs | HTTP、SQLite、管理会话和子进程通信 |
| worker.cjs、features.js、inference.js | 计算特征及模型前向传播 |
| vendor | ECharts 及其许可、第三方声明 |
| launchers | Windows、macOS 和 Linux 的启动脚本 |

启动后只监听 127.0.0.1。浏览器向同源 `/api/` 发送 JSON POST。可在请求记录中查看 catalog、dashboard、analysis、predict、replay、batch、export、experiments、models 等响应。管理操作由临时会话保护。原始行情与固定评估在 market.sqlite，本机修改、操作和预测历史在 local.sqlite。完整关闭服务后再搬移数据库。

## 可选的数据库核对

在一个空的 MySQL 8 环境按顺序执行 `01-schema.sql` 与 `03-market.sql`，写入 `cny_yield` 的期限字典和 41,624 条期限日数据。如需核对完整评估，再执行一次 `04-evaluation.sql`。五张 `portable_` 前缀的表保留有效行情、模型登记、配置、分步长指标及逐笔测试结果。训练参数在 model.json 中，演示期间的个人操作仅保留在本机。请避免对已有业务库执行初始化脚本。

```sql
SELECT trade_date, maturity_code, ytm FROM yield_curve_daily
WHERE trade_date = '2026-11-20' AND maturity_code = '10Y';
```

案例结果为 1.5803%。MySQL 仅为独立核对与原分层开发提供材料，不参与离线版日常请求。
