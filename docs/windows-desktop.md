# NavStore Windows 桌面版

桌面版适用于 Windows 10/11 x64。GitHub Releases 提供 `NavStore-Setup.exe` 安装程序和 `NavStore-Windows-x64.zip` 便携版，两者内置湖北省 OSM 数据库和 SQLCipher 运行环境。目标电脑需要 Microsoft Edge WebView2 Runtime。若系统没有该组件，请先通过微软官方渠道安装 Evergreen Runtime，再安装或运行 NavStore。

当前安装程序未进行代码签名，Windows 可能显示未知发布者提示。公开分发时建议项目维护者使用可信代码签名证书签名发行文件。

安装程序运行后选择安装目录。默认数据库和应用数据位于 `%LOCALAPPDATA%\NavStore`，用户数据与程序安装目录分开保存。首次启动会复制约 1 GB 的湖北数据库，需预留额外磁盘空间和复制时间。关闭窗口会停止本地服务。

## 从源码构建

需要 Windows x64、CPython 3.11 和 WebView2 SDK。取得 `hubei-osm.sqlite` 后放到 `data/hubei-osm.sqlite`。运行：

```powershell
py -3.11 desktop/build.py --webview-sdk "D:\sdk\webview2-x64"
```

构建输出到 `dist/windows-x64`。可加 `--webview-runtime-installer` 参数打包微软签名的离线 WebView2 Runtime 安装程序。更多构建输入和运行时信息见 `desktop/build.py`。
