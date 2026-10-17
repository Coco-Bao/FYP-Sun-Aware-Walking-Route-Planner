# 第五批：本地路由 API 与基础路网地图

API 和地图演示已实现，调用同一个 RoutingService，不重新实现搜索或暴露公式。代码与软件验收完成；真实 B 阴影快照、现场入口/连接和实际避晒收益仍待验收。

当前网页已升级为地名搜索、源关联接入与分级标注，支持本地建筑背景，详见 [地名地图说明](place-search-map.md)。下方第五批验收保留为历史记录，旧节点 HTTP 请求仍兼容；当前网页始终显示地名，人工演示请选择“示例地点 A”→“示例地点 C”。

## 启动

**Windows 推荐：双击仓库根目录 `start_map.cmd`，不要双击 `index.html`。** 它优先使用项目 .venv，在本机已有 `data/processed/batch-2` 时打开真实路网；没有该网络时打开明确标记的人工演示。启动后自动打开 Chrome（未安装时使用系统默认浏览器）。保持服务窗口运行，Ctrl+C 停止。

直接打开 HTML 只会展示样式和启动说明，无法在 file:// 下提供地图 API。启动入口重复运行时，会检查并打开相同网络/暴露的现有服务；Windows 端口禁止多个实例共享。若指定另一份网络/暴露且端口被占用，请先停止原服务或使用 `--port`。

命令行也可运行 `python scripts/serve.py --open-browser`，默认选择规则与双击入口相同。

不需要新依赖，不需要在线底图或地图密钥。人工演示：

```powershell
python scripts/serve.py --demo
```

在浏览器打开 http://127.0.0.1:8765 。人工几何和暴露沿用共享接口样例。选择“示例地点 A”为起点、“示例地点 C”为终点、默认快照时间，alpha=2 时比较 7 m / 15 m 两条路线。页面明确标记人工结果；正式评估会拒绝 mock。

真实区域路网：

```powershell
python scripts/serve.py --network data/processed/batch-2
```

拿到 B 的文件后增加 `--exposure <snapshot.json>`；端口可用 `--port 8766` 改变。服务器启动时只读加载当前网络和可选暴露快照；换包须重启，不能复用旧网络节点。退出用 Ctrl+C。

若同时有 B 的 `route-height-shadow` 试点输出，可用 `--shade-output <输出目录>` 加载其中的 `summary.json` 和 `samples.csv`。服务会核对路网版本、源数据指纹、时间、模型版本、取样位置及每段的暴露比例；不匹配则拒绝启动。`GET /api/shade` 返回每个不超过 5 米的取样区间几何与直晒、遮阴或不确定状态，地图可切换显示三色图层。该图层只在页面时间等于快照时刻时显示；最短路与避晒路线仍以独立线型叠加。它是固定时刻的建筑模型结果，不是现场核验或实时天气结果。

当前中环试点在 macOS 上从仓库根目录启动的例子：

```sh
../my_ds_env/bin/python scripts/serve.py \
  --network data/processed/network-2026-10-16 \
  --exposure ../route_height_shadow_pilot_output/exposure_snapshot.development.json \
  --shade-output ../route_height_shadow_pilot_output \
  --map-context data/processed/map-context.json
```

打开 `http://127.0.0.1:8765/`，保持服务进程运行。可用“利基商業大廈 → 中環街市”、2026-10-13 10:00、α=5 做一组能显示路线差异的开发样例；具体收益仍以当次页面计算值为准。

`map-context.json` 可由 `scripts/prepare_map_context.py` 从同版本路网及 `Building_Outline.gdb` 生成。建筑底面以可独立开关的浅灰图层放在路网、遮荫和规划路线之下；它只帮助查看建筑与路网的位置关系，不参与浏览器端阴影计算。当前背景按路网范围外扩 50 米裁取，因此不代表阴影模型考虑的全部远处遮挡建筑。

