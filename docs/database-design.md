# NavStore SQLite 数据库设计

阶段一针对移动导航数据的本地持久化，覆盖拓扑、兴趣点、瓦片和用户记录。管理工具在同一台 Windows 设备上运行，由浏览器操作 SQLite 数据文件。

## 1. 程序结构

| 文件 | 职责 |
|---|---|
| `schema.sql` | 业务表、外键、B-tree、R*Tree、索引维护触发器与版本 |
| `storage.py` | 连接生命周期、校验、CRUD、批量事务、空间计算及只读 SQL |
| `app.py` | 本机 HTTP 请求处理、会话和监控 |
| `web/` | 表格、表结构、编辑表单、SQL、空间查询和性能页面 |
| `demo_data.py` | 幂等导入虚构校园素材 |
| `benchmark.py` | 在独立临时库中测试并生成报告 |

```mermaid
flowchart TD
    Operator["浏览器管理工具"] --> API["本机 HTTP 接口"]
    API --> Store["SQLite 数据访问层"]
    API --> Metrics["请求延迟与容量监控"]
    Store --> Tables["SQLite 业务表"]
    Tables --> Triggers["索引维护触发器"]
    Triggers --> Spatial["R*Tree 虚拟表"]
```

## 2. 业务表与关系

所有主键使用 SQLite `INTEGER PRIMARY KEY AUTOINCREMENT`。应用自动分配 ID，浏览器和 API 传入的关系 ID 须在 JavaScript 安全整数范围内。采用 SQLite `STRICT` 表类型。道路等级和通行类别的值域见 [DDL](../schema.sql)。

| 表 | 主要字段 | 关键约束和用途 |
|---|---|---|
| `roads` 路网 | `name`, `road_class`, `speed_kmh` | 道路实体可包含多条有向边，保存通用属性和参考限速 |
| `nodes` 节点 | `name`, `lon`, `lat`, `elevation_m` | 路口或线段端点，坐标采用 WGS 84，海拔可为空 |
| `edges` 边 | `road_id`, `from_node_id`, `to_node_id`, `geometry`, `length_m`, `access` | 起终点必须不同。边按起点到终点有向保存，双向通行写两条边 |
| `pois` 兴趣点 | `name`, `category`, `address`, `lon`, `lat`, `node_id` | 支持名称、类别、地址和坐标，路网节点关联可选 |
| `tiles` 瓦片 | `layer`, `z`, `x`, `y`, `format`, `tile_data` | `(layer,z,x,y)` 唯一，XYZ 行号从北向南，Z 范围 0 到 22，文件以 BLOB 保存 |
| `user_data` 用户数据 | `kind`, `label`, `poi_id`, `payload`, `created_at` | 收藏、历史或搜索记录，附加内容是 JSON 对象，创建时间用 UTC |

道路和节点被有向边引用时，外键限制删除。删除名下没有边且关联了 POI 的节点时，POI 的 `node_id` 置空。删除 POI 后，用户记录保留，`poi_id` 置空。B-tree 索引覆盖路网外键、兴趣点类别与名称、用户记录类型与时间和瓦片唯一地址。管理界面的名称包含搜索使用 `instr`，属性索引的查询示例使用 `category = ? ORDER BY name`。

`edges.geometry` 是 `[[经度,纬度],…]` 折线数组。写入时校验坐标范围、顶点数量和首尾坐标，并用 Haversine 公式累加长度。省略折线可根据两节点生成直线。节点已有边引用时，移动节点须先在多表事务中删除受影响的边，改坐标，再重建边。阶段一每条折线的相邻点经度差最多 180°，全球数据按经线拆段后再导入。

瓦片正文支持 `pbf/png/jpg/webp` 格式标签和最多 5 MiB 的字节载荷。管理界面支持上传原文件与下载原始字节，API 批量导入用 Base64。瓦片表保存当前 XYZ 检索模型，第二阶段可通过离线包适配器转换 MBTiles 的 TMS 行号。

