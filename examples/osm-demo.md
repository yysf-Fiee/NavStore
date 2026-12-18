# 用真实 OSM 点位演示 NavStore

## 直接使用武汉大学周边样例

1. 在 `NavStore` 目录打开 PowerShell，运行下方命令。程序会自动创建独立演示数据库。如果已有工作台运行，先结束原服务，或在命令末尾加 `--port 8766`。
2. 打开**数据浏览 → 兴趣点 → 批量导入**。用 [osm-wuhan-pois.json](osm-wuhan-pois.json) 中的完整数组覆盖输入框里的示例，再点击**写入数据库**。同一批记录导入一次即可。
3. 打开**空间检索**，选择兴趣点，填写四个边界。全样例窗口返回 7 条，缩小窗口返回 3 条。页面下方同步显示匹配记录。

```powershell
.\start.cmd --db .\data\osm-wuhan.sqlite
```

| 查询窗口 | 西界经度 | 南界纬度 | 东界经度 | 北界纬度 | 命中 |
|---|---:|---:|---:|---:|---:|
| 全样例 | 114.350 | 30.528 | 114.373 | 30.547 | 7 |
| 校园中段 | 114.355 | 30.535 | 114.362 | 30.540 | 3 |

如果要演示 SQLite 的索引，把下面的查询粘贴到 **SQL 工作台**，点击**分析执行计划**。计划应包含 `VIRTUAL TABLE INDEX` 和业务表主键查询。

```sql
SELECT p.id, p.name, p.category, p.lon, p.lat
FROM pois_rtree AS r
JOIN pois AS p ON p.id = r.id
WHERE r.max_lon >= 114.355 AND r.min_lon <= 114.362
  AND r.max_lat >= 30.535 AND r.min_lat <= 30.540
  AND p.lon BETWEEN 114.355 AND 114.362
  AND p.lat BETWEEN 30.535 AND 30.540;
```

## 换成你自己的演示区域

1. 在 [Overpass Turbo](https://overpass-turbo.eu/) 的地图上缩放到校园或街区，在查询编辑框运行下方查询。`{{bbox}}` 取当前地图视口。`out body 200` 最多输出 200 条。
2. 在导出菜单选择 **raw data**，将原始 JSON 保存为 `NavStore/overpass.json`。
3. 在 `NavStore` 目录运行下面的 PowerShell 转换，再把 `pois-for-navstore.json` 整个数组粘贴到兴趣点的批量导入界面。换一个 `--db` 路径可单独展示新区域。

```text
[out:json][timeout:25];
(
  node["name"]["amenity"]({{bbox}});
  node["name"]["shop"]({{bbox}});
  node["name"]["tourism"]({{bbox}});
);
out body 200;
```

```powershell
$osm = Get-Content -LiteralPath .\overpass.json -Raw -Encoding UTF8 | ConvertFrom-Json
$rows = foreach ($item in $osm.elements) {
    if ($item.type -ne 'node' -or -not $item.tags.name) { continue }
    $category = @($item.tags.amenity, $item.tags.shop, $item.tags.tourism) |
        Where-Object { $_ } | Select-Object -First 1
    [ordered]@{
        name     = $item.tags.name
        category = $category
        lon      = $item.lon
        lat      = $item.lat
    }
}
ConvertTo-Json -InputObject @($rows) -Depth 4 |
    Set-Content -LiteralPath .\pois-for-navstore.json -Encoding UTF8
```

CSV 和点 GeoJSON 也可以整理为同样的对象数组。输入坐标使用 WGS 84 十进制度，GeoJSON Point 的前两项按经度和纬度填写到 `lon` 和 `lat`。真实道路导入需要处理节点 ID 映射、交叉口和单行方向，然后依次写入 `nodes`、`roads`、`edges`。

## 数据来源与许可

© OpenStreetMap contributors。点位数据按 [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/) 提供。[OpenStreetMap 版权与署名说明](https://www.openstreetmap.org/copyright)

本样例根据 Mapcarta 展示的 OSM 节点及十进制度坐标整理。分类为本演示归类。展示地图、答辩截图或 PPT 时保留来源署名。

| 兴趣点 | OSM 节点 | 点位核对页 |
|---|---|---|
| 珞珈山综合商店 | [9722186835](https://www.openstreetmap.org/node/9722186835) | [Mapcarta](https://mapcarta.com/N9722186835) |
| 信息学部快递服务中心 | [13266231641](https://www.openstreetmap.org/node/13266231641) | [Mapcarta](https://mapcarta.com/N13266231641) |
| 爱因斯坦塑像 | [12862472454](https://www.openstreetmap.org/node/12862472454) | [Mapcarta](https://mapcarta.com/N12862472454) |
| 饮食服务中心 | [13271252059](https://www.openstreetmap.org/node/13271252059) | [Mapcarta](https://mapcarta.com/N13271252059) |
| 武汉大学档案馆 | [13273047056](https://www.openstreetmap.org/node/13273047056) | [Mapcarta](https://mapcarta.com/N13273047056) |
| 武汉大学外国专家招待所 | [1197816316](https://www.openstreetmap.org/node/1197816316) | [Mapcarta](https://mapcarta.com/N1197816316) |
| 武汉大学水利水电学院 | [13243415174](https://www.openstreetmap.org/node/13243415174) | [Mapcarta](https://mapcarta.com/N13243415174) |
