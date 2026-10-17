# A/B 并行开发接口约定 v1.0

2026-10-17 状态更新：B 计算源码及真实开发快照已接入，契约仍为 v1；`computed` 仅为模型数值。当前仍有 missing，固定遮盖和精度未核验。历史批次的“真实 B 待接入”描述以本更新和 [交付状态](b-delivery-status.md) 为准。

这份文件可以直接发给 partner。它是首轮接口提案，供两人共同采用；调整时同步代码和样例。它不要求 B 在 A 开始开发前完成阴影或 Cost。

## 1. 两人的边界

- A 负责处理路网、生成节点/分段/有向边、OD 匹配、方向与通行规则、路径搜索和结果指标。
- B 负责建筑与固定遮盖核验、太阳位置、阴影/遮挡、路段直晒比例、暴露缓存与误差验证。
- Cost 公式共同约定，封装放在共享接入层。当前骨架由 A 提供，B 可以直接返回暴露结果，不必重复实现搜索或用户偏好权重。

主要数据流：A 导出 physical segments → B 按 segment_id 生成 exposure snapshot → CostProvider 将 exposure 与 alpha 转成有向边成本 → A 搜索。

路由只依赖 `CostProvider`；真实 Cost 实现再依赖 `ExposureProvider`。因此即使 partner 想实现整个 CostProvider，也可实现同一签名替换；本版 Cost 的单位和下界要求仍须遵守。

## 2. 单位、时间与模型

- 水平 XY：EPSG:2326，坐标顺序始终 `[easting, northing]`，单位米，即使 CRS 的正式轴描述有其他顺序。
- 道路 Z：EPSG:5738 / HKPD，单位米。B 在应用建筑高度前核实其垂直基准。
- 长度：第一版统一用原三维折线弧长 `length_m = Σ ||p[i+1]-p[i]||`。
- 时间：ISO 8601 带时区，如 `2026-10-13T12:00:00+08:00`；内部可转 UTC，同一瞬间视为同一时间。
- 第一版是查询时刻快照。一次搜索使用同一暴露时刻，不处理步行后各路段到达时刻的阴影变化。
- `sun_fraction` 是在同一 3D 弧长指标下的直晒长度比例，0–1。二维阴影求交得到的区间需映射回原三维分段并按三维长度累计，不能混用不同长度指标。
- 对 XY 投影很短、近竖直、跨不同接收高度的路段，B 应采用经验证的采样/遮挡办法；不能将二维交集长度为零直接解释成零暴露。

## 3. A → B：网络交换包

首轮使用 UTF-8 JSON。下面字段名是实际样例采用的字段，不要求 B 使用 A 的路由库。后续可用 Parquet/GeoPackage 保存同等含义。

顶层：`interface_version: "1.0"`。`network` 内含：

- `network_version`：非空版本字符串，绑定输入快照、区域、拓扑处理和分段规则；几何或分段改变就升级。
- `horizontal_crs: "EPSG:2326"`、`vertical_crs: "EPSG:5738"`。
- `length_metric: "3d_arc_length_m"`。
- `segments`：物理路段列表，B 的主要输入。
- `edges`：A 的有向路由边列表，供关联和检查。

每个 `segment` 包含：

- `segment_id`：网络版本内唯一；一个物理分段只有一个标识，正反方向共享。
- `source_route_id`：原始 `PedestrianRouteID`，用于回查，不是分段唯一标识。
- `geometry_3d`：按原始源几何方向排序的 XYZ 点数组，至少两个点；不得删除 Z。二维几何直接从 XY 派生。
- `length_m`：有限且严格大于零，必须与 geometry_3d 三维弧长相符。
- `shelter_class`：`candidate_covered` / `uncovered` / `unknown` / `confirmed_covered`。

`WeatherProof=1` 先映射为 candidate_covered；经过双方认可的核验才升级 confirmed_covered。原始 Location/WeatherProof 等字段在 A 的网络成果中保留；最小交换包不要求 B 读取全部路网属性。

每个 `edge` 包含：`edge_id`、`from_node`、`to_node`、`segment_id`、`reversed`。正向/反向边拥有不同 edge_id，但引用同一个 segment_id。reversed=true 时，行进顺序与 canonical geometry 相反。

A 另保留源线部件、分段位置和修补依据的 provenance 文件。若图节点容差连接涉及物理间隙，应保留原几何，或显式建立可回查且有几何/长度的连接段；不能修改节点坐标后让道路长度与启发式下界悄悄不一致。

