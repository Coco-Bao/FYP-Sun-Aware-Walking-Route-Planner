# 第六批：可复现实验、性能与第一版收尾

A 端实验工具与软件验收完成。真实 B 暴露、阴影误差、实地连接/入口/开放规则和真实收益实验仍未完成，不能把六批代码实现等同于整个 FYP 验收完成。

## 运行独立 OD 与 alpha 扫描

从仓库根目录运行，已有第二批网络即可，不依赖 B：

```powershell
python scripts/run_route_experiments.py --network data/processed/batch-2 --timestamp 2026-10-13T12:00:00+08:00 --sample-count 24 --seed 2601 --alphas 0 1 2 5 --repeats 3 --output data/processed/experiment-default
```

也可通过统一 CLI 使用 `python scripts/route.py experiment`，其余参数相同。输出目录必须是新目录，禁止写入 FileGDB；成果默认留在被忽略的 data/processed 或 reports/experiments，勿提交真实地图或批量路线。

抽样方法：排序持久 node_id，使用固定种子从所有不同起终点的有向节点对中均匀、不重复抽取。**不按可达性或收益过滤**，不复用此前两个拓扑回归 OD；默认角色 development，不称作实地核验或独立盲测集。seed、方法、数量和未过滤声明写入 plan。

重放保存的同一 OD：

```powershell
python scripts/run_route_experiments.py --network data/processed/batch-2 --plan data/processed/experiment-default/plan.json --alphas 0 1 2 5 --repeats 3 --output data/processed/experiment-replay
```

显式 plan 格式见 `examples/experiment-plan.template.json`；需替换网络版本、source_sha256 和 node_id。可包括同 OD、不可达或未知节点案例，结果会保留。想做 held_out 时，先独立固定 OD 和选择依据、冻结调参过程，再将 role 设为 held_out；字段本身不证明独立性。计划绑定网络和源指纹，改变分段后旧计划会拒绝。

一个计划对应一个带时区时刻；多个日期/时刻分别运行，避免混用暴露快照。使用 B 文件时增加 `--exposure snapshot.json`；正式实验再加 `--mode evaluation`，要求不可变完整非 mock ExposureSnapshot。缺少真实数据时明确失败，不用 mock/default 生成正式收益。

## 保存与统计

- `plan.json`：精确 OD、版本/源指纹、时刻、角色与选择方法，可直接重放。
- `runs.jsonl`：每个 OD × alpha × repeat 一行，包括失败状态、原因、结果/边 ID、完整/部分指标、来源/回退/未知访问、性能和不变量错误。几何仍在原网络包，可按边 ID 重建。
- `summary.json`：按 alpha 保存总数、状态、改善/无变化/恶化/不完整/失败数量；computed/mock/incomplete/empty 分开统计并记录分母，不能混成真实平均收益。
- `manifest.json`：最后写入，包含三个文件的 SHA-256、网络 manifest/源/暴露文件指纹、代码指纹、Git 版本及 dirty 状态、Python/系统/CPU、setup 计时与限制。中断而缺少 manifest 的目录不能当完整成果，须换目录重跑。

每个 alpha 重复运行，重复之间轮换 alpha 顺序；无丢弃预热查询。一次 compare 内 baseline 先运行，candidate 共用访问状态和暴露缓存；**candidate 耗时较短不等于另一算法更快**。不同查询之间不复用这类缓存。完整 wall 和按状态耗时均保留；失败查询不能从总体延迟中消失。

不变量检查：候选距离不能小于距离最优基线；alpha=0 恢复基线最优成本；完整暴露且无回退时，候选加权目标不能高于可行基线的同 alpha 目标。失败检查记录在每行，summary.checks_passed=false，CLI 返回 1；常规 no_path/endpoint_unmatched 保留但不算程序不变量失败。输入/快照/输出错误返回 2。

自定义 Cost 在 alpha>0 时不能返回 distance_only；明确的长度回退必须标记 default_length，且仅限 development。这样不会把跳过加权的自定义实现误认为正式避晒结果。

## 性能分解

RouteResult / ComparisonResult 的 timings_ms 为新增兼容字段，毫秒计时使用 perf_counter：

- endpoint_resolution：固定 node_id 校验。
- snapshot_setup：创建查询快照；访问窗口实际判定会在搜索中按需进行。
- search_inclusive：Dijkstra，包含访问筛选、Cost 和 Provider 调用。
- traceback：组装几何、距离、成本和访问来源。
- exposure_metrics：已选路径的暴露评价。
- provider_calls_inclusive：真实 Provider cache miss 调用的嵌套耗时，**不能再次加到搜索/指标上**；provider_reads 为实际读取次数。
- total：完整 route/compare 时间；compare 还记录 comparison_metrics。实验 wall_ms 包括服务调用外围开销，HTTP/JSON 编码和文件写入不计入查询。

setup 分别记录网络加载/完整性验证、图构建、计划读取/采样、暴露读取和访问诊断。加载器自身包含结构/图校验，graph_build 是随后实际用于实验的图构建。raw_gis_preparation_ms 和 b_precomputation_ms 为 null，未测量不等于零，也不能据此声称阴影预处理没有成本。

min/median/p95/max/mean 与 n 一起保存，p95 使用 nearest rank。硬件后台负载未隔离，冷/热文件缓存会变化；本批不做并发、全港规模或 SLA 保证。保留 Dijkstra 作为正确性基线；A* 未实现，是后续可选优化，不能声称已获得 A* 提速。

重复次数用于观察性能波动，不增加独立 OD 样本量。显式计划可以有不同 case_id 的重复 OD，summary 同时记录 cases 与实际 unique_od，保留原始行而不混淆两种分母。

## 2026-10-15 软件验收

累计 128 项测试通过，新增 15 项实验测试：抽样/参数/计划、失败/不完整/无变化保留、人工与正式分离、阶段统计分母、显式重复 OD 的 case/独立对数量区分、代码不变量失败、文件哈希/拒绝覆盖、CLI 与保存计划重放。原有独立最短/加权 Bellman–Ford、三维拓扑、API 测试继续通过。

真实区域 24 个独立采样 OD，alpha=0/1/2/5，各 3 次，共 288 次；276 成功、12 no_path，全部保留，无不变量错误。没有 B，完整暴露收益均不成立。保存计划随后重放，路线/状态/指标应按语义比较；计时、生成时刻等动态字段不能要求字节相同。

本地一次最终代码测量：Windows 11 ARM64 / Qualcomm ARMv8 / 12 逻辑 CPU / Python 3.13.14；按 alpha 的完整双路线比较中位数约 163–170 ms、p95 约 266–276 ms。网络加载/验证约 479 ms、图构建约 40 ms。它们是该次开发机记录，重复运行可能不同，不代表生产性能。

真实几何上 96 次明确 mock 实验保留 92 成功 / 4 no_path，61 次人工直晒改善、31 次无变化；全都不计入真实收益。288 次默认计划重放的路线/状态/指标语义一致，文件哈希通过。真实 B 联调和实地项目验收保持未完成。第一版运行与交接见 [运行指南](first-version.md)。
