# NavStore 离线地图包管理设计

阶段二在同一工作台向导中接入选区、下载、发布、本地读取和管理。启动仍使用 `start.cmd`，无需独立的瓦片服务器即可演示。默认武汉源提供可框选的 PBF。珞珈山双版本源提供预发布的固定范围 PBF；PNG 可通过配置授权远程源验收。© OpenStreetMap contributors。[数据来源](../examples/osm-demo.md)

## 1. 组件与数据流

| 文件 | 职责 |
|---|---|
| `offline_tiles.py` | Web Mercator 瓦片金字塔、XYZ/TMS 换算、MBTiles 读写 |
| `offline_sources.py` | 武汉本地 PBF 及珞珈山双版本发布、远程版本清单与受限 HTTP 瓦片读取 |
| `offline.py` | 下载调度、暂停续传、完整性检查、发布、版本和磁盘管理 |
| `offline_cache.py` | 内存和 SQLite 磁盘 LRU、用量与命中统计 |
| `web/offline.js` | 地图框选、任务进度、缓存仪表盘、已安装瓦片预览 |
| `tests/test_stage_two.py` | 格式、续传、更新、HTTP 接口、预加载与 LRU 验收 |

```mermaid
flowchart TD
    UI["地图选区和任务列表"] --> API["离线包接口"]
    API --> Queue["持久化下载队列"]
    Source["版本化瓦片源"] --> Queue
    Queue --> Part["暂存 MBTiles"]
    Part --> Pack["已安装 MBTiles"]
    API --> Memory["内存 LRU"]
    Memory --> Disk["磁盘 LRU"]
    Disk --> Pack
```

## 2. MBTiles 结构

| 项目 | 实现 |
|---|---|
| `metadata(name,value)` | 保存 `name`、`format`、`version`、`bounds`、`center`、`minzoom`、`maxzoom` 和署名 |
| `tiles` | 保存 `zoom_level`、`tile_column`、`tile_row`、`tile_data`，前三列组成唯一主键 |
| 坐标 | 输入口和 HTTP 瓦片地址为 XYZ，文件行号为 TMS，即 `tile_row = (1 << z) - 1 - y` |
| PNG | BLOB 保存原始 PNG，下载时检查签名、尺寸和结束块 |
| PBF | BLOB 保存 gzip 压缩的 MVT。预览接口声明 gzip 编码，`metadata.json` 描述 `vector_layers` |
| 选区 | WGS 84 经纬度转 Web Mercator 网格，按所选各级切片。经纬度范围、层级、单包 4,096 张与 256 MiB 瓦片载荷上限在服务端验证 |

标准格式可用 SQLite 或 MBTiles 兼容工具核验。[MBTiles 1.3 规范](https://github.com/mapbox/mbtiles-spec/blob/master/1.3/spec.md)

## 3. 下载及版本状态

1. 任务根据来源、固定版本、矩形及级别生成瓦片清单，写入 `downloads.sqlite`。默认一个后台下载任务串行工作。
2. 每张已校验的瓦片提交到相应的 `.part` SQLite 文件，然后刷新进度。下载中断或退出后保留 `.part`。
3. 继续任务先扫描暂存文件的主键及行数，按瓦片跳过已提交部分。中断前尚未提交的那一张重新获取。
4. 全部获取后核对数量与 SQLite `quick_check`，写入完成标记，原子替换成正式 `.mbtiles`。若在发布文件和更新任务状态之间中断，启动时用完成标记对账。
5. 检查更新读取来源最新版。新版沿用原选区，下载期间旧版可预览和导出，发布后切换到新版并移除旧版缓存。差量升级请进入“更新与同步”。
6. 删除移除正式文件、暂存文件与对应缓存。离线目录由单个实例管理，测试时可以用 `--offline-dir` 单独运行。

## 4. 缓存与预加载

读取顺序为内存 LRU、磁盘 LRU、正式 MBTiles。两个缓存分别按字节计量，默认内存 **8 MiB**、磁盘瓦片载荷 **48 MiB**。内存用有序字典调整最近访问位置。磁盘用 SQLite 保存 BLOB 和访问顺序，容量不足时按最久未用顺序删除。仪表盘分别展示缓存 BLOB 总量与真实文件占用。

缓存键包含包 ID、已安装版本和 XYZ。预览完一张瓦片后，在后台读取同级八邻域，包外瓦片自动跳过。预加载写入缓存并单独计数。命中率按实际读取请求计算，包含内存与磁盘命中。缓存可以独立清空，已下载的 MBTiles 继续可读。

## 5. 接入已有授权的瓦片服务

用 `start.cmd --offline-sources .\sources.json` 加载配置。每个来源提供 JSON 清单，清单里用带 `{version}` 的不可变 URL 固定下载快照。该版本须持续可访问到续传或整包更新完成。远程端点使用 HTTPS，本机测试端点支持 HTTP。公开 OSM 瓦片端点的使用政策禁止离线批量下载。[OSMF 瓦片使用政策](https://operations.osmfoundation.org/policies/tiles/)

`sources.json` 示例，其中域名替换成实际获授权的服务。

```json
{
  "sources": [
    {"id": "city-survey", "manifest": "https://maps.example.org/city/manifest.json"}
  ]
}
```

远程清单示例。PBF 源使用 `format: "pbf"`，并提供 `vector_layers` 数组，每一层包含 `id` 和 `fields`，可加 `minzoom`、`maxzoom`。覆盖内的瓦片须返回 HTTP 200 及有效 PNG 或 MVT。下载失败会保留已提交瓦片。

```json
{
  "name": "城区调查地图",
  "version": "r2",
  "format": "png",
  "tiles": "https://maps.example.org/city/{version}/{z}/{x}/{y}.png",
  "bounds": [114.285, 30.492, 114.438, 30.621],
  "minzoom": 12,
  "maxzoom": 17,
  "attribution": "数据提供方 · 离线使用许可"
}
```

## 6. 课堂验收

| 作业要求 | 可复现操作 |
|---|---|
| MBTiles 与金字塔 | 下载珞珈山 PBF；验收 PNG 时另接授权源。导出并检查 `metadata` 和 `tiles` |
| 下载进度与续传 | 选择武汉城区示例并将最高缩放调到 16，暂停，退出服务，重启后继续 |
| 存储管理与更新 | 在“离线地图包”的“瓦片源”选择“武汉珞珈山 双版本离线包”，保留预选版本 2026.11.23-r1，点“开始下载”。安装完成后到“更新与同步 → 增量更新”选择该包，点“检查更新 → 下载并应用差量”，核对目标版本 2026.11.23-r2 及更新日志。返回离线包页预览新版。 |
| 瓦片缓存与预加载 | 预览后点重新读取，查看内存命中，再移动到相邻瓦片 |
| 数据库管理 | 用导航栏切回阶段一入口，执行 CRUD、SQL 或空间查询 |

复现命令为 `py -3.11 -m unittest discover -s tests -v` 和 `py -3.11 benchmark_offline.py`。下载吞吐、缓存命中率、加载 P50/P95 和重启续传结果见 [性能报告](offline-performance.html)。