当前 `scripts/prepare_network.py` 默认生成第二批网络，见 [拓扑与开放规则](topology-and-access.md)。`network.json` 保留上述契约并新增可选 nodes/阶段标记；源线已按三维端点接点分段。`topology_validated=false` 表示实地核验尚未完成，结构检查结果另存 `topology.json`。第一批草稿仍可读取，但不能混用两个 network_version 的暴露。

第二批的显式连接也是独立 physical segment，B 按其实际 geometry_3d 计算暴露。连接的 source_route_id 是回查锚点，不表示连接几何直接来自该原始记录；派生类型、两侧来源与证据见 provenance。连接 shelter_class 为 unknown。接口签名不变，但新分段必须使用新版本重新计算，不能按旧整段比例直接复制暴露。

## 4. B → A：暴露快照包

`exposure` 的顶层元信息：

- `interface_version: "1.0"`。
- `network_version`：必须与 A 输入完全一致。
- `exposure_version`：非空字符串，绑定建筑快照、算法及采样/简化参数。
- `timestamp`：本快照实际对应的带时区时间。
- `records`：按 segment_id 对齐的暴露记录。

每个 record 包含 `segment_id`、`status`、`sun_fraction`：

- `computed`：真实计算完成，sun_fraction 必须在 0–1。
- `confirmed_covered`：已按双方认可规则确认零直晒，sun_fraction 必须是 0。
- `mock`：人工测试值，sun_fraction 在 0–1；正式实验禁止使用。
- `missing` / `failed`：未得到可用结果，sun_fraction 必须为 JSON null；不能填 0。

缓存插值/最近时刻匹配由独立的时间选择层决定。首轮 CostProvider 只接受与查询时刻相同的实际快照；不能返回上一时刻记录却改写 timestamp 冒充精确结果。若以后允许近似时间，接口升级后增加请求时刻、使用时刻和近似策略。

第四批已实现 `exposure_io.load_snapshot()`：检查 interface_version、重复/未知 segment_id、数值、时间、版本和状态，并返回不可变 ExposureProvider。严格 v1 envelope 与 record 恰好采用上面列出的字段；新增字段需同步约定。development 可稀疏，evaluation 文件加载要求当前网络全部分段有 computed/confirmed_covered 记录，禁止任何 mock；见 [第四批接入与验收](exposure-comparison.md)。

## 5. 可调用接口

共享类型与 Protocol 位于 `src/sunroute/contracts.py`。

```python
class ExposureProvider(Protocol):
    def get_exposure(self, *, network_version: str, segment_id: str,
                     timestamp: datetime) -> ExposureRecord | None: ...

class CostProvider(Protocol):
    def get_cost(self, edge: Edge, query: RouteQuery) -> CostResult: ...
```

`RouteQuery` 是成本上下文，包含 network_version、timestamp、alpha，B 签名不变。第三批新增 A 的 `routing.service.RoutingRequest`，包含固定节点 OD、时刻、objective、alpha、mode 和 unknown_policy，不将 OD 参数传入 B。B 的实现可以读取预计算文件，也可以调用自己的模块，A 不依赖内部方式。

`ExposureRecord` 单条对象携带 network_version、exposure_version、segment_id、timestamp、status、sun_fraction；文件加载适配器将快照顶层元信息补到每条对象。

`CostResult` 包含 edge_id、cost_m、source、effective_alpha、sun_fraction、exposure_version、reason。Cost v1 为：

```text
cost_m = length_m × (1 + alpha × sun_fraction)
alpha >= 0，成本单位为等效米；不是步行时间，也不是健康风险分值。
```

如果 B 提供自己的 CostProvider，v1 也必须满足有限非负成本且 cost_m >= length_m，并完整返回来源信息。A 在搜索接入层检查这些条件。alpha 改变无需重算阴影；B 的暴露快照不绑定某个 alpha。

## 6. B 未完成时如何测试

已提供 `src/sunroute/costs.py` 中的 `ExposureWeightedCost`：

```python
# 默认开发模式。完全不连接 B 也可使用。
cost_provider = ExposureWeightedCost()
cost_result = cost_provider.get_cost(edge, query)
# 返回 length_m，source="default_length"，effective_alpha=0。

# B 接入后，仅替换注入的依赖。
cost_provider = ExposureWeightedCost(partner_exposure_provider)

# 正式暴露实验：明确禁止默认值和人工暴露。
cost_provider = ExposureWeightedCost(partner_exposure_provider, mode="evaluation")
```

