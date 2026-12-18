# NavStore 界面审计

以下清单以修改前的 HTML、样式与脚本为准。

## 删除、隐藏与移入提示

| 页面 | 原文或节点 | 处理 |
| --- | --- | --- |
| 外壳 | 空间数据工作台 | 删除重复的产品说明 |
| 外壳 | 数据浏览 | 隐藏与主标题重复的页名，保留本地工作区位置 |
| data | 查看导航数据、表结构与空间索引。 | 删除功能介绍 |
| data | pois | 保留表名，改为同行的等宽文字 |
| data | #table-description | 隐藏节点，表说明移入表名提示 |
| data | .pane-icon table | 隐藏无操作含义的装饰图标 |
| sql | 执行只读 SQL，或通过执行计划查看实际使用的索引。 | 删除副标题，将只读限制放入编辑器提示 |
| sql | #sql-result-info | 保留结果、状态、限制或归属 |
| sql | #optimizer-info | 保留结果、状态、限制或归属 |
| sql | .pane-icon database | 隐藏无操作含义的装饰图标 |
| geo | 使用 R*Tree 过滤候选，并用原始点坐标或折线判断真实相交。 | 删除副标题，将空间索引原理放入查询标题提示 |
| geo | #geo-city | 保留结果、状态、限制或归属 |
| geo | #geo-status-hits | 隐藏重复命中摘要，结果栏保留 #geo-info |
| geo | .pane-icon settings | 隐藏无操作含义的装饰图标 |
| geo | #geo-info | 保留结果、状态、限制或归属 |
| offline | 选择覆盖区域和缩放级别，下载瓦片并在本机查看。 | 删除功能介绍 |
| offline | 在地图上拖动选择矩形 | 隐藏节点，操作教学移入地图提示 |
| offline | .pane-icon settings | 隐藏无操作含义的装饰图标 |
| offline | #offline-estimate | 保留结果、状态、限制或归属 |
| offline | #offline-list-info | 保留结果、状态、限制或归属 |
| offline | #offline-preview-source | 保留结果、状态、限制或归属 |
| offline | #offline-tile-address | 保留结果、状态、限制或归属 |
| offline | #offline-tile-info | 保留结果、状态、限制或归属 |
| offline | #offline-preview-credit | 保留结果、状态、限制或归属 |
| updates | 查看离线包版本、压缩存储文件并同步加密记录。 | 删除功能介绍 |
| updates | 选择已安装的离线包。 | 保留结果、状态、限制或归属 |
| updates | #updates-error | 保留结果、状态、限制或归属 |
| updates | 最近 60 个差量任务 | 保留结果、状态、限制或归属 |
| updates | #vault-note | 保留结果、状态、限制或归属 |
| updates | #vault-error | 保留结果、状态、限制或归属 |
| updates | 用同一个同步口令，在两台设备互换加密文件。回传文件会确认已接收的进度。 | 删除重复流程教学，保留同口令约束和已接收进度确认提示 |
| updates | 解锁后开始同步。 | 保留锁定状态 |
| updates | #sync-result | 保留结果、状态、限制或归属 |
| updates | #sync-error | 保留结果、状态、限制或归属 |
| perf | 查看当前进程的请求延迟和数据库空间占用。 | 删除功能介绍 |
| perf | #perf-count | 保留结果、状态、限制或归属 |
| perf | 最近最多 120 条 | 保留结果、状态、限制或归属 |
| perf | #storage-sample-count | 保留结果、状态、限制或归属 |
| maintenance | 查看格式版本、生成迁移副本并维护查询规划统计。 | 删除功能介绍 |
| maintenance | 把 NavStore 的 SQLite 源文件放到收件目录，然后刷新列表。运行中的源库可通过下面的命令行工具创建一致性副本。 | 缩短导入说明，保留目录和一致性副本提示 |
| maintenance | #migration-preview | 保留结果、状态、限制或归属 |
| maintenance | #migration-result | 保留结果、状态、限制或归属 |
| maintenance | #migration-error | 保留结果、状态、限制或归属 |
| maintenance | SQLite 按统计信息和可用索引估算代价并选择计划。大量导入数据后可重新采样。 | 移入刷新统计按钮提示 |
| maintenance | #optimizer-refresh-info | 保留结果、状态、限制或归属 |
| maintenance | #optimizer-refresh-error | 保留结果、状态、限制或归属 |
| maintenance | #migration-backups | 保留结果、状态、限制或归属 |
| maintenance | 运行 start.cmd 打开武汉 OSM 数据库。 | 保留数据来源和启动状态 |
| maintenance | © OpenStreetMap contributors (ODbL 1.0) | 保留结果、状态、限制或归属 |