服务器绑定 127.0.0.1，使用标准库 HTTPServer 顺序处理本地请求；这是本地开发演示，未提供公网部署、身份认证或并发吞吐能力。静态文件使用明确白名单，不通过 API 接受文件路径。无额外数据库或生成地图文件上传。

## 地图交互

- 地图按 EPSG:2326 本地米制 XY 绘制，北向上，Z 保留 EPSG:5738。它是步行路网图，不包含在线街道/卫星底图；没有输出假称 WGS84 的 GeoJSON。
- 搜索或点击地名选择起终点；服务器解析源关联的已有三维节点，可按楼层、街道和高度进一步指定接入位置，不按二维最近点跨层吸附。
- 支持放大/缩小、滚轮、拖动、全区域、交换 OD；标签按比例尺分级，避让道路、建筑和其他标签。源推导接入位置仍需现场核验。
- 香港时间输入、非负 alpha 和开发/正式用途。无暴露时显示“未提供”，候选使用长度回退；人工/计算/缺失来源分别说明。
- 显示最短和避晒候选的距离、完整直晒、绕行与直晒变化；失败比较仍可显示成功基线，不填伪造候选指标。
- 参数改变即清除旧路线和指标；正在进行的旧请求会取消，晚到响应不能覆盖新选择。
- 提供单个预加载暴露快照时，默认查询保留其精确原时刻。改时间必须匹配同一瞬间，不能自动使用别的时刻冒充。无节假日日历输入，涉及未知开放规则的边默认排除。

## HTTP 契约

`GET /api/network` 返回 network_version、坐标基准、nodes、物理 segments、暴露版本/时间/覆盖、人工几何标记与实地验证状态。完整数据留在本地传输，原属性和数据库路径不在这个响应内。

`POST /api/route` 查询单条路线；`POST /api/compare` 返回 baseline / candidate / metrics。请求 Content-Type 为 application/json，必填：

```json
{
  "network_version": "从 GET /api/network 取得",
  "origin": "当前网络的 node_id",
  "destination": "当前网络的 node_id",
  "timestamp": "2026-10-13T12:00:00+08:00",
  "alpha": 2,
  "mode": "development",
  "unknown_policy": "exclude"
}
```

可选 objective（route 默认 shortest）、alpha（默认 1）、mode、unknown_policy。compare 固定计算 shortest 和 sun_aware，使用同一快照。拒绝未知字段、重复 JSON 键、非有限值、错版本、无时区或非法参数。使用配置暴露的 evaluation 请求要求全部网络分段有完整非 mock 记录。

状态码：200 成功；400 invalid_input；404 no_path 或未知 URL（其 status 为 not_found）；422 endpoint_unmatched；409 exposure_unavailable；413 请求体大小非法；415 Content-Type 不支持；403 非本地同源请求；500 意外程序错误（详细原因写入服务器日志）。领域失败正文保持既有 route/compare 结构，HTTP 输入失败使用 status/message。

## 文件与 2026-10-15 验收

- `src/sunroute/api.py`：Application 请求适配、HTTP 状态、地图元数据与本地静态服务。
- `scripts/serve.py`：真实网络/快照或人工演示的启动入口。
- `src/sunroute/web/index.html`、`app.js`、`style.css`：表单、SVG 路网、节点/高度选择、路线与状态展示。
- `tests/test_api.py`：12 项 HTTP/适配测试；累计 113 项 Python 回归通过。

Chrome 端到端验证：鼠标选点、人工 7/15 m 路线切换、alpha=0、旧结果清除、正式模式拒绝人工暴露、实际同 XY 不同高度的候选选择、390 px 移动布局无横向溢出。真实区域加载 7,493 分段 / 6,574 节点，缺少暴露时基线/候选均约 40.862011 m、直晒为未提供。已检查桌面截图布局；浏览器自动检查脚本、截图和独立浏览器配置保留在 .tools，不上传。

共享 A/B 接口、网络版本与路网几何不变。第五批提供路由 API 和基础演示；真实收益展示仍依赖第四批真实 B 验收，不能把可用页面当作实际导航准确性验证。第六批继续实验、性能与第一版收尾。
