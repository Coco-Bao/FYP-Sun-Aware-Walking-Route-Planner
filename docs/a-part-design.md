# A 部分代码清单与实施设计

目标：在可信的香港三维步行图上，根据统一接口返回最短/避晒路线，支持 B 尚未完成时的独立开发。第一版使用三维距离成本、查询时刻快照；暂不建模升降机等待、详细步行速度或实时定位。

本文件是一份代码清单和开发方案。共享接口/Cost 骨架、人工示例，以及第一批可复现路网准备已实现；拓扑核验与路径搜索继续按下列顺序实现。第一批使用方式和真实数据验收见 `docs/network-preparation.md`。

## 1. 整体调用关系

配置 → 原始路网读取 → 三维连接/分段 → 有向图与空间索引 → OD 接入 → 可通行性筛选 → CostProvider → Dijkstra/A* → 路线几何与指标 → API/命令行/地图展示。

与 B 的接入只有 segment exposure / CostProvider 两处，详见 `docs/ab-interface-v1.md`。代码不应在搜索循环中直接依赖 B 的建筑处理、阴影库或文件路径。

## 2. 建议代码目录

文件职责如下；每项明确标示已提供或待实现。第一轮不必一次建好所有空文件。

### 共享接入层

- `src/sunroute/contracts.py`（已提供）：Segment、Edge、RouteQuery 成本上下文、ExposureRecord、CostResult、Provider 协议和契约错误。
- `src/sunroute/costs.py`（已提供）：默认长度成本、真实/人工暴露成本及开发回退/正式实验模式。
- `src/sunroute/exposure_io.py`（待实现）：加载 B 的快照交换包，检查接口版本、重复/未知 ID、时间、网络版本与数值；实现 ExposureProvider。

### A 的路网层

- `src/sunroute/config.py`（第一批已实现范围/数据路径配置）：研究边界和路由缓冲，不写死个人绝对路径；连接容差与查询模式后续扩展。
- `src/sunroute/network/readers.py`（第一批已实现）：只读读取 PedestrianRoute 和通行/设施关联表，保留源 ID、Z、原始字段和 CRS。
- `src/sunroute/network/normalize.py`（第一批已实现）：方向、启用状态、三维长度、几何/属性检查；多部件独立保留，当前仅提供精确端点草稿。
- `src/sunroute/network/topology.py`（待实现）：验证三维端点连接、端点落在线内部时的分段、显式楼梯/升降机连接；记录修补依据。
- `src/sunroute/network/identifiers.py`（第一批已实现）：生成稳定 node_id、segment_id、edge_id，绑定来源/配置/几何/属性的 network_version；后续分段规则变化时升级。
- `src/sunroute/network/graph.py`（待实现）：构建有向多重图。保留同一节点间的不同通道，不让普通 DiGraph 覆盖平行边。
- `src/sunroute/network/access.py`（待实现）：Direction、Enabled、开放/关闭时间、跨午夜和适用日期；无法判断时返回明确 unknown，按配置处理并披露。
- `src/sunroute/network/io.py`（第一批已实现）：导出网络/属性/来源/关联表，生成 manifest 与校验值；加载时验证完整性、几何方向和版本，输出 B 使用的 segments 包。

### A 的路由层

- `src/sunroute/routing/endpoints.py`（待实现）：node_id 或人工选择入口优先；后续添加坐标到路段匹配，结合 Z/层级，返回匹配距离和依据。
- `src/sunroute/routing/overlay.py`（待实现）：坐标落在线内部时建立每次查询的临时节点/边，不修改持久网络或已有 segment_id。
- `src/sunroute/routing/search.py`（待实现）：先实现 Dijkstra，再加 A*；按有向 edge_id 回溯，调用注入 CostProvider，不按节点对丢失平行边信息。
- `src/sunroute/routing/results.py`（待实现）：路径边序列、节点序列、行进方向、几何、距离、成本来源、状态与警告；失败时不返回假路径。
- `src/sunroute/routing/metrics.py`（待实现）：同一快照下计算完整路线距离、直晒长度、绕行与改善；识别缺失/mock/default，避免基线暴露为零时除零。
- `src/sunroute/routing/service.py`（待实现）：组装 OD、访问规则、Cost、搜索和指标，保证基线/避晒使用同一匹配结果和规则。

### 输出与实验

- `src/sunroute/cli.py`（待实现）：网络准备、路线查询、OD 批量实验命令；先用于稳定接口，减少第一版前端依赖。
- `src/sunroute/api.py`（后续）：对外路线请求/响应，保持与 service 相同含义；HTTP 框架具体选择在实现时确定。
- `src/sunroute/evaluation.py`（待实现）：独立 OD 集与 alpha 扫描，保存失败/无收益案例、网络/暴露版本和性能分解。
- `scripts/prepare_network.py`（第一批已实现）：命令行入口，生成草稿网络和 B 的输入包；输出带 topology_validated=false。
- `scripts/demo_routes.py`（待实现）：默认 Cost 或人工暴露下的真正图搜索演示。
- `scripts/run_route_experiments.py`（待实现）：批量 OD 比较与输出。
- `examples/ab-interface-v1.json`、`scripts/demo_ab_interface.py`（已提供）：双方无需 GIS 数据即可运行的接口样例；目前只是候选路径成本比较。
- `tests/test_cost_contract.py`（已提供）：验证默认成本、权重切换、时间/版本/缺失策略等核心行为。
- `tests/test_network_prepare.py`、`tests/test_network_readers_gis.py`（第一批已实现）：验证三维/多部件/方向/版本/持久化及 GIS 适配。生成数据仍留在本地。

### 已有数据检查文件