## 指标辅助说明

| 区域 | 删除 | 保留 |
| --- | --- | --- |
| 数据浏览 | SQLite 表、业务表记录合计、当前数据库事务日志 | R*Tree 虚拟表、事务日志模式的实际值 |
| 离线地图包 | 离线地图包（并入标签）、当前存储卷（并入标签） | 已安装及续传文件、当前会话统计范围 |
| 更新与同步 | 可用本机版本 | 压缩后接收字节、应用耗时范围、加密状态 |
| 性能监控 | 无，四项均能区分指标范围或样本 | 主库及现存日志、成功查询样本、缓存读数、已安装及下载中 |

## JavaScript 直接引用的节点

清单含动态文案、错误、结果容器和控件。静态及间接引用的 ID 也一并保留。仅隐藏在上表明确标记的动态文案节点。

| 页面 | 节点 ID（不分脚本） |
| --- | --- |
| 外壳 | `#confirm-dialog`、`#confirm-message`、`#confirm-submit`、`#connection`、`#current-view`、`#dialog`、`#dialog-body`、`#dialog-close`、`#dialog-error`、`#dialog-title`、`#global-error`、`#navigation`、`#offline-nav`、`#rail-database`、`#toast`、`#updates-nav`、`#console-rail`、`#rail-toggle`、`#theme-toggle` |
| data | `#batch-open`、`#data-error`、`#data-mode`、`#data-summary`、`#data-table`、`#insert-open`、`#page-label`、`#page-next`、`#page-prev`、`#schema-content`、`#schema-list`、`#search`、`#search-form`、`#table-code`、`#table-description`、`#table-loading-track`、`#table-select`、`#table-title`、`#write-tools` |
| sql | `#sql-colored`、`#sql-current-line`、`#sql-error`、`#sql-example`、`#sql-format`、`#sql-highlight`、`#sql-indexes`、`#sql-lines`、`#sql-plan`、`#sql-result`、`#sql-result-info`、`#sql-result-title`、`#sql-run`、`#sql-tables`、`#sql-text`、`#tx-open`、`#optimizer-error`、`#optimizer-info`、`#optimizer-panel`、`#optimizer-plan`、`#optimizer-tips`、`#sql-analyze` |
| geo | `#geo-city`、`#geo-error`、`#geo-form`、`#geo-info`、`#geo-map`、`#geo-map-dimension`、`#geo-map-poi`、`#geo-map-tools`、`#geo-preview-empty`、`#geo-result`、`#geo-table`、`#geo-water-legend`、`#geo-dock-legend`、`#geo-status`、`#geo-status-hits`、`#geo-viewport` |
| offline | `#offline-packs`、`#offline-cache-panel`、`#offline-dock-body`、`#offline-dock-list`、`#offline-preview`、`#offline-task-dock`、`#offline-attribution`、`#offline-cache-facts`、`#offline-clear`、`#offline-create`、`#offline-error`、`#offline-estimate`、`#offline-focus`、`#offline-form`、`#offline-form-error`、`#offline-list-info`、`#offline-map`、`#offline-map-dimension`、`#offline-map-hint`、`#offline-map-poi`、`#offline-map-tools`、`#offline-maxzoom`、`#offline-minzoom`、`#offline-name`、`#offline-pan`、`#offline-preset`、`#offline-preview-credit`、`#offline-preview-source`、`#offline-preview-title`、`#offline-select`、`#offline-source`、`#offline-summary`、`#offline-tile`、`#offline-tile-address`、`#offline-tile-directions`、`#offline-tile-info`、`#offline-tile-reload`、`#offline-tile-zoom`、`#offline-version` |
| updates | `#archive-codec`、`#archive-facts`、`#archive-measure`、`#archive-pack`、`#archive-save`、`#delta-apply`、`#delta-base`、`#delta-bytes`、`#delta-check`、`#delta-log`、`#delta-pack`、`#delta-phase`、`#delta-progress`、`#delta-resume`、`#delta-target`、`#record-clear`、`#record-title`、`#record-value`、`#road-measure`、`#sync-content`、`#sync-cursor`、`#sync-device`、`#sync-error`、`#sync-export`、`#sync-file`、`#sync-import`、`#sync-locked`、`#sync-password`、`#sync-peer`、`#sync-peers`、`#sync-result`、`#updates-error`、`#updates-summary`、`#vault-cipher`、`#vault-content`、`#vault-error`、`#vault-lock`、`#vault-mode`、`#vault-note`、`#vault-password`、`#vault-records`、`#vault-save`、`#vault-unlock`、`#vault-unlock-button` |
| perf | `#perf-count`、`#perf-refresh`、`#perf-summary`、`#perf-table`、`#space-facts`、`#trend-chart`、`#trend-empty`、`#trend-tooltip`、`#storage-chart`、`#storage-legend`、`#storage-sample-count`、`#storage-tooltip` |
| maintenance | `#city-mode-info`、`#city-mode-label`、`#maintenance-refresh`、`#migration-backups`、`#migration-error`、`#migration-inbox`、`#migration-preview`、`#migration-result`、`#migration-run`、`#migration-source`、`#migration-version`、`#optimizer-refresh`、`#optimizer-refresh-error`、`#optimizer-refresh-info` |

