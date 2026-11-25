# 新窗口交接：一天内的时变暴露与路网

交接日期：2026-11-25。本文用于在新对话中继续工作，描述的是本机当前工作区，不仅是 Git 已提交版本。

## 1. 用户接下来要做什么

项目是香港中环避晒步行路线 FYP，计算机与统计联合方向。用户接下来希望开展“一天的时变图”。2026-11-25 已清理额外三个离散演示时刻，当前仅保留 10:00 基线和自由日期时间输入。当前尚未确定全天时段、时间步长、存储组织、插值或真正的到达时刻路由方案。

先与用户明确两种不同目标，不要擅自把它们视为同一件事：

1. **全天快照序列**：预计算一天不同时间的暴露图；用户选择时刻后，整条路线使用该时刻的暴露。从当前单时刻基线扩展到日级数据组织。
2. **步行过程中的时变规划**：按出发时间和沿途行走时间，使用到达各路段时的暴露。需要明确速度、等待、时间状态与搜索正确性；现有静态搜索不是自动适用。

可先完成全天暴露数据基础，再决定是否扩展到第二种，但这只是建议，尚未得到用户对具体范围的确认。

用户希望合作式讨论，先理解研究意图再给建议；避免防御性说明和无谓确认。明确区分已实现、已验证与后续设想。不自行提交或推送代码。

## 2. 工作区与运行环境

- 当前仓库：`/Users/shuixinyu/Desktop/FYP/FYP-Sun-Aware-Walking-Route-Planner`。
- Python：`/Users/shuixinyu/Desktop/FYP/my_ds_env/bin/python`。仓库内可使用 `../my_ds_env/bin/python`，包含 GIS 依赖。
- 分支：`integration/partner-latest`。
- 当前 HEAD：`a6ff4df Improve map UI and apply fixed shelter exposure rules`（交接时核查）。
- 远程：`https://github.com/Coco-Bao/FYP-Sun-Aware-Walking-Route-Planner.git`。
- 多时刻、环境图层和建筑接入等工作仍含未提交修改及未跟踪文件；开始时运行 `git status`，保留现有工作，不要 reset/clean。
- `data/processed` 是符号链接，实际指向 `../../FYP-Sun-Aware-Walking-Route-Planner-test/data/processed`。不要删除链接或误以为该目录数据不存在。
- `data/raw/`、`data/processed/`、GDB 和 ZIP 被 Git 忽略；源码推送不包括本地数据。
- 演示地址：`http://127.0.0.1:8765/`。重启前检查端口进程及命令，避免误杀其他服务。

## 3. 当前研究模型

目标是在香港多层步行网络上，以有限的距离／时间代价减少直接日晒暴露。当前指标是直晒长度与比例，不是 UV 剂量或完整热舒适指标。

路段成本为 `C = L × (1 + αf) = L + αE`：L 为三维弧长，f 为直晒长度比例，E 为直晒长度。α=0 是最短距离，增大 α 表示更重视避晒。当前不是硬性绕行预算约束。

当前每次查询是固定时刻快照：不根据到达时间更新太阳与开放规则，不计等待时间。前端显示的步行分钟数是距离按 75 m/min 换算，尚不是用于推进搜索时间的状态模型。

### 路网

- 本地包：`data/processed/network-2026-10-16/`。
- network_version：`net-fd3fd99015096dfe5c91709032419e257cfe3fc4523f038ba8f032ae15f97dc9`。
- 7,412 条物理分段，约 6,507 个节点；物理分段和有向边分开记录，正反向共享 segment_id。
- XY 为 EPSG:2326，单位米；道路 Z 为 HKPD / EPSG:5738。不能把 Z≈0 当地面标准。
- 核心框 WGS84：`[114.154, 22.2795, 114.1625, 22.287]`，顺序为西、南、东、北。
- 实际路网 XY 范围约 `[833618.15, 815302.41, 835280.33, 816603.88]`。
- 原始行人 GDB：`/Users/shuixinyu/Desktop/FYP/3D_Pedestrian_Network_FGDB/3DPN_P2.gdb`。

