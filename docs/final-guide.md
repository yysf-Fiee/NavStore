# NavStore 完整系统说明

## 启动与验收

在 Windows 上双击项目根目录的 `start.cmd` 或 `city-demo.cmd` 进入真实武汉 OSM 场景。也可在项目目录运行下方命令。需要 Python 3.11+、SQLite 3.37+ 和浏览器。工作台和本机矢量瓦片源可在离线环境使用。

```powershell
.\start.cmd
.\city-demo.cmd --port 8766
```

工作台服务绑定本机回环地址。移动宽度通过响应式网页适配，当前交付是本机浏览器工作台。武汉数据、下载任务、缓存和加密库位于 `data/wuhan-osm.sqlite` 及 `data/wuhan-osm-offline/`。

| 验收项 | 操作入口 | 实现 |
|---|---|---|
| SQLite 与空间检索 | 数据浏览、SQL 工作台、空间检索 | 业务表、事务、R*Tree 初筛、精确相交复核 |
| 离线地图包 | 离线地图包 | 真实武汉 PBF 矢量 MBTiles、下载续传、两级缓存 |
| 增量与隐私 | 更新与同步 | 增量应用、差分压缩、SQLCipher 加密、设备文件同步 |
| 查询诊断 | SQL 工作台 → 性能诊断 | SQLite 执行计划、查询计时、验证候选索引 |
| 格式升级 | 数据库维护 → 复制并迁移 | v1 检测、v2 转换、校验、源库保留 |
| 存储监控 | 性能监控 | 数据库大小、P95、缓存命中率、三条空间趋势 |
| 大库性能 | `benchmark_final.py` | 真实写入超过 1 GiB 的 SQLite 文件，重复测量 |
| 城市演示 | `city-demo.cmd`、数据库维护 | 从检索与下载到更新、缓存预览和性能核查 |

## 数据与架构

浏览器使用同源本机 HTTP 接口。核心数据库保存 `roads`、`nodes`、`edges`、`pois`、`tiles` 和 `user_data`。空间表使用 WGS 84 经纬度和 R*Tree。离线包管理器维护独立的 MBTiles 文件、下载任务数据库及内存/磁盘 LRU 缓存。私密记录库与导航主库分开，SQLCipher 组件的安装方法见[阶段三设计](stage3-design.md)。普通 `user_data` 表用于导航业务记录，私密记录应使用独立加密库。字段级加密与 SQLCipher 页级加密的状态可在**更新与同步**中查看。设备同步传输使用应用导出的加密文件。

| 层 | 文件 | 职责 |
|---|---|---|
| 接入 | [app.py](../app.py) | 路由、本机授权、请求计时、周期采样 |
| 数据 | [storage.py](../storage.py)、[schema.sql](../schema.sql) | 编辑、事务、空间检索、历史 v1 定义 |
| 查优与迁移 | [query_optimizer.py](../query_optimizer.py)、[migration.py](../migration.py) | 诊断、统计、备份、兼容升级 |
| 瓦片与发布 | [offline.py](../offline.py)、[incremental.py](../incremental.py)、[road_compression.py](../road_compression.py) | 获取、缓存、版本发布和压缩 |
| 隐私与同步 | [private_data.py](../private_data.py)、[vault_crypto.py](../vault_crypto.py) | 独立私密数据存储、加密交换、同步状态 |
| 场景和验收 | [city_demo.py](../city_demo.py)、[benchmark_final.py](../benchmark_final.py)、[test_final.py](../tests/test_final.py) | 城区数据、真实文件压测、端到端检查 |

## 查询优化