本地数据检查脚本、完整检查输出和网页预览保留在开发者电脑，不随共享代码上传。对开发直接有用的结论见 `docs/data-assessment.md`。这些检查不构成最终拓扑生成器，也不应将诊断中的毫米四舍五入无条件作为正式连接规则。

## 3. 第一版接口输出

计划中的路由 service 接收：origin、destination、timestamp、alpha、network_version、mode。首轮 origin/destination 明确为 node_id 或已核验入口；先避免二维任意落点导致跨层误匹配。

返回结果至少包含：

- `status`：ok / no_path / endpoint_unmatched / exposure_unavailable / invalid_input。
- `network_version`、`exposure_version`、`timestamp`、请求 alpha。
- OD 实际匹配节点、匹配信息和使用的访问规则。
- `edge_ids`、`node_ids`、按行进方向组装的 geometry_3d；前端 GeoJSON 输出转换 XY 为 WGS84，Z 仍明确标注 HKPD，不假装已经转为椭球高。
- `distance_m`、`cost_m`、`sunlit_distance_m`、fallback/mock 边列表、cost mode 和警告。

有真实完整暴露时 `sunlit_distance_m = Σ length_m × sun_fraction`。含缺失回退时完整值为 null。默认成本可以输出真实距离，但不能输出捏造的直晒收益。

若一次真实路径混入多个 exposure_version，要拒绝或在加载阶段统一解决，不能取任意一个作为路线版本。

## 4. 默认 Cost 与 B 并行开发

运行模式默认 development：`ExposureWeightedCost()` 即可使用；没有 B 时成本返回 length_m。人工或真实 B Provider 就绪后注入同一对象接口，搜索代码不变。

默认回退等价于该边暂按 alpha=0 评分，不代表该边零直晒。部分边有真实暴露、部分边回退的路线可以用于接入调试，但其避晒推荐没有完整暴露依据，不参与正式收益实验。

evaluation 模式禁止 alpha>0 查询使用默认/人工暴露，缺失即明确失败。纯最短路径 alpha=0 不依赖 B；基线的暴露评价在选出路径后单独接入真实快照。

第一版 Cost 公式为 `length_m × (1 + alpha × sun_fraction)`，alpha 非负。Cost 不是时间；不能将直晒距离改善写成多晒几分钟或健康风险减少百分比。

## 5. 几个必须提前解决的设计点

### 多层连接与长度

只将符合源连接依据、三维位置和设施关系的点接为图节点。尤其先核实交易广场平台 0.128 m Z 间隙与 IFC 附近内部顶点接点。连接容差由案例证据制定，不全局压平 Z。

若修补涉及实际连接长度，显式保存连接段，或以节点坐标和实际边几何验证边长度下界；禁止制造零成本跨层跳跃。

### 临时 OD 分段与 B 的暴露表

把边拆成一半并不意味着两半的真实 sun_fraction 相等。第一阶段用持久 node_id/入口匹配，避免先引入这一误差。后续坐标 OD overlay 有两个选择：B 返回沿线暴露区间/采样，或对查询子段重新计算暴露；仅按整段均匀比例拆分必须标记近似并验证，不能直接进入精确实验。

### Dijkstra 与 A*

先用 Dijkstra 作为正确性基线。v1 Cost >= 三维边长度且拓扑与几何一致时，三维直线距离可作为 A* 下界。启发式必须与节点/边表示相容；若注入其他成本或修补破坏此下界，先使用 h=0，不能坚持用报告中的三维距离。

### 时间与访问规则

阴影时间先用固定快照；开放规则也按明确查询时刻和日期检查，跨午夜与节假日需测试。未知规则可在开发模式警告通过，但评估数据应选择规则已核验的 OD，或明确失败/排除政策。预计到达时刻跨关闭时间的问题留作后续时间模型扩展并披露快照限制。

### 可解释指标

基线与避晒共用 OD 接入和可通行图；路径可能存在同成本并列，测试优先核对最优成本与可行性，不要求永远同一条边序列。相对暴露改善只在基线暴露大于零时计算，保留绝对变化和无改善案例。

## 6. 实施顺序与验收

1. **接口联调**：运行现有人工样例和契约测试；A 用默认 Cost，B 独立实现 ExposureProvider 或输出 JSON。第一周即可交换最小真实样例。
2. **可复现网络**：读研究区及缓冲，记录源字段，核实端点/内部接点和跨层案例，生成有向多重图与版本化 segments 导出。
3. **基线搜索**：固定入口 OD，Dijkstra 找最短路线，处理方向/启用/时间规则；默认 Cost 独立通过人工图和真实小案例。
4. **偏好搜索**：先用 mock 暴露验证 alpha=0 与权重切换；再接入 B 真实快照，检查数据版本与缺失状态。
5. **展示与评价**：输出路线图、统一指标和性能记录；确认真实数据正确后再优化 A* 或扩大区域。
6. **功能扩展**：分段指引、坐标 OD、定位/重规划；升降机等待和详细时间模型在已有结果稳定后加入。

必要测试按行为组织：错误跨层不能连、真实内部接点正确分段、方向/开放规则生效、平行边正确保留、拆分长度守恒、default 不优化边数、alpha=0 恢复最短成本、权重切换符合人工图、版本和缺失数据不被掩盖、OD 匹配一致。

性能记录分开统计读取/预处理、OD 匹配、暴露读取、路径搜索和完整查询，不把 B 离线计算当成零系统成本。

## 7. 文件归属与提交建议

A 主要维护 network、routing、CLI/service 和实验模块；B 主要维护其 building/shadow/exposure 实现；contracts、Cost 单位/公式和最小样例共同维护。可给 B 独立模块目录，避免双方反复编辑同一个搜索文件。

目前只提供可运行的接口骨架、人工样例和设计文档，不创建所有未来模块空壳。后续根据上述验收逐步实现，开始和提交前查看 partner 的最新修改。
