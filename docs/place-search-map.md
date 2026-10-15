# 地名搜索与分级地图标注

## 使用方式与完成范围

双击 `start_map.cmd` 后，在起终点输入 IFC、香港站或英文名称，选择建议或直接提交唯一精确匹配。界面保留地名，不向用户展示节点编号。地图上的地名也可以点击选择；交换起终点、修改时间和重新查询沿用原有操作。

当前真实网络从源路网关联的站点、场所、建筑和街道表生成 353 个地点；支持大小写、空格、常见简繁字和 IFC 等明确别名。这是当前研究区的本地名录，不是全香港地址搜索。同名且无法唯一匹配时，用户需从建议列表选择。

`src/sunroute/places.py` 将地点关联到源路段的已有三维节点，优先考虑地点边界接入位置，并按查询时刻的方向与开放规则检查可用性。起点需要可出发，终点需要可到达；地点自身关联路段也必须可用。不会凭二维距离跨层吸附。用户可展开“更换接入位置”，按楼层、街道和高度进一步选择。

这些是源模型推导的接入位置，尚非现场核验出入口。当前自动接入采用确定的候选排序，不能保证任意两地点均连通或自动找到全部入口组合中的全局最短路线。任意坐标匹配、临时分段和出入口现场核验仍待完成。

## 地图显示

`label-layout.js` 在屏幕坐标中布局标签，结合优先级、选中状态和当前比例尺：

- 大于 2 米/像素：重要站点和场所，最多 10 个。
- 0.8–2 米/像素：更多场所，最多 20 个。
- 0.25–0.8 米/像素：加入建筑，最多 36 个。
- 更近：加入街道及其他地点，最多 36 个。

标签避让道路、所选路线、建筑轮廓、已放置标签、标记和图例；引线置于路网下方。建筑内部庭院按几何空洞处理。没有空位时省略标签，不强行堆叠；搜索仍可使用完整名录。所选地名始终保留在输入框和地图上方，长地图标签截断并提供完整名称提示。

建筑轮廓是可选的本地显示背景，不参与本次路由或 B 的阴影计算。准备命令（依赖既有 GIS 环境）：

```powershell
python scripts/prepare_map_context.py --network data/processed/batch-2 --buildings ../Building_FGDB/Building_Outline.gdb --output data/processed/map-context.json
```

脚本只读原数据，裁取网络范围外扩 50 米，保留多边形空洞并简化 0.4 米；本机生成 2,160 个建筑轮廓。真实服务自动读取默认路径，也可传 `--map-context`；文件绑定网络版本，不能套用到其他网络。生成文件不上传 Git。

## HTTP 扩展与 B 兼容

`GET /api/places?q=ifc&limit=10` 返回建议与精确匹配标记；`GET /api/place?place_id=...` 返回地点及可选接入位置。`GET /api/network` 增加 places、buildings、ui_version 与地图背景摘要。

网页向 `/api/route` 或 `/api/compare` 提交以下结构，其中地点 ID 从搜索结果取得：

```json
{
  "network_version": "当前网络版本",
  "origin_place": "搜索得到的 IFC place_id",
  "destination_place": "搜索得到的香港站 place_id",
  "timestamp": "2026-10-13T12:00:00+08:00",
  "alpha": 2,
  "mode": "development"
}
```

可选 `origin_entry` / `destination_entry` 只能使用该地点返回的接入位置 ID。成功适配的结果增加 `endpoints`，包含地名及实际接入信息。旧的 `origin` / `destination` 节点请求继续支持，但不能与地点字段混用。内部仍调用同一路由服务；B Provider、Cost、分段与 network_version 均未修改，无 B 时仍使用已标明的长度回退。

## 验收与维护文件

- `places.py`：源地名索引、别名搜索、三维接入与通行检查。
- `prepare_map_context.py`：仅供本地生成建筑显示背景。
- `api.py`、`serve.py`：地点 API、请求适配、版本检查和启动。
- `web/index.html`、`app.js`、`style.css`：地名输入、候选、接入选择与地图交互。
- `web/label-layout.js`：无框架依赖的标注碰撞布局。
- `tests/test_places.py`、`test_api.py`、`test_place_labels.js`：搜索、关联、方向、开放规则、HTTP 和标签避让回归。

2026-10-15：140 项 Python 测试及 5 项 Node 标注测试通过。Chrome 实测直接输入 IFC → Hong Kong Station 后提交得到约 122.795 米的源模型路径，界面显示 IFC → 香港站；缺少 B 时没有填造直晒收益。全区域显示 IFC、香港站、中環站、上環站、金鐘站、交易廣場，放大出现建筑，再近出现德輔道中、域多利皇后街。桌面标签无互相重叠，390 像素移动布局无横向溢出。浏览器脚本、截图、地图背景和原始 GIS 留在本地。
