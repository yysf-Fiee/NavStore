# 武汉真实 OSM 数据导入

双击 `start.cmd` 或 `city-demo.cmd`。工作台打开 `data/wuhan-osm.sqlite`，空间检索使用武汉城区的经纬度范围。该区域包含江汉、武昌、珞珈山及东湖西南等片区，范围以 [数据快照说明](../data/osm-raw/README.md) 为准。

| 数据 | 实际导入量 | 查看方式 |
|---|---:|---|
| 道路 | 17,754 | 数据浏览 → 路网 |
| 路网节点 | 101,080 | 数据浏览 → 节点 |
| 有向边 | 69,155 | 空间检索 → 有向边 |
| 兴趣点 | 6,455 | 数据浏览 → 兴趣点 |
| 建筑 | 14,988 | SQL 工作台 → OSM 建筑与水系 |
| 水系 | 511 | 城区底图或 SQL 工作台 → OSM 建筑与水系 |

原始 OSM 标签可通过 `osm_road_tags` 和 `osm_poi_tags` 查阅。路网使用 OSM 节点 ID 连通，按共用节点划分路段，并处理常见单行标记。NavStore 的道路分级、通行类型和缺失限速的默认值用于存储与展示。完整转向规则、复杂车辆限制和可通行性需要专门的导航引擎进一步解析。面状兴趣点在表中以从轮廓计算的代表坐标表示。

**空间检索**的底图可拖动和缩放。**离线地图包**可切换「移动地图」和「框选范围」，使用城区、珞珈山周边或东湖西南预设生成 PBF 矢量 MBTiles。瓦片预览从安装好的包读取点、线和面并绘制。当前版本是 OSM 快照 `2026.11.23`。

## 重新导入

在 `NavStore` 目录运行以下命令，生成独立文件。Pyosmium 只用于离线导入。应用运行、查询和生成地图包使用已导入的 SQLite 文件。

```powershell
py -3.11 -m pip install osmium==4.3.1
py -3.11 osm_import.py --output .\data\wuhan-osm-reimport.sqlite
.\start.cmd --db .\data\wuhan-osm-reimport.sqlite
```

需要演示数据库结构升级时，可用真实快照生成一份 v1 迁移源。

```powershell
py -3.11 city_demo.py --legacy .\data\migrations\inbox\wuhan-osm-v1.sqlite
```

© OpenStreetMap contributors · ODbL 1.0。[下载来源、裁切范围和校验值](../data/osm-raw/README.md) · [OpenStreetMap 版权与许可](https://www.openstreetmap.org/copyright)
