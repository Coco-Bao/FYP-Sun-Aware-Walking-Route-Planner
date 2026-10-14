# 第四批：暴露快照、避晒比较与指标

A 的实现与人工数据软件验收完成；**真实 B 快照联调、阴影误差和实际避晒收益验收尚未完成**。本批不计算太阳位置或建筑阴影，这些仍由 B 开发。

## 使用

人工接口几何上的真正图搜索，标准库即可运行：

```powershell
python scripts/demo_exposure_routes.py
python scripts/demo_exposure_routes.py --network data/processed/batch-2
python -m unittest discover -s tests -p "test_*.py"
```

第一条命令使用共享人工样例：alpha=2，最短路线 7 m、人工直晒 7 m；避晒候选 15 m、人工直晒 0 m，人工直晒减少 7 m，绕行增加 8 m，加权目标减少 6 m。这些是人工测试值。第二条使用真实路网几何，但按 source_route_id 的人工模式生成全区域 mock 暴露；所有结果明确标记 mock，不能作为真实避晒收益。临时快照自动清理，不上传生成数据。

拿到 B 的 JSON 后：

```powershell
python scripts/route.py --network data/processed/batch-2 --origin <node_id> --destination <node_id> --timestamp 2026-10-13T12:00:00+08:00 --exposure <snapshot.json> --compare --alpha 2
```

将占位符替换为真实参数。`--compare` 输出 baseline、candidate 和 metrics，共用一个 GraphSnapshot、同一 OD、网络版本、时刻、日历和未知访问政策。加 `--mode evaluation` 启用严格暴露检查。不连接 B 也能路由；正长度路线的完整直晒仍为 null，不能当成零。

## 快照加载与 B 要求

`exposure_io.load_snapshot()` 实现 ExposureProvider，签名保持 v1。支持单独 exposure 对象或现有共享样例的 `exposure` 包装。内部用只读映射；按 UTC 瞬间匹配时刻，不做最近时刻、插值或版本迁移。

- envelope 必须恰好包含 interface_version、network_version、exposure_version、timestamp、records；记录必须恰好包含 segment_id、status、sun_fraction。扩展字段需先升级约定，不能用拼写错字段静默通过。
- 拒绝重复 JSON 字段、重复/未知 segment_id、错版本、错时刻、不带时区、布尔比例、非有限或越界比例、状态/数值不匹配。
- development 可接受稀疏记录或 missing/failed；`coverage()` 报 omitted 与各状态数量。未提供记录与 null 暴露都不是零直晒。
- CLI 的 evaluation 文件加载要求当前网络**每个物理分段**有 computed/confirmed_covered 可用记录，禁止任何 mock。这是保守的全网络覆盖政策，即使有些分段当前不可通行也需记录；需要更小实验范围时应生成明确的新网络包，不静默删边。
- 通用 Python Provider 的查询缓存只在一次 route/compare 内有效，保证同一物理分段在搜索、基线评价和候选评价中只读取一次。B 仍需保证整个 provider 对应一份固定快照；混合 exposure_version 会拒绝。

最短路的选路成本始终 alpha=0，不依赖 B；注入 exposure_provider 后才另外评价其暴露。B 自定义 CostProvider 与 ExposureProvider 可分别注入，但其加权边成本必须与用于指标的比例、版本一致。仅提供自定义 CostProvider 不足以报告完整暴露指标。

## 输出与公式

RouteResult 新增 exposure_status、exposure_missing_edge_ids、exposure_mock_edge_ids、exposure_known_distance_m、known_sunlit_distance_m 和逐边 edge_costs_m。可用暴露按三维长度统计，正反边共用物理暴露，但按实际行进边累计。

- 完整直晒长度：Σ length_m × sun_fraction；任意行进边缺失即 sunlit_distance_m=null。
- known_sunlit_distance_m 只表示已知部分，exposure_known_distance_m 表示已知部分长度，不能用已知部分冒充全路线收益。
- exposure_status：complete / mock / partial / unavailable / empty。空路线严格为零距离、零直晒，比例分母仍按零处理。
- 绕行距离：candidate.distance − baseline.distance；绕行比例：candidate.distance / baseline.distance − 1。
- 直晒减少：baseline.sunlit − candidate.sunlit；减少比例除以 baseline.sunlit。基线零直晒时比例 null；保留无改善和负改善。
- weighted_cost_change_m：在同一 alpha 下候选目标减基线目标，负值表示降低目标，区别于直晒减少的符号。
- 任一路线暴露不完整时，完整改善与目标变化均为 null；有限性/溢出错误明确拒绝。

metrics.evidence 为 computed / mock / incomplete / empty。`evaluation_eligible` 仅检查当前记录/路由是否满足完整非 mock、无成本回退、无未知访问边的技术条件；**不证明源数据、建筑模型或 B 算法已经实地验证**。现场与固定快照限制仍在 warnings 中。人工值写为 computed 的测试只测试 schema 分支，不能作为真实 B 验收。

## 文件职责

- `exposure_io.py`：严格 JSON 加载、不可变快照、覆盖统计及查询缓存。
- `routing/metrics.py`：完整/部分暴露和同快照指标，验证 Cost/指标一致性。
- `routing/service.py`：exposure_provider 注入、compare 和失败传播；错误程序异常不被吞掉。
- `routing/results.py`、`cli.py`：结果字段与 --exposure / --compare。
- `scripts/demo_exposure_routes.py`：人工接口与真实几何 mock 联调。
- `tests/test_exposure_metrics.py`：加载、指标、比较、缓存、正式限制与独立加权最优成本回归。

## 2026-10-15 软件验收

累计 101 项测试通过。新增测试覆盖稀疏/失败/重复/未知/非法记录、时间/版本、人工切换、alpha=0、正反方向、零分母、负改善、缓存、Cost/指标不一致与 CLI；8 张固定随机种子的加权有向图、多组 OD 与独立 Bellman–Ford 最优成本一致。

真实区域几何上的 7,493 条明确 mock 记录完成加载和比较；四季酒店平台案例基线/候选均约 40.862011 m，本人工模式未产生路线切换，保留无变化结果，不宣称阴影收益；未核验高差案例仍 no_path。

真实 B 联调仍未完成：需要同一 network_version、指定带时区时刻、独立 exposure_version、当前 7,493 个物理分段记录（development 可先少量分段），以及算法/来源/误差验证说明。实地 17 对间隙、入口和开放规则核验继续独立保留。下一批实现 API 与基础地图演示；真实收益展示要等 B 验收。
