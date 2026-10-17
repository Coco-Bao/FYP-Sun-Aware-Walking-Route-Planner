# A 端第一版运行与交接

六批 A 端代码已实现，默认长度路由可独立于 B 运行。以下是可复现路径与剩余验收，不是实际导航或真实避晒准确性声明。

2026-10-17 更新：B 真实开发快照与仓库内源码已接入，当前包为 7,412 分段；新的提交入口和验收证据见 [SUBMISSION](../SUBMISSION.md) 与 [B 交付状态](b-delivery-status.md)。早期批次数字和验收记录保留历史含义。

## 1. 环境与回归

Windows 日常打开地图：双击项目根目录 `start_map.cmd`，自动启动服务并打开浏览器；本机有 batch-2 网络时优先显示真实路网。请不要直接打开 web/index.html，后者没有地图/路由 API。终端也可用 `python scripts/serve.py --open-browser`。

共享契约、路由、HTTP 地图和实验核心需要 Python 3.10+，仅依赖标准库。读取原始 GIS 的固定依赖需要 Python 3.12+；不安装 GIS 时，相关 3 项适配测试明确跳过。

```powershell
python -m unittest discover -s tests -p "test_*.py"
python scripts/demo_ab_interface.py
python scripts/demo_exposure_routes.py
python scripts/serve.py --demo
```

浏览器打开 http://127.0.0.1:8765 。人工演示选“示例地点 A”→“示例地点 C”、alpha=2，应看到 7 m / 15 m 两条路线；人工标签始终保留。Ctrl+C 停止本地服务器。真实网络输入 IFC → 香港站；地名搜索和建筑背景准备见 [地名地图说明](place-search-map.md)。

## 2. 真实路网准备与搜索

```powershell
python -m pip install -r requirements-network.txt
python scripts/prepare_network.py --data-root .. --output data/processed/network-v1 --check-time 2026-10-13T12:00:00+08:00
python scripts/check_network.py --network data/processed/network-v1
python scripts/demo_routes.py --network data/processed/network-v1 --verify-reference
python scripts/serve.py --network data/processed/network-v1
```

数据根目录含 3D_Pedestrian_Network_FGDB；原始数据只读。输出不可覆盖，改变数据/几何/规则后重新生成版本。默认网络 preparation_stage 为结构检查阶段，topology_validated 仍 false；真实入口与连接未核验。

共享回归案例绑定当前源指纹；换来源后需建立并核验相应 cases，不要只改指纹标签绕过检查。

## 3. B 接入

B 按 A 导出的 physical segments、network_version、EPSG:2326 XY / EPSG:5738 Z、三维长度指标生成 exposure 快照；当前区域 7,493 个物理分段。最少需要 interface_version、network_version、exposure_version、带时区 timestamp 及每段 status/sun_fraction。缺失用 null，禁止冒充零直晒。详细约定见 [A/B 接口](ab-interface-v1.md)。

```powershell
python scripts/serve.py --network data/processed/network-v1 --exposure snapshot.json
```

先 development 少量分段联调，再用完整真实快照验收。固定时刻必须匹配；分段/网络版本变化后重算，不能仅改标签迁移。evaluation 文件加载要求全网络可用非 mock 记录；真实算法/建筑/高度/遮挡误差另外验收。

## 4. 实验与保存

按 [实验说明](experiments.md) 固定 OD、时刻、alpha、重复、角色和来源。输出保留全部失败与无收益案例。正式收益与 mock/缺失结果分开，不以开发回退作为避晒实验。提交代码前检查 partner 更新；原始数据、完整网络、暴露缓存、实验成果、截图与环境留在本地。

## 5. 当前验收边界

- [x] A 端六批实现和适用软件回归；默认长度不等待 B。
- [x] 三维结构/方向/开放规则政策、持久节点 OD、Dijkstra、暴露接入/指标、本地 HTTP 地图、可复现实验与性能记录。
- [x] 人工暴露的路线切换、正式限制、独立参考最优成本、真实几何默认路由和浏览器交互。
- [x] 同版本同瞬间的真实 B 开发快照接入与复现。
- [ ] B 固定遮盖、高程基准、实际阴影误差及全网完整暴露验收。
- [ ] 17 对待核实间隙、真实入口/连接与开放字段/节假日日历含义的现场核验。
- [ ] 独立固定 OD 上的真实收益、失败/无收益分析与报告实验。
- [ ] 大区域/并发性能与真实导航可用性；当前仅本地小区域快照演示。

后续可选扩展：A*、任意坐标/临时分段及其暴露、WGS84 GeoJSON/在线底图、GPS/偏航重规划、升降机等待和到达时刻模型。这些尚未实现，不能写成六批已交付能力。
