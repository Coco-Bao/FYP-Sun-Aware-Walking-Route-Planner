# A/B 合并网页预览（2026-10-24）

已将 partner 的 `feat/b-shadow-exposure` 分支（11a7e21）合并到 main。源分支基于 A 的 1cf8736，可以直接快进；没有覆盖未提交改动。B 原交付记录仍保留其当时的网络与环境信息，本页记录本机重新计算的整合预览。

## 当前 Demo
默认入口为 http://127.0.0.1:8766/ 。启动脚本读取 `data/processed/integrated-zero-2026-10-13`。首次准备时，在下方重现命令中将输出目录改为这个目录，并使用 `--missing-height-policy zero` 计算快照。此设置假设缺少高度的建筑不投影。香港时间 2026-10-13 10:00 的 batch-2 快照已覆盖全部 7,493 条路段。

## 旧版预览记录

Windows 双击仓库根目录 `start_integrated_demo.cmd`。它使用已有 batch-2 网络及本次生成的真实 B 快照，打开 Chrome；服务运行期间使用 http://127.0.0.1:8765/ 。普通 `start_map.cmd` 仍可独立打开不加载 B 的路网，不能将其长度回退结果当作整合后的避晒比较。

在页面输入“利基商業大廈”→“中環街市”，避晒权重设为 5。也可使用带 `from`、`to`、`alpha` 查询参数的网页链接自动填入并计算。页面时间自动采用快照的 **2026-10-13 10:00 香港时间**，用途保持“开发演示”。名称支持原有中英文搜索。

网页包含建筑轮廓、按缩放分级的地名、道路直晒/遮阴/不确定图层、最短路线和避晒候选、距离及直晒比例。建筑与直晒图层可分别开关；改变时间会隐藏旧时刻图层并清除旧路线，现有单时刻快照不能计算任意时刻。

## 数据准备与重现

### 显示语言（2026-10-25）

页首语言选择支持 English、繁體中文和简体中文。默认优先读取浏览器保存的选择，否则依据浏览器语言；本地存储受限时仍可切换。语言变化即时更新表单、地图地名/图例、接入位置、指标和提示，并保留已选地点、接入位置、路线、权重、时间与地图视角，不重新计算路线。

英文地名和街道/楼层优先使用源数据的英文名称，缺少英文时保留源名称；简体地名使用本地字形映射。地点/节点 ID、网络版本、暴露快照与成本公式不随显示语言改变。候选搜索继续接受中英文，不需要将显示文本当作后台节点 ID。

前端翻译在 `src/sunroute/web/i18n.js`，随本地静态资源提供，无 CDN 或翻译 API。地点详情增加双语 `access_details` 字段，保留原 `label` 兼容既有调用方。UI 版本升级为 `multilingual-places-v1`，已运行旧服务时需要重启。

地名字形映射在前后端保持一致，简体显示名称仍能用于搜索；映射一致性纳入回归。验证：149 项 Python 回归及 10 项 Node 测试通过；独立 Chrome 使用真实 Application 输出作离线界面夹具，验证三种语言、路线/选择/视角保持、不重复查询、英文地图和接入信息、三语缺失提示及 390 像素移动布局。本轮未获准重启本地服务，正常 HTTP 端到端刷新需启动新版服务后进行；没有将离线浏览器验收描述为已启动真实服务。

### 原始数据重现

partner 的记录使用 net-fd3fd990… / 7,412 分段，本机已有 net-38c2ec1e… / 7,493 分段，不能直接复用其快照。已用本机源网络和 Building_Outline.gdb 重新运行 B 算法，没有修改 A 的分段、版本和 B 的 Provider 接口。

```powershell
python scripts/compute_exposure.py --network data/processed/batch-2 --buildings ../Building_FGDB/Building_Outline.gdb --timestamp 2026-10-13T10:00:00+08:00 --sample-spacing-m 5 --receiver-offset-m 1.5 --output data/processed/integrated-preview-2026-10-24
python scripts/check_shadow_output.py --network data/processed/batch-2 --output data/processed/integrated-preview-2026-10-24
python scripts/serve.py --network data/processed/batch-2 --exposure data/processed/integrated-preview-2026-10-24/exposure_snapshot.development.json --shade-output data/processed/integrated-preview-2026-10-24 --open-browser
```

输出目录必须是新的。若使用另一目录，可将其作为 `start_integrated_demo.cmd` 的第一个参数。建筑背景默认读取现有 `data/processed/map-context.json`，准备方法见 [地名地图说明](place-search-map.md)。缺少该文件也能显示路网和直晒图层。

本机环境沿用现有 Python 3.13.14、GeoPandas 1.2.0、Pyogrio 0.13.0、PyProj 3.8.0、Shapely 2.2.0、NumPy 2.5.4；未将 partner 的另一套依赖锁定强行安装到原环境。完整环境指纹和文件哈希写入本地 execution.json。

## 本次验收

- 7,493 条分段中 5,894 computed、1,599 missing；无 mock，无人为补零。
- 22,463 个采样点：4,765 直晒、13,313 遮阴、4,385 不确定；接收点为源路面高度加 1.5 米。
- 校验器通过网络版本、源指纹、采样位置、分段比例、样本总数和六份成果文件哈希检查。
- 利基商業大廈 → 中環街市，α=5：最短 515.244 米 / 模型直晒 188.471 米；候选 575.627 米 / 模型直晒 57.323 米；绕行 60.383 米，模型直晒减少 131.148 米。两条路径各自暴露完整。
- IFC → 香港站，α=5：最短 122.795 米 / 模型直晒 37.777 米；候选 253.706 米 / 模型直晒 5.811 米。该例也显示当前权重公式可能接受较大绕行，并未施加硬性绕行上限。
- 交易廣場 → 中環街市等不完整路径保留未知直晒，不输出虚构改善。
- 148 项 Python 回归、5 项 Node 标注测试通过；Chrome 检查命名链接自动计算、真实指标、建筑/直晒开关、时间变化隐藏旧图层、α=0、正式模式拒绝全网缺失及 390 像素移动布局。

以上是固定时刻几何模型的开发预览。建筑高度基准、遮棚/固定覆盖、采样敏感性和入口连接仍需验证；全网 missing 尚不满足正式 evaluation 的完整性要求。单条路径暴露完整不等于现场准确性已验收。本次生成数据、截图、浏览器工具与虚拟环境均留在本地，不上传 Git。