开发模式下，B 未连接、返回 None、状态 missing/failed、抛出 NotImplementedError 或 ExposureUnavailable 时，回退到该边长度；sun_fraction 和 exposure_version 为 None，reason 记录原因。不捕获任意异常，不掩盖版本错配、非法数值或代码错误。

alpha=0 时，无论模式，成本直接返回 length_m，source=distance_only，完全不调用 B。这样基线路由始终可开发。若要报告基线路线的直晒指标，在选出路径后另用同一真实快照评估。

正式模式中 alpha>0 而真实暴露不可用时，抛 ExposureUnavailable；版本/时刻错误和 mock 数据抛 ContractError，由 A 服务返回明确失败状态，不输出假避晒成功结果。

默认值不能是所有边统一的 1：那会最小化边数而非距离。也不能把缺失暴露写成 0：那会冒充已知完全遮阴。

路由结果应汇总 fallback_edge_ids、mock_edge_ids、暴露覆盖情况和 effective cost mode。含任何 fallback 的完整路线直晒总量应返回 null；可以另报“已知部分直晒长度”，但不能把它标为完整指标。此类结果仅用于开发，不能进入真实避晒收益实验。

## 7. 最小交换与验收

人工样例：`examples/ab-interface-v1.json`。其中两条候选路径：3+4=7 m，或一条弯曲路段 15 m；前者人工设为完全直晒，后者设为无直晒。

- 不接 B：成本为 7 与 15，选择距离短的两边路径。
- 人工暴露、alpha=2：成本为 21 与 15，选择更长但测试值更阴凉的单边路径。
- alpha=0：恢复成本 7 与 15，且不调用 B。
- evaluation 模式：不得接受人工值、默认值或错版本数据。

运行：

```powershell
python scripts/demo_ab_interface.py
python -m unittest discover -s tests -p "test_*.py" -v
```

这个接口示例仅枚举候选路径；第三批实现 Dijkstra，第四批新增 `scripts/demo_exposure_routes.py` 在同一人工样例上进行真正图搜索和指标比较。共享骨架、路由/暴露核心及人工测试只依赖标准库。完整暴露时输出直晒总量；不完整时保持 null，并另列已知部分和缺失边。人工收益标记 mock，真实 B 联调仍未完成。

第一轮真实交换建议：A 提供少量已核验分段与同一 network_version；B 返回一个指定日期时间的快照，明确列出缺失结果。随后接入完整研究区；不要等全部阴影或 API 完成才第一次集成。

## 8. 版本与协作

地名地图扩展在 A 的 HTTP 层新增 place_id 搜索与接入解析，最终仍传既有三维 node_id 给 RoutingService。B Provider、Cost、分段 ID 与网络版本均不变；本地建筑显示背景也不是 B 阴影结果。详见 [地名地图说明](place-search-map.md)。

第五批提供本地 HTTP `/api/route`、`/api/compare` 和基础地图，见 [API/地图说明](api-map.md)。启动参数配置同一网络和 B 快照；页面区分人工/计算/缺失。Provider 签名及分段版本不变，B 不需维护网页或 HTTP 服务。真实收益演示仍需真实快照与误差核验。

第六批增加批量实验与 timings_ms/provider_reads 结果字段，见 [实验协议](experiments.md)。这些是 A 输出的兼容扩展，不修改 B 的 Provider 签名、Cost 单位或分段。Provider 调用耗时是搜索/指标的嵌套部分，B 离线预计算仍需单独记录。真实 B 联调、现场与实际收益验收仍未闭合，运行交接见 [第一版指南](first-version.md)。

自定义 CostProvider 的 source=distance_only 仅限 alpha=0；alpha>0 的开发长度回退须使用 default_length，不能借 distance_only 标签忽略请求权重。正式模式继续拒绝 default_length/mock。

- 改动字段含义、长度指标、时间模型或 ID 语义时，双方同步升级接口与样例；不单方面改名。
- 每次网络分段/几何变更后重新生成暴露，或提供经过验证的迁移；不能只改 network_version 标签复用旧记录。
- 一次正式路线比较使用同一个 network_version、真实 exposure_version 和时间策略；A 要检查路径中是否混入多个暴露版本。
- 原始数据与缓存不直接提交大文件；代码、最小人工样例、参数说明和接口文档进入共享仓库。