## 图标和点击区域

| 用途 | 原尺寸 | 统一后 |
| --- | --- | --- |
| 普通按钮、面板标题、指标 | 14px，偏重的刷新图标例外为 16px / 2.25 线宽 | 普通按钮和必要标题 16px，指标 14px，装饰性标题图标隐藏 |
| 导航、品牌 | 共用 16px，导航项 36px 高 | 导航 18px、最小目标 40×40px，品牌 20px |
| 空态、反馈与小型标志 | 空态 24px、反馈 14px、排序箭头随 12px 表头字体 | 24px、14px、12px |
| 地图缩放、主题 | 全角加减号及主题伪元素，随字号缩放 | 沿用本地 SVG，16px / 1.75，纯图标目标 32×32px |
| 状态点、图例和线段 | 6px 状态点，其余跟随各场景绘制令牌 | 数据标记而非操作图标，沿用各自尺寸 |
| 非标准命中区 | 分页及浮动 Dock 按钮 28px，搜索按钮已有 32px | 按钮统一 32px，导航例外为 40px |

全部操作 SVG 使用 1.75 线宽。

## 验收

两套主题均用本地 Chromium 和真实武汉 OSM 数据验收。两个桌面视口均检查了侧栏收起与展开。写入测试使用临时数据库副本。

| 项 | 结果 |
| --- | --- |
| 1. 页头 | 七个页面各保留一个主标题，功能副标题已清理。 |
| 2. 表说明 | #table-description 保留并隐藏，表名提供对应提示。 |
| 3. 装饰图标 | .pane-icon 均隐藏，保留必要的功能图标。 |
| 4. 图标尺寸 | 导航 18px、普通按钮 16px，SVG 线宽 1.75。 |
| 5. 图标点击区 | 纯图标按钮至少 32×32px，并具有名称和提示。收起的导航为 40×40px。 |
| 6. 控件高度 | 普通按钮、输入框、下拉框与文件选择控件为 32px。多行编辑器按其内容区尺寸呈现。 |
| 7. 数据行 | 实测 36px。翻页、切表和查询经过 0/80/350/800/1500ms 仿真验证。 |
| 8. 面板 | 独立面板与工作区外框 6px，普通面板头部至少 52px。内部区块共用外框。地图折叠栏沿用 40px。 |
| 9. 辅助字号 | 使用 12px 辅助字阶，普通正文、表格、输入和按钮为 13px。 |
| 10. 等宽字体 | 表名、字段、经纬度、版本和字节读数使用本地 JetBrains Mono。中文界面依序回退到系统字体。 |
| 11. SQL 编辑器 | 比对了全部 Neon 颜色令牌，运行语法高亮、输入、滚动、复制测试。 |
| 12. 功能 | 通过地图 2D/2.5D、POI 联动、框选、离线包管理、数据库记录编辑及迁移回归。浏览器验证加密记录新增、编辑、删除、同步文件导出与导入校验，双设备合并由项目测试覆盖。 |
| 13. 键盘 | 导航、表格操作和对话框保留可访问入口。实测 Tab 焦点与行内按钮的 2px 焦点环，采用系统减少动态效果设置时关闭过渡。 |
| 14. DOM 与脚本 | 比对原有 ID 并在浏览器检查其唯一性，验收期间无 JavaScript 异常。 |
| 15. 桌面布局 | 1440×900 和 1280×720 下检查七个页面、明暗主题、侧栏开合。主页面无横向滚动，与数据表自身滚动分别检查。 |
| 16. 本地资源 | 浏览器阻断非本机请求，记录到的外部请求为零。字体、地图和图标资源均在本地读取。 |

保留了 SQLite 连接状态、坐标与缩放级别、单位、结果和耗时、状态与进度、字段类型与索引信息、设计约束、错误原因、删除确认及 OSM 数据署名。

必要文本对比度抽查覆盖了两个主题的普通文字、按钮、导航和语义标签。深色面板的辅助文字为约 5.5:1，浅色工具区的辅助文字为约 5.9:1，主按钮白字为约 6.3:1。
