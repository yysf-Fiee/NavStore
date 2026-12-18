using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal static class DesktopProgram
{
    internal const string InstanceName = @"Local\NavStore.Desktop";
    internal static readonly string Home = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "NavStore");

    [STAThread]
    private static void Main()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        using (var instance = new Mutex(false, InstanceName))
        {
            bool acquired;
            try { acquired = instance.WaitOne(0); }
            catch (AbandonedMutexException) { acquired = true; }
            if (!acquired)
            {
                MessageBox.Show("请先关闭正在运行的 NavStore 或安装程序。", "NavStore");
                return;
            }
            try { Application.Run(new DesktopWindow(AppDomain.CurrentDomain.BaseDirectory, Home)); }
            finally { instance.ReleaseMutex(); }
        }
    }
}

internal sealed class DesktopWindow : Form
{
    private readonly string program;
    private readonly string profile;
    private readonly WebView2 browser = new WebView2 { Dock = DockStyle.Fill, Visible = false };
    private readonly Label status = new Label { Dock = DockStyle.Fill, TextAlign = ContentAlignment.MiddleCenter,
        Text = "正在启动 NavStore…", Font = new Font("Microsoft YaHei", 12) };
    private Process service;
    private bool closing;

    internal DesktopWindow(string program, string profile)
    {
        this.program = program;
        this.profile = profile;
        Text = "NavStore 湖北省地图数据工作台";
        Icon = Icon.ExtractAssociatedIcon(Path.Combine(program, "NavStore.exe"));
        AutoScaleDimensions = new SizeF(96f, 96f);
        AutoScaleMode = AutoScaleMode.Dpi;
        Size = new Size(1280, 850);
        MinimumSize = new Size(820, 550);
        StartPosition = FormStartPosition.CenterScreen;
        Controls.Add(browser);
        Controls.Add(status);
    }

    protected override void OnLoad(EventArgs args)
    {
        base.OnLoad(args);
        var area = Screen.FromHandle(Handle).WorkingArea;
        using (var graphics = CreateGraphics())
        {
            float scale = graphics.DpiX / 96f;
            MinimumSize = new Size(Math.Min(area.Width, (int)Math.Round(820 * scale)),
                                   Math.Min(area.Height, (int)Math.Round(550 * scale)));
            int width = Math.Min(area.Width, (int)Math.Round(1280 * scale));
            int height = Math.Min(area.Height, (int)Math.Round(850 * scale));
            Bounds = new Rectangle(area.Left + (area.Width - width) / 2,
                                   area.Top + (area.Height - height) / 2, width, height);
        }
    }

    protected override async void OnShown(EventArgs args)
    {
        base.OnShown(args);
        try
        {
            Directory.CreateDirectory(profile);
            CoreWebView2Environment.GetAvailableBrowserVersionString();
            var ready = await StartService();
            if (closing) return;
            var environment = await CoreWebView2Environment.CreateAsync(null, Path.Combine(profile, "WebView2"));
            if (closing) return;
            await browser.EnsureCoreWebView2Async(environment);
            if (closing) return;
            browser.CoreWebView2.Settings.AreHostObjectsAllowed = false;
            browser.CoreWebView2.Settings.IsWebMessageEnabled = false;
            browser.CoreWebView2.Settings.AreDevToolsEnabled = false;
            browser.CoreWebView2.NavigationStarting += delegate(object sender, CoreWebView2NavigationStartingEventArgs navigation)
            {
                if (!SameOrigin(ready, navigation.Uri)) navigation.Cancel = true;
            };
            browser.CoreWebView2.NewWindowRequested += delegate(object sender, CoreWebView2NewWindowRequestedEventArgs navigation)
            {
                navigation.Handled = true;
                Uri target;
                if (navigation.IsUserInitiated && Uri.TryCreate(navigation.Uri, UriKind.Absolute, out target)
                    && (target.Scheme == "https" || target.Scheme == "http") && !SameOrigin(ready, navigation.Uri))
                    Process.Start(new ProcessStartInfo(target.AbsoluteUri) { UseShellExecute = true });
            };
            browser.CoreWebView2.Navigate(ready.AbsoluteUri);
            status.Hide();
            browser.Show();
        }
        catch (Exception error)
        {
            if (closing) return;
            string details = error is WebView2RuntimeNotFoundException
                ? "请先安装 Microsoft Edge WebView2 Runtime x64，再启动 NavStore。"
                : error.Message + "\n\n日志目录\n" + profile;
            MessageBox.Show(details, "NavStore 启动失败", MessageBoxButtons.OK, MessageBoxIcon.Error);
            Close();
        }
    }

    private async Task<Uri> StartService()
    {
        string backend = Path.Combine(program, "server", "desktop_backend.py");
        string log = Path.Combine(profile, "startup.log");
        File.WriteAllText(log, "");
        var process = new Process { StartInfo = new ProcessStartInfo
        {
            FileName = Path.Combine(program, "python", "python.exe"),
            Arguments = "-X utf8 -u \"" + backend + "\" \"" + profile.TrimEnd('\\') + "\"",
            WorkingDirectory = program,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardErrorEncoding = Encoding.UTF8
        }};
        process.ErrorDataReceived += delegate(object sender, DataReceivedEventArgs data)
        {
            if (data.Data != null) File.AppendAllText(log, data.Data + Environment.NewLine, Encoding.UTF8);
        };
        process.Start();
        service = process;
        service.BeginErrorReadLine();
        var response = service.StandardOutput.ReadLineAsync();
        if (await Task.WhenAny(response, Task.Delay(TimeSpan.FromSeconds(25))) != response)
            throw new TimeoutException("本机数据服务未能及时启动。");
        Uri address;
        if (!Uri.TryCreate(await response, UriKind.Absolute, out address)
            || address.Scheme != "http" || address.Host != "127.0.0.1")
            throw new InvalidOperationException("本机数据服务启动失败。请检查 startup.log。");
        return address;
    }

    private static bool SameOrigin(Uri address, string url)
    {
        Uri target;
        return Uri.TryCreate(url, UriKind.Absolute, out target) && target.Scheme == address.Scheme
            && target.Host == address.Host && target.Port == address.Port;
    }

    protected override void OnFormClosing(FormClosingEventArgs args)
    {
        if (closing)
        {
            args.Cancel = true;
            return;
        }
        closing = true;
        browser.Dispose();
        if (service != null)
        {
            try { service.StandardInput.Close(); }
            catch (IOException) { }
            service.WaitForExit();
            service.Dispose();
        }
        base.OnFormClosing(args);
    }
}
