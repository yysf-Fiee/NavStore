# GitHub 上传前验收记录

验收日期：2026-12-18

## 自动化回归

在原项目工作环境执行 `py -3.11 -m unittest discover -s tests -v`，38 项测试全部通过。覆盖数据库生命周期和索引、CRUD 和事务、空间查询、POI CSV/GeoJSON 导入导出、已保存查询、离线包续传和缓存、增量更新、加密及同步等路径。SQLCipher 错误密钥用例会在标准错误输出预期的页校验失败日志，测试本身通过。

在本 GitHub 待上传目录复跑时，发现并补入了三个小型珞珈山增量更新测试夹具，并将测试改为生成小型临时来源库。这样无需把武汉数据库带入湖北省版仓库。调整后共运行 38 项，37 项通过，SQLCipher 专项因当前环境未安装 `sqlcipher3` 而自动跳过。项目已附可选依赖清单 `requirements-stage3.txt`。

## 湖北数据库

用于 Release 的 `hubei-osm.sqlite` 从湖北省源库生成一致性副本，已清空个人用户数据和已保存查询。`PRAGMA quick_check` 返回 `ok`，`PRAGMA foreign_key_check` 返回 0 条违规。主要数据表行数见 Release 目录中的 `SHA256SUMS.json`。

运行中的湖北数据实例通过了 `/api/stats`、`/api/catalog`、`/api/offline/status` 和 `/api/stage3/status` 的 HTTP 冒烟检查。桌面便携包 ZIP 全部成员均通过 CRC 校验，并确认包内包含湖北数据库。

## 浏览器界面冒烟

以 Chromium 浏览器打开本机服务，确认数据浏览、SQL 工作台、空间检索、离线地图包、更新与同步、性能监控和数据库维护页面均可切换并显示内容。实际执行湖北省空间范围检索，地图显示道路、水系和 POI，查询表格正常渲染。未发现未捕获的页面脚本异常或失败的 HTTP 请求。相关界面截图位于 `screenshots/`。

## 范围说明

这次验证覆盖自动化回归、真实湖北库完整性、HTTP 页面/API 和打包文件检查。Setup 当前未进行代码签名。没有在另一台干净 Windows 电脑上安装并测试 Setup，也没有测试没有 WebView2 Runtime 的断网安装过程。GitHub 尚未创建或推送。仓库没有项目源码许可证，公开发布前需由项目维护者确定并添加。
