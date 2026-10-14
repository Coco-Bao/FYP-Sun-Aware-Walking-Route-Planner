# 第三批：固定节点 OD 与最短路线

本批实现真正的图搜索，不依赖 B 或建筑数据。输入为网络包中的持久 node_id 与带时区时刻；不接受任意二维坐标、不自动吸附到最近层级。当前没有实地核验入口名录，节点选择不意味着该处已经是核验入口。

本文件保留第三批历史验收；第四批已新增暴露加载与完整/部分指标，当前用法见 [暴露比较](exposure-comparison.md)。未连接暴露时正长度路线仍返回 null。

## 运行

从仓库根目录运行，网络包先按第二批说明生成：

```powershell
python scripts/demo_routes.py --network data/processed/batch-2 --verify-reference
python scripts/route.py --network data/processed/batch-2 --origin <node_id> --destination <node_id> --timestamp 2026-10-13T12:00:00+08:00
python -m unittest discover -s tests -p "test_*.py"
```

命令中的 `<node_id>` 是需替换的占位符；可从 `network.json` 的 nodes 或 demo 输出取值。demo 使用来源指纹绑定的回归案例，包含可达与不可达两例；`--verify-reference` 使用独立全边松弛算法检查最短距离，不是生产查询算法。CLI 输出 JSON 到 stdout，不修改网络；退出码 0 为成功，1 为查询失败状态，2 为输入/加载错误。

默认 objective=shortest，实际 alpha=0，完全不调用 B，即使注入了 CostProvider。可指定 `--network-version` 拒绝误用网络版本。`--unknown-policy` 默认为 exclude，也可选 error/allow；allow 在结果中明确列出未知访问边。当前 CLI 不加载节假日日历，涉及 PH/EPH 的边遵循第二批 unknown 政策。Python 服务可注入 HolidayCalendar。

`--objective sun_aware --alpha 2` 在未连接 B 的 development 模式使用长度回退，并保留来源、原因和 fallback_edge_ids；它只用于开发，不能宣称避晒收益。evaluation 模式 alpha>0 拒绝缺失、默认或人工暴露。真实暴露加载器与完整指标在第四批实现。

## 模块与接口

- `routing/endpoints.py`：严格匹配 node_id，未知节点返回 endpoint_unmatched。
- `routing/search.py`：Dijkstra、优先队列失效条目处理、正成本松弛、边级回溯、平行边及 CostProvider 校验。
- `routing/results.py`：按有向边组装连续三维几何、距离、成本、来源/回退/未知访问标记。相同 OD 返回零距离、一个节点/点、空边序列。
- `routing/service.py`：RoutingRequest / RoutingService，组装版本、同一时刻快照、端点、成本与失败状态。
- `cli.py`、`scripts/route.py`：JSON 命令行查询；`scripts/demo_routes.py`：真实包回归与独立距离核对。
- `tests/test_routing.py`：最短成本、方向/平行边/时间过滤、几何、错误成本、失败结果及 CLI 测试。

```python
request = RoutingRequest(
    network_version=network.version,
    origin=origin_node_id, destination=destination_node_id,
    timestamp=aware_datetime, objective="shortest",
)
service = RoutingService(graph, cost_provider=partner_cost_provider, calendar=calendar)
result = service.route(request)
payload = result.to_dict()
```

服务不改变共享 `RouteQuery`：它仍是传给 B 的成本上下文；新增的 RoutingRequest 是 A 的 OD 请求。构造无效请求会抛 ContractError，CLI 转为 invalid_input；已构造请求的版本/端点/Cost 错误由服务返回结构化失败。意外程序异常不会被吞掉。

状态包括 ok / no_path / endpoint_unmatched / exposure_unavailable / invalid_input。no_path 表示在当前网络、方向和访问政策下没有路径，不等于现实中绝对不可走。失败结果不填零距离伪装成功。

CostProvider 的 v1 结果必须对应当前 edge、有限且不小于三维边长。长度成本须保持未知暴露；加权成本须满足共享公式、alpha、比例与版本。搜索中遇到混合 exposure_version 即拒绝。evaluation 对本次搜索中实际检查的默认/mock 成本即失败，不能让坏候选成本影响最优性后再只检查选中路线；尚未实现完整暴露包覆盖检查。

返回字段包含节点/边、geometry_3d、distance_m/cost_m、cost_sources/cost_reasons、访问原因和警告。XY 保持 EPSG:2326，Z 保持 EPSG:5738；当前输出不是 WGS84 GeoJSON。sunlit_distance_m 暂为 null，即使人工 Cost 可供调试；完整暴露指标在第四批接入，不能把 null 当作零直晒。搜索计数目前仅随成功路径返回，不作为完整性能评估。

## 2026-10-14 验收与限制

- 累计 79 测试通过，新增 20 项路由测试。其中 12 张固定随机种子的有向图、多组 OD 与独立 Bellman–Ford 最优距离一致。
- 默认成本按距离而不是边数优化；单向/反向折线、纯竖直线、跨层不连、开放过滤、同 OD、平行边、并列路线、失效队列条目及版本/时间/Cost 错误通过。
- 第二批真实区域来源回归：四季酒店平台案例最短距离 40.86201103249617 m，4 条有向边；独立参考距离一致。交易广场约 12.88 cm 未核验高差案例保持 no_path；参考算法一致。
- 不改变第二批 network_version，不需要 B 因第三批搜索实现重算分段。B 接口签名保持不变，最短路不等待其 Cost 开发。

实地入口/连接与开放规则核验仍待完成；第二批的 17 对间隙没有因新增搜索而获得实地验证。当前只做固定节点、查询时刻快照；任意坐标 OD、实时定位、到达时刻规则、升降机等待与 A* 留待后续。第四批新增暴露加载、比较与指标，并单独记录真实 B 联调。