SQLite 根据索引和统计信息估算执行代价。**SQL 工作台 → 载入查询示例 → 索引推荐演示 → 性能诊断**会显示真实库的计划和一次受限的只读执行结果。示例语句按 `pois.address` 排序，会显示临时同结构库中新增索引后的计划。诊断目前覆盖常见的单表筛选与排序；多表查询依然可以查看执行计划。候选索引建议以 DDL 和计划对比显示，需要在维护流程中人工评估写入成本和实际效果。[SQLite 查询规划器](https://www.sqlite.org/queryplanner.html)

**数据库维护 → 刷新统计**按每个索引的近似采样上限 400 更新统计。批量导入或数据分布显著变化后，刷新可给规划器提供较新的估算依据。业务表无筛选计数由事务触发器维护。按 POI 名称精确等值检索使用 v2 新增索引；按空间范围检索复用 R*Tree；按最后一条主键继续查询可使用 SQL 工作台的「基于主键的深页查询」示例。[SQLite ANALYZE](https://www.sqlite.org/lang_analyze.html)

| 操作 | 接口 |
|---|---|
| 显示实际计划及推荐证据 | `POST /api/optimizer/analyze`，提交 `{"sql":"SELECT …"}` |
| 重新采样业务表 | `POST /api/optimizer/refresh` |
| 查询活动库与兼容性 | `GET /api/maintenance/status` |
| 创建新版 SQLite 副本 | `POST /api/maintenance/migrate`，提交收件目录文件名 |
| 读取查询时间与存储采样 | `GET /api/stats` |

上述写请求沿用本机服务生成的会话令牌。诊断 SQL 与原 SQL 编辑器共用只读授权和执行时间限制。

## 数据迁移与恢复

| 输入 | 处理 |
|---|---|
| 新文件或空库 | 在同一事务内建立业务结构和 v2 对象 |
| NavStore v1 | 正常启动前生成备份，并在事务内加名称索引、计数表和事务触发器 |
| NavStore v2 | 正常打开；迁移工具可生成校验后的同版本副本 |
| 其他 SQLite、未来版本或损坏文件 | 报告不兼容或校验错误，保留源文件 |

启动升级使用 SQLite Online Backup API 取得一致性快照，备份位于活动库目录下的 `migrations/backups/`。复制迁移先写独立临时库，在通过完整性、外键和计数核对后发布到 `migrations/converted/`。旧的行、主键、外键及空间索引数据随 SQLite 复制保留；MBTiles 和加密库有独立的文件和版本管理。[SQLite 在线备份](https://sqlite.org/backup.html)

用界面演示时，在**数据库维护**选择收件目录中的 `wuhan-v1.sqlite`。如果收件目录为空，可生成样例。下方也给出检查和命令行迁移方法。

```powershell
py -3.11 city_demo.py
py -3.11 migration.py .\data\migrations\inbox\wuhan-v1.sqlite
py -3.11 migration.py .\data\migrations\inbox\wuhan-v1.sqlite --to .\data\wuhan-migrated.sqlite
```

`city_demo.py` 首次运行生成收件样例，可用 `--legacy` 指定不同文件名。用 `start.cmd --db .\data\wuhan-migrated.sqlite` 单独检查转换结果。需要从备份恢复时，可把备份迁移到一个新文件，再打开该文件核对时间点和数据。

## 监控与性能结果

服务约每 5 秒在后台采样数据库文件及日志、已安装和下载中的离线包、磁盘缓存文件。内存中保留最近 120 次采样，约 10 分钟，重启后重新计数。图上的 P95 是最近成功查询请求的服务端耗时；缓存命中率使用「内存命中 + 磁盘命中」除以被计数的瓦片读取次数。主库磁盘可用空间显示的是活动数据库所在磁盘卷。

大库验收使用 Windows、SQLite 3.39.4，库文件实际占用 **1,355,337,728 字节（约 1.26 GiB）**，含 **240,000 条 POI 和 22,000 张 PNG 瓦片**。下表单位为毫秒，是数据库操作的进程内耗时。六项目标路线各执行 40 次。空间对照使用相同的 91 个结果验证等价。

| 操作 | P95 | 最大 |
|---|---:|---:|
| XYZ 单瓦片读取，含 59,008 字节 BLOB | 0.297 | 0.387 |
| POI 名称等值查询 | 0.118 | 0.129 |
| 主键键集翻页，15 条 | 0.134 | 0.158 |
| R*Tree 边界查询，91 条 | 0.314 | 0.991 |
| 瓦片数据表首页 | 0.215 | 0.286 |
| 业务与索引目录计数 | 0.258 | 0.427 |
| 相同范围全表扫描，10 次 | 16.336 | 16.336 |

「小于 1 秒」适用于上述数据与查询负载。全表任意子串、跨大量要素的复杂聚合、操作系统缓存完全清空和其他硬件需要单独评估。原始样本统计、环境和执行计划见 [final-benchmark-results.json](final-benchmark-results.json)。

```powershell
py -3.11 -m unittest discover -s tests -v
py -3.11 benchmark_final.py
```

压测需要约 2 GiB 可用空间，脚本在独立临时文件夹测量。完成后保留报告。真实数据浏览器验收在上一级工作区执行 `node .\work\ui-acceptance.cjs --osm`。

## 武汉演示

双击 `city-demo.cmd`。当前武汉库含 17,754 条道路、101,080 个路网节点、69,155 条有向边、6,455 个兴趣点、14,988 个建筑要素和 511 个水系要素。地图由矢量点、线和面实时绘制。© OpenStreetMap contributors。[导入和操作说明](osm-import.md) · [许可与署名](https://www.openstreetmap.org/copyright)

1. **空间检索**拖动和缩放城区矢量底图。可用城区预填边界查询兴趣点，再切换有向边，查看地图和结果表。
2. **离线地图包**在真实地图上框选范围，安装武汉 OSM 的 PBF 矢量包。再次读取同一瓦片，可以观察内存 LRU 命中。
3. **更新与同步**检查已安装真实快照的版本。在“离线地图包”的“瓦片源”选择“武汉珞珈山 双版本离线包”，保留预选版本 2026.11.23-r1，点“开始下载”。安装完成后到“更新与同步 → 增量更新”选择该包，点“检查更新 → 下载并应用差量”，核对目标版本 2026.11.23-r2 及更新日志。存储压缩与加密页也可以直接使用。
4. **SQL 工作台**演示索引推荐，**数据库维护**演示 v1 → v2。
5. **性能监控**核对查询 P95、缓存命中率和空间趋势。