### 阴影／暴露

- 建筑输入：`/Users/shuixinyu/Desktop/FYP/Building_Outline.gdb` 的 Building 图层。
- 建筑为轮廓在 BaseHeight—TopHeight 之间拉伸的实心柱体。
- 道路按三维弧长切为等长区间，区间长度不超过 5 米；区间中点在路面 Z 上方 1.5 米向太阳发射射线，检测建筑遮挡。
- 太阳位置为试点中心 `(lat=22.28325, lon=114.15825)`，使用 `shadow.py` 中 NOAA 近似公式，香港时间必须带时区。
- 默认 `--missing-height-policy zero`：建筑 BaseHeight/TopHeight 缺失或无效时视为零相对高度，不投影；不是把绝对 TopHeight 填为 0。旧 uncertain 模式仍可显式使用。
- 固定遮荫：`Location=2` 为室内；否则 `FeatureType=2 AND WeatherProof=1` 为有盖天桥。这些段跳过射线检测，f 恒为 0，状态 `confirmed_covered`。人工补接线不继承父路段的固定遮荫断言。
- 其他完整数值为 `computed`。当前基线无 missing/failed/uncertain。
- 阴影投射建筑范围按太阳方向及高度上界动态扩展；低太阳高度角会显著扩大范围。不能直接把显示建筑范围当投影建筑范围。

## 4. 当前基线与已退役的离散演示

当前只保留 **2026-10-13 10:00，香港时间 UTC+08:00**，目录为 `data/processed/exposure-fixed-cover-2026-11-24/`，太阳高度角 46.55°、方位角 129.49°。

12:00、14:00、17:00 额外演示快照已移出 processed，存放于项目外 `/Users/shuixinyu/Desktop/FYP/archive/retired-demo-snapshots-2026-11-25/`，仅供历史研究参考。对应的 additional-shade-output 参数、多快照注册表、演示下拉框和逐时刻显示缓存均已删除。不要重新引入这些临时演示接口作为全天方案。

基线目录含：


- `exposure_snapshot.development.json`：按 segment_id 记录暴露，绑定网络、版本、时刻。
- `samples.csv`：22,243 个中点的 XYZ、接收高度和 sunlit/shaded/uncertain 状态。
- `segments.csv`：三维长度、高度统计、采样计数、比例和固定遮荫来源。
- `summary.json`：太阳位置、采样参数、源指纹、投影范围及计数。
- 两个 SVG：高度及直晒检查图。
- `execution.json`：依赖、各阶段耗时和上述六个输出文件的 SHA256。

基线为 1,276 条 confirmed_covered（1,009 indoor、267 其他 covered_footbridge），6,136 条 computed。

当前模型版本为 `vertical-prism-route-ray-sampling-fixed-cover-zero-v2`。**同参数的不同时间快照可能具有相同 exposure_version；缓存必须同时包含 timestamp，不能只按 exposure_version 区分。**

当前太阳最高点约为当天 12:09、高度角 60.25°，因此新增 12:00 作为正午演示。太阳高度角最高不保证全网直晒比例最高。

`execution.json` 中四次单次总耗时依次约为 17.62、5.63、38.40、154.01 秒，为退役前保留的历史测量，执行条件不同，不作为横向性能结论。17:00 的投射搜索上界约 4.17 km；全天计算应特别检查近地平线时段的成本，不能按中午耗时简单外推。

## 5. 数据流、接口与关键代码

```text
network package + Building GDB + timestamp
    → compute_exposure.py / shadow.py
    → 每时刻 snapshot + samples + summary
    → load_snapshot + load_shade_map 校验
    → serve.py / Application
    → 路线查询及前端对应时刻阴影
```

优先阅读：

