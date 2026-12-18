using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

internal static class Setup
{
    private const string RuntimeInstaller = "MicrosoftEdgeWebView2RuntimeInstallerX64.exe";
    private const string SettingsKey = @"Software\NavStore\Desktop";
    private static readonly string LocalData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);

    [STAThread]
    private static int Main(string[] args)
    {
        bool quiet = args.Length == 2 && args[0] == "--install-dir" && Path.IsPathRooted(args[1]);
        if (!quiet && args.Length != 0) return 2;
        try
        {
            if (quiet)
            {
                InstallAt(NormalizeLocation(args[1]), false);
                return 0;
            }

            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            using (var dialog = new LocationDialog(PreviousLocation(), location => InstallAt(location, true)))
            {
                if (dialog.ShowDialog() != DialogResult.OK) return 0;
                if (MessageBox.Show("安装完成。现在打开 NavStore？", "NavStore",
                        MessageBoxButtons.YesNo, MessageBoxIcon.Information) == DialogResult.Yes)
                    Process.Start(Path.Combine(dialog.LocationPath, "NavStore.exe"));
            }
            return 0;
        }
        catch (Exception error)
        {
            if (!quiet) MessageBox.Show(error.Message, "安装失败", MessageBoxButtons.OK, MessageBoxIcon.Error);
            try { Console.Error.WriteLine(error.Message); } catch (IOException) { }
            return 1;
        }
    }

    private static void InstallAt(string location, bool register)
    {
        using (var instance = new Mutex(false, @"Local\NavStore.Desktop"))
        {
            bool acquired;
            try { acquired = instance.WaitOne(0); }
            catch (AbandonedMutexException) { acquired = true; }
            if (!acquired) throw new InvalidOperationException("请先退出 NavStore，再运行安装程序。");
            try
            {
                Install(location);
                if (register)
                {
                    CreateShortcut(location);
                    using (var key = Registry.CurrentUser.CreateSubKey(SettingsKey))
                        key.SetValue("InstallLocation", location);
                }
            }
            finally { instance.ReleaseMutex(); }
        }
    }

    private static string PreviousLocation()
    {
        using (var key = Registry.CurrentUser.OpenSubKey(SettingsKey))
        {
            string path = key == null ? null : key.GetValue("InstallLocation") as string;
            if (!string.IsNullOrEmpty(path) && Directory.Exists(path) && IsInstalled(path))
                return path;
        }
        return Path.Combine(LocalData, "Programs", "NavStore");
    }

    private static string NormalizeLocation(string input)
    {
        string path = Environment.ExpandEnvironmentVariables(input.Trim().Trim('"')).Replace('/', '\\');
        if (path.Length < 4 || !char.IsLetter(path[0]) || path[1] != ':' || path[2] != '\\'
                || path.IndexOf(':', 2) >= 0)
            throw new ArgumentException("请输入本地磁盘上的完整安装目录，例如 D:\\Apps\\NavStore。");
        path = Path.GetFullPath(path).TrimEnd('\\');
        if (path.Length <= 2)
            throw new ArgumentException("请选择磁盘中的文件夹。");
        if (Array.Exists(path.Split('\\'), part => part.EndsWith(".") || part.EndsWith(" ")))
            throw new ArgumentException("目录名称不能以句点或空格结尾。");
        string profile = Path.Combine(LocalData, "NavStore");
        if (path.Equals(profile, StringComparison.OrdinalIgnoreCase)
                || profile.StartsWith(path + "\\", StringComparison.OrdinalIgnoreCase)
                || path.StartsWith(profile + "\\", StringComparison.OrdinalIgnoreCase))
            throw new ArgumentException("安装目录必须与 NavStore 用户数据目录分开。");
        for (var folder = new DirectoryInfo(path); folder != null; folder = folder.Parent)
            if (folder.Exists && (folder.Attributes & FileAttributes.ReparsePoint) != 0)
                throw new ArgumentException("请选择实体目录，避免通过链接或联接指向其他位置。");
        if (File.Exists(path))
            throw new IOException("选择的位置是文件。请选择一个文件夹。");
        if (Directory.Exists(path) && !IsInstalled(path) && HasEntries(path))
            throw new IOException("该文件夹已包含其他内容。请选择空目录或现有的 NavStore 安装目录。");
        return path;
    }

    private static bool HasEntries(string path)
    {
        using (var entries = Directory.EnumerateFileSystemEntries(path).GetEnumerator())
            return entries.MoveNext();
    }

    private static void Install(string location)
    {
        location = NormalizeLocation(location);
        string previous = location + ".previous";
        if (Directory.Exists(previous) && !Directory.Exists(location) && IsInstalled(previous))
            Directory.Move(previous, location);
        if (Directory.Exists(previous))
            throw new IOException("检测到上一版本保留在 " + previous + "。请先移走该备份。");

        string stage = location + ".staging-" + Guid.NewGuid().ToString("N");
        try { Directory.CreateDirectory(stage); }
        catch (UnauthorizedAccessException error)
        {
            string parent = Path.GetDirectoryName(location);
            throw new IOException("安装程序无法在 " + parent +
                " 创建临时文件夹。请改选一个你有写入权限的文件夹，再点“安装”。", error);
        }
        bool replaced = false;
        try
        {
            using (var payload = Assembly.GetExecutingAssembly().GetManifestResourceStream("Payload"))
            using (var zip = new ZipArchive(payload, ZipArchiveMode.Read))
                zip.ExtractToDirectory(stage);
            EnsureRuntime(stage);
            File.Delete(Path.Combine(stage, RuntimeInstaller));
            File.WriteAllText(Path.Combine(stage, ".navstore-installed"), "NavStore");
            if (Directory.Exists(location))
            {
                if (IsInstalled(location))
                {
                    Directory.Move(location, previous);
                    replaced = true;
                }
                else
                    Directory.Delete(location);  // Only an empty folder may be replaced.
            }
            try { Directory.Move(stage, location); }
            catch
            {
                if (replaced) Directory.Move(previous, location);
                throw;
            }
            if (replaced) Clean(previous);
        }
        finally { Clean(stage); }
    }

    private static void Clean(string folder)
    {
        if (!Directory.Exists(folder)) return;
        try { Directory.Delete(folder, true); }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }

    private static bool IsInstalled(string folder)
    {
        string marker = Path.Combine(folder, ".navstore-installed");
        return (File.GetAttributes(folder) & FileAttributes.ReparsePoint) == 0
            && File.Exists(marker) && File.ReadAllText(marker) == "NavStore";
    }

    private static void EnsureRuntime(string stage)
    {
        if (HasRuntime()) return;
        string installer = Path.Combine(stage, RuntimeInstaller);
        if (!File.Exists(installer))
            throw new InvalidOperationException("未检测到 WebView2。请先安装 Microsoft 官方 x64 离线运行时，再运行 NavStore 安装程序。");
        using (var runtime = Process.Start(new ProcessStartInfo(installer, "/silent /install") { UseShellExecute = false }))
        {
            runtime.WaitForExit();
            if (!HasRuntime())
                throw new InvalidOperationException("WebView2 安装失败，退出码 " + runtime.ExitCode);
        }
    }

    private static bool HasRuntime()
    {
        const string key = @"SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}";
        using (var machine = RegistryKey.OpenBaseKey(RegistryHive.LocalMachine, RegistryView.Registry32))
        using (var runtime = machine.OpenSubKey(key))
        using (var current = Registry.CurrentUser.OpenSubKey(key))
            return HasVersion(runtime) || HasVersion(current);
    }

    private static bool HasVersion(RegistryKey key)
    {
        Version version;
        return key != null && Version.TryParse(key.GetValue("pv") as string, out version)
            && version > new Version(0, 0, 0, 0);
    }

    private static void CreateShortcut(string location)
    {
        string menu = Environment.GetFolderPath(Environment.SpecialFolder.Programs);
        Directory.CreateDirectory(menu);
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        dynamic link = shell.CreateShortcut(Path.Combine(menu, "NavStore.lnk"));
        link.TargetPath = Path.Combine(location, "NavStore.exe");
        link.WorkingDirectory = location;
        link.Description = "NavStore 地图数据工作台";
        link.Save();
    }

    private sealed class LocationDialog : Form
    {
        private readonly TextBox path = new TextBox { Anchor = AnchorStyles.Left | AnchorStyles.Right };
        internal string LocationPath { get; private set; }

        internal LocationDialog(string initial, Action<string> apply)
        {
            Text = "NavStore 安装";
            ClientSize = new Size(590, 182);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            StartPosition = FormStartPosition.CenterScreen;
            MaximizeBox = MinimizeBox = false;
            Font = SystemFonts.MessageBoxFont;
            var title = new Label { Text = "安装目录", AutoSize = true, Location = new Point(16, 16) };
            title.TabIndex = 0;
            path.SetBounds(16, 42, 464, 26);
            path.Text = initial;
            var browse = new Button { Text = "浏览…", Bounds = new Rectangle(492, 39, 82, 28) };
            const string prompt = "可直接输入完整路径，例如 D:\\Apps\\NavStore。";
            var hint = new Label { Text = prompt, Bounds = new Rectangle(16, 78, 558, 55) };
            var install = new Button { Text = "安装", Bounds = new Rectangle(400, 136, 82, 30) };
            var cancel = new Button { Text = "取消", Bounds = new Rectangle(492, 136, 82, 30),
                DialogResult = DialogResult.Cancel };
            Control[] controls = { title, path, browse, hint, install, cancel };
            for (int index = 0; index < controls.Length; index++) controls[index].TabIndex = index;
            Controls.AddRange(controls);
            AcceptButton = install;
            CancelButton = cancel;
            browse.Click += delegate { Browse(); };
            path.TextChanged += delegate { hint.ForeColor = SystemColors.ControlText; hint.Text = prompt; };
            install.Click += delegate
            {
                try
                {
                    string location = NormalizeLocation(path.Text);
                    UseWaitCursor = true;
                    hint.Text = "正在安装…";
                    hint.Refresh();
                    apply(location);
                    LocationPath = location;
                    DialogResult = DialogResult.OK;
                }
                catch (Exception error)
                {
                    hint.ForeColor = Color.Firebrick;
                    hint.Text = error.Message;
                    hint.AccessibleDescription = error.Message;
                    path.Focus();
                }
                finally { UseWaitCursor = false; }
            };
        }

        private void Browse()
        {
            using (var dialog = new FolderBrowserDialog { Description = "请选择安装位置", ShowNewFolderButton = true })
            {
                if (Directory.Exists(path.Text)) dialog.SelectedPath = path.Text;
                if (dialog.ShowDialog(this) != DialogResult.OK) return;
                string chosen = dialog.SelectedPath;
                path.Text = Path.GetFileName(chosen).Equals("NavStore", StringComparison.OrdinalIgnoreCase) ||
                    IsInstalled(chosen) ? chosen : Path.Combine(chosen, "NavStore");
            }
        }
    }
}