## 3. 数据库生命周期与事务

- 初次启动在指定路径创建数据库，DDL 在同一事务提交。使用 `application_id` 和 `user_version=1` 识别本项目文件与版本。
- 每次请求按用途获取只读或可写连接，用完关闭。每个连接启用外键，设置 3 秒锁等待和 `synchronous=FULL`。
- 写操作使用参数化 SQL。单条操作和批量操作均使用 `BEGIN IMMEDIATE`、提交或回滚。批量事务可以混合表与操作，顺序执行，最高 2,000 项。同一事务中新建记录的自动 ID 在提交后返回，父子一起导入可先导入父记录再引用其 ID。
- 当前 Windows 测试环境的 SQLite 3.39.4 使用 `DELETE` 日志，已具备读写和事务保护。经 SQLite 官方确认修复 WAL-reset 的版本可显式启用 WAL。 [SQLite 日志文档](https://www.sqlite.org/wal.html#the_wal_reset_bug)
- SQL 工作台只读，支持单条 SELECT/CTE 和 `EXPLAIN QUERY PLAN`。对计算时长、输出行数和单元格预览设有边界。写入由表单和结构化事务面板执行。服务监听 `127.0.0.1`，控制台显示实际地址。

## 4. 空间查询

原生 SQLite R*Tree 由 `nodes_rtree`、`pois_rtree`、`edges_rtree` 组成。每条索引保存业务 ID 和外接矩形的最小、最大经纬度。三张业务表的 INSERT、空间字段 UPDATE 和 DELETE 触发器更新对应索引。索引与业务写入共用事务。 [SQLite R*Tree 模块](https://www.sqlite.org/rtree.html)

1. 以查询矩形与外接矩形相交作为索引过滤条件。
2. 对节点与 POI 比较原始坐标，消除 R*Tree 浮点外扩带来的边界误报。对边逐段执行矩形裁剪，去除外接矩形相交但折线未相交的对象。
3. 返回命中要素并在浏览器绘制它们的查询坐标。边界相切算作命中。跨日界线的矩形拆为两个范围。

```sql
EXPLAIN QUERY PLAN
SELECT p.id, p.name
FROM pois_rtree AS r
JOIN pois AS p ON p.id = r.id
WHERE r.max_lon >= 114.354 AND r.min_lon <= 114.362
  AND r.max_lat >= 30.537 AND r.min_lat <= 30.543
  AND p.lon BETWEEN 114.354 AND 114.362
  AND p.lat BETWEEN 30.537 AND 30.543;
```

实际执行计划包含 `VIRTUAL TABLE INDEX` 和业务表主键查询。管理工具直接展示 SQLite 返回的计划行。 [SQLite 执行计划文档](https://www.sqlite.org/eqp.html)

## 5. 课程材料如何落到代码

| 课程材料 | 阶段一落点 |
|---|---|
| 第 4 次课《空间索引与数据检索》 | MBR 过滤加点或折线精炼，并与无索引扫描核对结果 |
| 第 8 次课《移动端数据存储与离线能力》 | SQLite、R*Tree、批量事务、DAO 分层、瓦片 BLOB 与存储性能测试 |
| 第 9 次课《地图渲染与可视化引擎》 | Z/X/Y 瓦片层级，空间结果预览按经纬度绘制命中范围 |
| 第 10 次课《语音交互与多模态引导》 | POI 保留名称、类别、地址和坐标，可供后续导航查询 |
| 第 11 次课《跨平台适配与平台抽象层设计》 | 数据访问层独立于管理网页，后续可为移动系统添加 SQLite 适配和应用数据目录 |

## 6. 后续阶段衔接

阶段二对接 MBTiles 包、按区域下载、断点续传及缓存。阶段三对接差量更新、压缩和加密密钥管理。阶段一使用普通 SQLite，演示库内容均为虚构。阶段一基准覆盖 Windows 上的本地数据库性能，手机端性能需要在对应设备和文件系统测量。