| 文件 | 作用 |
|---|---|
| `src/sunroute/shadow.py` | 太阳位置、建筑读取与索引、射线、采样、单时刻导出 |
| `src/sunroute/shelter.py` | 固定遮荫规则 |
| `scripts/compute_exposure.py` | 单时刻 CLI 入口 |
| `scripts/check_shadow_output.py` | 输出与网络、样本、快照、校验值的一致性检查 |
| `src/sunroute/exposure_io.py` | 严格快照契约；时刻不匹配会拒绝读取 |
| `src/sunroute/shade_map.py` | CSV 转显示区间，检查与暴露快照一致 |
| `scripts/serve.py` | 加载单一基线快照及显示数据 |
| `src/sunroute/api.py` | 校验请求与加载快照时刻一致，HTTP 接口 |
| `src/sunroute/costs.py` | L+αE 成本 |
| `src/sunroute/routing/service.py` | 固定时刻可通行图、双路线查询 |
| `src/sunroute/routing/search.py` | 当前静态 Dijkstra |
| `src/sunroute/routing/metrics.py` | 长度及暴露统计与双路线比较 |
| `src/sunroute/web/app.js` | 自由日期时间输入、基线阴影显隐和结果清除 |

当前接口：

- `/api/network.exposure` 和 `.shade_map` 描述唯一加载的基线；没有 exposure_frames 字段。
- `/api/shade` 返回基线阴影区间，不接收时刻选择参数。
- `/api/compare`、`/api/route` 检查 timestamp 与加载快照的时刻一致，不匹配时拒绝，不自动最近邻或插值。
- 前端保留自由日期时间输入，没有演示时刻下拉框。`loadShade()` 启动时加载一次；`syncShade()` 在选择非基线时间时隐藏旧阴影，返回基线时恢复。切换日期时间仍清除旧路线。
- 前端没有逐时刻阴影缓存，后端没有多快照注册表。全天 manifest、数据组织、按需加载与有界缓存需要在新研究中设计。

## 6. 单基线演示启动与生成命令

在仓库根目录：

```sh
../my_ds_env/bin/python scripts/serve.py \
  --network data/processed/network-2026-10-16 \
  --exposure data/processed/exposure-fixed-cover-2026-11-24/exposure_snapshot.development.json \
  --shade-output data/processed/exposure-fixed-cover-2026-11-24 \
  --map-context data/processed/map-context.json \
  --environment-context data/processed/environment-context.json \
  --open-browser
```

单时刻计算例子；output 必须为新目录，不能覆盖现有快照：

```sh
../my_ds_env/bin/python scripts/compute_exposure.py \
  --network data/processed/network-2026-10-16 \
  --buildings ../Building_Outline.gdb \
  --timestamp 2026-10-13T13:00:00+08:00 \
  --missing-height-policy zero \
  --output data/processed/exposure-new-run

../my_ds_env/bin/python scripts/check_shadow_output.py \
  --network data/processed/network-2026-10-16 \
  --output data/processed/exposure-new-run
```

当前单时刻 CLI 拒绝太阳高度角 ≤0 的时刻。全天方案需要明确夜间如何表示、日出日落边界及是否采用太阳高度角阈值，不能直接对 00:00—23:59 循环并假设都可计算。

## 7. 已完成但不要在新任务中误改的部分

### 前端与环境层

前端是原生 HTML/CSS/JS + SVG，尚未迁移 Google Maps，也不是 React/MapLibre。繁体、简体、英文均有，地名文字白色四向阴影半径 3px；悬停白底与街道描边已移除。

路线颜色和 UI 为用户反复调整的版本；保持当前风格，不重新引入开发声明或人工海岸线。固定遮荫灰紫色，几何遮阴蓝色，直晒橙色；MTR 使用专用形状符号。

环境数据：`data/raw/ib1000-central-2026-11-24/` 有 19 个官方图幅包、来源与 SHA256、`central-map-context.gpkg`。展示输出为 `data/processed/environment-context.json`，共 195 个环境对象，通过“地理环境”开关显示在建筑与路网下面。不参与阴影或 Cost，没有构造完整维港海水面。

### 建筑选点

