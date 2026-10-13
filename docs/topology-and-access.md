# 第二批：三维拓扑、开放规则与有向多重图

本批代码与软件验收已完成；实地通行、源字段解释和较大间隙修补仍待核验。没有将源数据连通性检查当作实地导航验证。

## 使用

```powershell
python scripts/prepare_network.py --data-root .. --output data/processed/batch-2 --check-time 2026-10-13T12:00:00+08:00
python scripts/check_network.py --network data/processed/batch-2
python -m unittest discover -s tests -p "test_*.py" -v
```

若本地有第一批成果，检查命令可增加 `--compare data/processed/batch-1`。`--source-parts` 可重新生成第一批草稿。输出目录必须是新目录，原始 FileGDB 只读，生成数据不上传 Git。

## 拓扑处理规则

- 只检查源线端点与另一源线的三维接点，按原线弧长分段；不将纯二维交叉或任意内部交叉变成通路。
- XY 相同而 Z 不同不能自动连接。已知 FloorID 不同的普通道路不能仅凭接近自动连接；竖直设施仍需实际三维接点。
- 自动连接容差最多 1 mm。原坐标不移动：非零间隙生成独立、有正长度的连接段，保持几何与长度下界一致。
- 分段继承原方向，正反边共用物理分段。逐条父线核对拆分长度守恒；保留平行边。
- 更大间隙只列入诊断。人工连接必须提供来源 SHA-256、端点预期 XYZ、最大距离、方向、审核人、日期和证据；不能仅为了减少连通分量补路。
- `examples/reviewed-connections.synthetic.json` 是人工测试格式示例，不是对真实连接的批准。本次真实网络没有应用人工连接。

新节点、分段和处理版本均稳定生成，分段或连接改变会升级 network_version。连接 provenance 保留两侧源 ID；连接可通行性同时受两侧规则约束。

## 查询时刻开放规则

`AccessRules` 读取 AccessTime / AccessTimeDetails；`GraphSnapshot` 在同一查询时刻筛选边。默认未知规则排除，可显式选择 `error` 或开发用 `allow`；允许通过也保留 unknown 状态。闭合、方向与时间规则在图中分别处理。

当前 v1 解释政策：

- 香港当代时间 UTC+08:00，输入必须带时区；不支持 1980 年以前的历史时间规则。
- 窗口为半开区间，开始包含、结束不包含。源结束值 2359/2400 解释为日终；开始等于结束视为歧义，返回 unknown。
- 跨午夜窗口属于开始日，检查前一天延续到查询日的窗口。
- WD 按周一至周五、WE 按周六至周日解释。PH 优先于普通日，EPH 次之；这是一套明确政策，源规范与现场含义仍需核对。
- 涉及 PH/EPH 时必须注入有覆盖范围的 `HolidayCalendar`；不内置猜测节假日，覆盖不足返回 unknown。调用方应按源规则定义提供日期集合，包括规则要求的星期日。
- 无声明规则按 open 处理，原因标记 `no_declared_access_rule`，不代表已经实地证明始终开放。缺失、重复、未知或歧义规则返回 unknown。

这是固定快照，不计算走到某条路时是否刚好关闭。正式实验需明确日历、规则核验范围与 unknown 政策。

## 文件与模块

- `network/topology.py`：三维接点分段、显式连接、审核连接加载与诊断。
- `network/access.py`：开放规则、日历与 open/closed/unknown 判定。
- `network/graph.py`：有向多重图、只读索引、查询快照、弱连通及 BFS 可达性诊断。BFS 不是最短路径搜索；Dijkstra 在第三批实现。
- `scripts/check_network.py`：使用绑定来源指纹的回归案例检查可达性，可与旧网络比较。
- `examples/topology-regression-cases.json`：仅保存来源标识和预期结果，不包含完整原始地图。

网络成果包含 `network.json`、`source_attributes.json`、`provenance.json`、`related_tables.json`、`manifest.json`，新增 `topology.json`。加载器兼容第一批并检查几何、方向、关联、版本与校验和。

阶段为 `endpoint_junctions_structurally_checked`；结构报告标记 `structural_checks_passed=true`，但 `field_validation_complete=false`、顶层 `topology_validated=false` 仍保留。结构检查不能证明实地通行。

## B 接入注意

ExposureProvider / CostProvider 签名不变。B 应使用新包中的物理分段、几何和 network_version 重新生成暴露，不能复用旧整段比例。显式连接也是独立 physical segment；它的 source_route_id 是回查锚点，不表示连接几何直接存在于该源记录。详细派生依据在 provenance；连接 shelter_class 为 unknown。

## 2026-10-13 验收

- 累计 59 项测试通过，覆盖三维分段、长度守恒、跨层隔离、单向/平行边、审核连接、时间边界、跨午夜、节假日、未知规则与持久化兼容。
- 真实区域 7,461 条源记录生成 7,493 物理分段、14,862 有向边、6,574 节点；21 条父线分段，新增 10 条毫米级连接，总连接长度约 0.002162 m。
- 弱连通分量由 21 降到 20。源模型回归案例：四季酒店平台内部接点由不可达变为可达；交易广场约 12.88 cm 高差保持不连。两者均在指定查询时刻进行访问过滤，属于源模型检查，尚非实地 OD 验收。
- 指定时刻、未提供节假日日历：14,776 边 open、14 closed、72 unknown。未知边默认排除。
- 保留 17 对待核验端点间隙，未应用真实人工修补。原始异常记录继续保留。
- 同一来源与配置独立生成两次，版本一致，六个输出文件的字节一致。

剩余核验：现场连接/出入口、开放字段与日历含义、待处理高度差、建筑遮挡与真实 B 联调。下一批实现 Dijkstra、固定节点 OD、默认长度成本和路由结果，不等待 B 完成。
