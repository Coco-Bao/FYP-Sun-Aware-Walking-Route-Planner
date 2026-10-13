# 第一批：可复现路网准备

本批已经实现：可配置研究区、只读读取 FileGDB、保存原属性/三维几何、三维长度、稳定分段/节点/有向边标识、方向与启用状态处理、相关表导出，以及文件校验和加载。

它生成的是 **保留源线部件、仅连接精确三维端点的草稿网络**。不做自动容差修补或内部接点分段；开放规则仅保存，尚未执行。因此不能把本批成果直接当作已经核验的导航网络。

## 运行

共享契约和主要测试需要 Python 3.10+，仍只依赖标准库。本批固定版本的 GIS 依赖需要 Python 3.12+，本地已在 Python 3.13 验证；真实 GIS 读取另安装：

```powershell
python -m pip install -r requirements-network.txt
python scripts/prepare_network.py --data-root .. --source-parts --output data/processed/batch-1
python -m unittest discover -s tests -p "test_*.py" -v
```

`--data-root` 指向包含 `3D_Pedestrian_Network_FGDB` 的父目录；不依赖 B、Building 或 BIT00。配置默认读取 `config/study-area.json`，可用 `--config` 指定另一份配置。

输出目录必须是新目录，脚本拒绝覆盖已有成果，也拒绝写到任何 `.gdb` 内。重新生成时指定新目录，再比较版本和结果；不要手工改旧成果后继续使用旧网络版本。

## 本批规则

- 范围采用候选矩形 + 250 m 路由缓冲。读取相交的完整源要素，不在矩形边界直接裁断道路。
- 同一 source feature 的真正多部件线分别成为物理分段，不在部件间补一条不存在的连接。
- 仅精确 XYZ 相同的端点共享节点；XY 相同而 Z 不同保持分开。浮点原坐标不自动四舍五入或吸附。
- 长度按 XYZ 折线弧长计算。纯竖直的三维线也有长度，不因其二维长度为零而删除。
- Direction=0 生成正反两条有向边；1 只生成正向；-1 只生成反向。正反共享同一个 Segment。
- Enabled=2 的道路保留原属性和排除记录，但不进入可用分段和边列表。未知 Direction/Enabled 或不合法三维几何会使准备失败，不能默默当成双向可走。
- WeatherProof=1 仅映射 candidate_covered，不自动宣称零直晒；缺失/未知遮盖明确映射 unknown 并记录。
- 节点/分段 ID 使用确定性摘要。网络版本绑定来源文件指纹、选择范围/配置、几何、属性和处理规则，不受读取行顺序影响。
- 原始数据读取前后都核对数据库指纹；读取过程中被更新的快照不会被导出为稳定成果。

## 输出文件

- `network.json`：给 B 的 segments，以及草稿节点和有向 edges；兼容 A/B v1 基本字段。
- `source_attributes.json`：源路段全部读取属性及 OBJECTID，供方向/开放规则和问题回查。
- `provenance.json`：segment 对应的源路段、部件索引和源顶点范围。
- `related_tables.json`：区域所引用的 AccessTime、AccessTimeDetails、楼层/建筑/场地/交通终点关联记录。
- `manifest.json`：来源和网络版本、配置、数量、异常、限制，以及其他四个文件的 SHA-256。

网络包额外标记 `preparation_stage="source_parts_exact_endpoints_draft"` 和 `topology_validated=false`。这些是向后兼容的辅助字段，不修改 B 的 ExposureProvider 签名。

`sunroute.network.io.load_package()` 加载时检查文件完整性、接口/处理版本、节点坐标、分段长度、边几何方向、来源关联及数量。不完整输出、错版本或意外改动会报 ContractError。完整性校验不等于实地拓扑核验，也不是对恶意重新签写文件的数字签名。

生成文件在 `data/processed/`，已被 Git 忽略。B 可以拿同一个本地包开始模块开发，但未来内部接点分段或连接修补会升级 network_version，旧暴露不能自动套到新网络上。

## 本地真实数据验收

2026-10-13，候选范围 + 250 m 缓冲运行成功：

- 7,461 条源记录、7,461 个物理分段。
- 14,798 条有向边、6,567 个精确三维端点节点。
- 记录 2 条闭合源部件、4 条待核实坡度，以及一组未匹配场地关联 ID。
- 所有分段和有向边均成功通过导出后加载校验。
- 同一来源和配置独立生成两次，全部 5 个文件的字节内容一致。

节点数量与此前毫米四舍五入的诊断图略有差异，原因是本批保留精确端点；不会为了复现旧统计擅自吸附节点。

目前测试共 31 项，覆盖原 Cost 回归、三维长度/竖直线、单向边、多部件/跨层隔离、稳定版本、配置、文件损坏、错误边方向、坐标基准与 GIS 字段读取。未安装 GIS 库时，3 项 GIS 适配测试明确跳过，标准库测试仍可独立运行。

## 下一批

第二批已实现内部接点三维分段、开放规则及有向多重图，见 [第二批验收与待核验事项](topology-and-access.md)。本文件保留第一批历史成果；当前默认配置生成第二批网络，复现第一批须使用上面的 `--source-parts`。下一批接入 Dijkstra、固定节点 OD 与默认 Cost 路由。数据错误修补必须有可回查依据，不能仅为了消除连通分量而新增通路。