已实现命名建筑搜索、名称和底面点击。保留源关联；缺少关联时从建筑外边界 30 米内的室外普通步行节点匹配，支持版本绑定的人工覆盖。目标与接入点分开显示，虚线不计入路线指标。

万兴大厦：`building:1103124282`，自动匹配皇后大道中节点，距外边界约 1.71 米；往返香港站已通过实际查询。

**用户已明确决定：路段投影＋查询临时节点、任意地图位置选点延后，并在“全图任意点击”工作中一并实现。本次全天时变任务不要顺带实现。**当前仍使用已有节点匹配。方案保存在 `docs/segment-snapping-plan.md`，只是计划。

Google Maps 只讨论过未来替换前端展示，尚未实施。后端路网与避晒搜索仍由本项目负责。

## 8. 已知问题与测试

- 3 号码头因开放规则含公众假期条件，而服务未接入假期日历，相关段为 unknown 并被 exclude；不是阴影 missing，也不能据此认定码头关闭。时变任务不要悄悄改为放行所有 unknown。
- 前端接入错误提示仍较笼统；部分码头缺交通分类或图标受避让隐藏，暂缓处理。
- 节点稀疏导致接入位置不自然，按上述决定延后。

最近完整测试：Python **163 项，162 通过，1 失败**；JavaScript **14 项全部通过**。

已有失败：`tests/test_evaluation.py:79`，`EvaluationTests.test_missing_exposure_and_failures_not_filtered`。没有 exposure provider 时，测试期望 normal 案例全部 outcome=exposure_incomplete，实际不满足。此前已在未修改 HEAD 中复现；不要将其当作新任务回归，也不要为了清零而直接放宽断言。

```sh
../my_ds_env/bin/python -m unittest discover -s tests
node --test tests/test_i18n.js tests/test_place_labels.js
git diff --check
```

HTTP 测试需要监听本机临时端口；受限沙箱里的 PermissionError 不等于实现失败。

## 9. 建议新窗口先讨论的设计问题

1. “时变图”先覆盖全天快照，还是也要求按行走到达时间优化路线？
2. 第一批是否仍用 2026-10-13？时间步长先试什么值，怎样用敏感性实验比较？不要未经讨论就固定 5／10／15 分钟。
3. 计算日间窗口如何定义？夜间设零直晒、开放规则继续生效的行为怎样表达？低太阳角是否设置阈值或范围策略，如何记录其影响？
4. 如何复用网络加载、建筑读取、空间索引和道路采样？投射范围随时刻变化，复用优化要保持几何结果一致。
5. 时间选择采用精确快照、分桶、最近邻还是插值？需要给出明确语义。二值样本不能未经说明就线性混合成真实阴影。
6. 存储哪些研究数据、哪些前端显示数据？是否使用日级 manifest、分块文件、按需加载及缓存上限？原始逐时输出仍须可追溯。
7. 如果进入真正时变搜索，先定义行走时间、优化目标、是否允许等待及跨时间区间的暴露累计。不能仅在现有单标签 Dijkstra 中按到达时间读数据，就假定搜索正确。

## 10. 相关文档

- `docs/project-status-2026-11-24.md`：持续更新的项目状态，最后更新 2026-11-25。
- `docs/shadow-exposure.md`：阴影模型、输出、基线启动说明。
- `docs/building-access.md`：当前建筑 demo 接入规则。
- `docs/environment-map.md`：环境图层准备与显示。
- `docs/segment-snapping-plan.md`：已整理、明确延后的路段投影方案。
- 历史 `docs/b-delivery-status.md` 等包含旧 missing 计数，不代表当前零缺失和固定遮荫版本。

建议新对话开场：

> 请先阅读这份交接文档和列出的当前实现。接下来我想开展一天内的时变暴露／路网工作。先与我确认全天快照和步行到达时刻规划的范围，再讨论时间采样、计算复用、存储与缓存方案。保留现有10:00 基线、建筑节点匹配和 UI；路段投影与全图任意选点已决定延后。
