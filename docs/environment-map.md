# 地理环境展示层

“图层 → 地理环境”控制建筑和路网下方的环境背景。公园／花园为淡绿色，海滨长廊、广场及码头为浅色，水体为浅蓝色，岸线为细灰蓝线。该层不参与搜索成本或遮荫判定。

来源为地政总署 iB1000 官方图幅。原始包、元数据和下载校验信息位于本地 `data/raw/ib1000-central-2026-11-24/`，准备脚本读取其中的 `central-map-context.gpkg`。

```sh
../my_ds_env/bin/python scripts/prepare_environment.py \
  --network data/processed/network-2026-10-16 \
  --source data/raw/ib1000-central-2026-11-24/central-map-context.gpkg \
  --output data/processed/environment-context.json
```

输出文件须为新文件。准备过程只选择 `STATUS=E`：

| 源图层 | 源分类 | 展示类别 |
|---|---|---|
| Site | PAR | park（公园／花园） |
| Site | PRO | promenade（海滨长廊） |
| Site | OSQ | square（广场） |
| Site | PIE | pier（码头） |
| HydroPolygon | PON、RIV、NUL | water（水塘、河流、渠道）；排除 CUL 渠口等其他类别 |
| Shoreline | SWA、HWM | shoreline（海堤线、高水位线） |

同一源 ID、分类的跨图幅片段合并，保留多边形孔洞；统一使用 EPSG:2326 XY，裁剪至路网范围外扩 500 米，并以 0.2 米容差简化。JSON 包含源文件 SHA256、网络版本、源 ID/分类、名称及要素校验值。当前输出共 195 个对象：25 park、4 promenade、1 square、12 pier、95 water、58 shoreline。

`serve.py` 自动加载默认的 `data/processed/environment-context.json`，也可用 `--environment-context <文件>` 显式指定。网络版本、坐标系或校验值不匹配时拒绝加载。未提供环境数据的旧演示仍可运行，环境开关隐藏。

`/api/network.environment` 返回环境元数据和 `features`。每个要素有 `kind`、`geometry_type`、`geometry_2d` 和来源属性；面使用 MultiPolygon 嵌套数组，线使用 MultiLineString 嵌套数组。前端按与路网相同的 SVG 坐标变换显示，保持孔洞并随地图缩放、拖动。

本次使用真实岸线，没有生成维多利亚港的完整海水填充面。公园底色表示场所范围，不表示树冠或整片植被。数据目录由 Git 忽略；交接时需另行提供本地数据或重新生成输出。
