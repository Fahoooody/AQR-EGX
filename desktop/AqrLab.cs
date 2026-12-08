// AQR Lab: the app's own Windows window (WinForms + WebView2) around the local interface on 127.0.0.1.
//
// * It starts the interface through scripts\egx_app.ps1 (the existing launcher: Python choice, own-code guard and the
//   "reuse only the same home and folders" rule), hidden and with input redirected so the launcher never waits for Enter.
// * It reuses an interface the launcher accepts, and stops on close only an interface it started itself.
// * Collection is not part of this program: the collector is its own scheduled Windows task and runs without this window.
// * Launch settings: <settings>\launch.env (default %LOCALAPPDATA%\AQR Lab), written by the installer on first install only.
//   The WebView2 profile (theme choice, layout cache) lives in <settings>\webview2, outside the versioned code folders.
//
// Build: scripts\build_desktop_installer.ps1 (csc.exe of .NET Framework 4.8 with the WebView2 SDK's WinForms and Core DLLs).
// Arguments: [--settings <folder>]
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net.Http;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

[assembly: System.Reflection.AssemblyTitle("AQR Lab")]
[assembly: System.Reflection.AssemblyProduct("AQR Lab (private, local only)")]

static class Program
{
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr h, int cmd);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr ctx);
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();

    [STAThread]
    static int Main(string[] args)
    {
        string settings = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "AQR Lab");
        for (int i = 0; i < args.Length; i++)
            if (args[i] == "--settings" && i + 1 < args.Length) settings = Path.GetFullPath(args[++i]);

        // one window per settings folder: a second click brings the open window forward instead of starting another
        string key = "Local\\AQRLab.Window." + ((uint)settings.ToLowerInvariant().GetHashCode()).ToString("x8");
        bool first;
        using (var mutex = new Mutex(true, key, out first))
        {
            if (!first) { Focus(); return 0; }
            // without this Windows draws the window at 100% and stretches it on a scaled display, which looks blurry
            try { if (!SetProcessDpiAwarenessContext(new IntPtr(-4))) SetProcessDPIAware(); }   // -4: per-monitor v2
            catch (EntryPointNotFoundException) { SetProcessDPIAware(); }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            var form = new MainForm(settings);
            Application.Run(form);
            return form.ExitCode;
        }
    }

    static void Focus()
    {
        var me = Process.GetCurrentProcess();
        foreach (var p in Process.GetProcessesByName(me.ProcessName))
        {
            if (p.Id == me.Id || p.MainWindowHandle == IntPtr.Zero) continue;
            if (IsIconic(p.MainWindowHandle)) ShowWindow(p.MainWindowHandle, 9);   // SW_RESTORE
            SetForegroundWindow(p.MainWindowHandle);
            return;
        }
    }
}

sealed class MainForm : Form
{
    static readonly HttpClient SessionClient = new HttpClient(new HttpClientHandler { UseProxy = false, AllowAutoRedirect = false })
    {
        Timeout = TimeSpan.FromMilliseconds(1500),
        MaxResponseContentBufferSize = 65536
    };

    sealed class Interface
    {
        public string Mode;
        public int Port;
        public string Url { get { return "http://127.0.0.1:" + Port + "/"; } }
        public Process Launcher;
        public string Instance;
        public readonly StringBuilder Output = new StringBuilder();
    }

    readonly string settingsDir;
    readonly string appRoot = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
    readonly WebView2 view = new WebView2();
    readonly Label status = new Label();
    readonly Interface real = new Interface { Mode = "real" };
    readonly Interface demo = new Interface { Mode = "demo" };
    Dictionary<string, string> config;
    Interface active;
    Interface pending;
    ulong? pendingNavigation;
    bool closing;
    bool switching;
    string logPath;
    public int ExitCode;

    public MainForm(string settings)
    {
        settingsDir = settings;
        Text = "AQR Lab";
        var area = Screen.PrimaryScreen.WorkingArea;
        Width = area.Width * 9 / 10; Height = area.Height * 9 / 10;
        StartPosition = FormStartPosition.CenterScreen;
        try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }
        status.Dock = DockStyle.Fill;
        status.TextAlign = ContentAlignment.MiddleCenter;
        status.Font = new Font("Segoe UI", 12f);
        status.Text = "Starting AQR Lab on this PC…";
        view.Dock = DockStyle.Fill;
        view.Visible = false;
        Controls.Add(view);
        Controls.Add(status);
        Shown += async (s, e) => await StartAsync();
        FormClosing += (s, e) => { closing = true; StopOwnInterface(demo); StopOwnInterface(real); };
    }

    void Log(string line)
    {
        try
        {
            if (logPath == null)
            {
                string dir = Path.Combine(settingsDir, "logs");
                Directory.CreateDirectory(dir);
                logPath = Path.Combine(dir, "window-" + DateTime.Now.ToString("yyyyMMdd") + ".log");
            }
            File.AppendAllText(logPath, DateTime.Now.ToString("yyyy-MM-ddTHH:mm:ss.fffzzz") + " " + line + Environment.NewLine, Encoding.UTF8);
        }
        catch { }
    }

    static Dictionary<string, string> ReadSettings(string file)
    {
        var d = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        foreach (string raw in File.ReadAllLines(file, Encoding.UTF8))
        {
            string line = raw.Trim();
            if (line.Length == 0 || line.StartsWith("#")) continue;
            int eq = line.IndexOf('=');
            if (eq > 0) d[line.Substring(0, eq).Trim()] = line.Substring(eq + 1).Trim();
        }
        return d;
    }

    static string Quote(string value)
    {
        if (value.IndexOf('"') >= 0) throw new InvalidOperationException("A configured folder contains a double quote.");
        return "\"" + value.TrimEnd('\\') + "\"";
    }

    static bool IsOn(Interface server, string uri)
    {
        return server != null && uri != null && uri.StartsWith(server.Url, StringComparison.OrdinalIgnoreCase);
    }

    void OpenBrowserLink(string uri)
    {
        Uri link;
        if (Uri.TryCreate(uri, UriKind.Absolute, out link) &&
            (link.Scheme == Uri.UriSchemeHttp || link.Scheme == Uri.UriSchemeHttps) &&
            !IsOn(real, uri) && !IsOn(demo, uri))
            Process.Start(new ProcessStartInfo(uri) { UseShellExecute = true });
    }

    async Task StartAsync()
    {
        string file = Path.Combine(settingsDir, "launch.env");
        Log("start " + Application.ExecutablePath + " settings " + settingsDir);
        try
        {
            config = ReadSettings(file);
            int port;
            string value;
            if (!config.TryGetValue("PORT", out value) || !int.TryParse(value, out port) || port < 1024 || port > 65535)
                throw new InvalidOperationException("launch.env must set PORT (1024–65535): " + file);
            real.Port = port;
            demo.Port = port == 65535 ? port - 1 : port + 1;
            if (config.TryGetValue("DEMO_PORT", out value) &&
                (!int.TryParse(value, out demo.Port) || demo.Port < 1024 || demo.Port > 65535 || demo.Port == real.Port))
                throw new InvalidOperationException("DEMO_PORT must be a valid port different from PORT.");
            if (!config.TryGetValue("MODE", out value))
                throw new InvalidOperationException("Set MODE to real or demo in launch.env.");
            if (String.Equals(value, real.Mode, StringComparison.OrdinalIgnoreCase)) active = real;
            else if (String.Equals(value, demo.Mode, StringComparison.OrdinalIgnoreCase)) active = demo;
            else throw new InvalidOperationException("MODE in launch.env must be real or demo.");
            await StartInterfaceAsync(active);
            if (closing) return;

            view.CreationProperties = new CoreWebView2CreationProperties { UserDataFolder = Path.Combine(settingsDir, "webview2") };
            await view.EnsureCoreWebView2Async(null);
            if (closing) return;
            var core = view.CoreWebView2;
            core.Settings.IsStatusBarEnabled = false;
            core.NavigationCompleted += (s, e) => CompleteNavigation(core, e);
            core.DocumentTitleChanged += (s, e) => Text = string.IsNullOrEmpty(core.DocumentTitle) ? "AQR Lab" : "AQR Lab: " + core.DocumentTitle;
            core.NewWindowRequested += (s, e) =>
            {
                e.Handled = true;
                if (IsOn(active, e.Uri)) core.Navigate(e.Uri);
                else OpenBrowserLink(e.Uri);
            };
            core.NavigationStarting += (s, e) =>
            {
                if (pending != null)
                {
                    if (!pendingNavigation.HasValue && IsOn(pending, e.Uri))
                        pendingNavigation = e.NavigationId;
                    e.Cancel = pendingNavigation != e.NavigationId || !IsOn(pending, e.Uri);
                    return;
                }
                if (IsOn(active, e.Uri) || e.Uri == "about:blank" ||
                    e.Uri.StartsWith("blob:" + active.Url, StringComparison.OrdinalIgnoreCase)) return;
                e.Cancel = true;
                OpenBrowserLink(e.Uri);
            };
            core.WebMessageReceived += async (s, e) => await SwitchModeAsync(core, e);
            await core.AddScriptToExecuteOnDocumentCreatedAsync(
                "if (window === window.top && (location.origin === '" + real.Url.TrimEnd('/') +
                "' || location.origin === '" + demo.Url.TrimEnd('/') + "')) window.aqrDesktopModeSwitch = true;");
            if (closing) return;
            status.Visible = false;
            view.Visible = true;
            core.Navigate(active.Url);
        }
        catch (Exception ex)
        {
            if (!closing) Fail("AQR Lab could not start:\n\n" + ex.Message);
        }
    }

    async Task SwitchModeAsync(CoreWebView2 core, CoreWebView2WebMessageReceivedEventArgs args)
    {
        if (closing || switching || !IsOn(active, args.Source) || !IsOn(active, core.Source)) return;
        string command;
        try { command = args.TryGetWebMessageAsString(); }
        catch (ArgumentException) { return; }
        var destination = command == "aqr-mode:real" ? real : command == "aqr-mode:demo" ? demo : null;
        if (destination == null || destination == active) return;
        switching = true;
        try
        {
            await StartInterfaceAsync(destination);
            if (closing) return;
            pending = destination;
            core.Navigate(destination.Url);
        }
        catch (Exception ex)
        {
            pending = null;
            pendingNavigation = null;
            switching = false;
            if (closing) return;
            Log("mode switch to " + destination.Mode + " failed: " + ex.Message);
            core.PostWebMessageAsString("aqr-mode-switch-failed");
        }
    }

    void CompleteNavigation(CoreWebView2 core, CoreWebView2NavigationCompletedEventArgs args)
    {
        Log("navigation " + core.Source + " success=" + args.IsSuccess + " status=" + args.HttpStatusCode);
        if (closing || pending == null || pendingNavigation != args.NavigationId) return;
        bool ready = args.IsSuccess && args.HttpStatusCode < 400 && IsOn(pending, core.Source);
        if (ready) active = pending;
        pending = null;
        pendingNavigation = null;
        switching = false;
        if (!ready) core.Navigate(active.Url);
    }

    async Task StartInterfaceAsync(Interface server)
    {
        if (server.Instance != null && await Answers(server, server.Instance)) return;
        if (closing) return;
        StopOwnInterface(server);
        lock (server.Output) server.Output.Clear();

        var a = new StringBuilder("-NoProfile -NonInteractive -ExecutionPolicy Bypass -File ");
        a.Append(Quote(Path.Combine(appRoot, "scripts", "egx_app.ps1")))
            .Append(" -NoBrowser -Port ").Append(server.Port).Append(" -Mode ").Append(server.Mode);
        string demoHome = Path.Combine(settingsDir, "demo");
        if (server == demo)
        {
            a.Append(" -HomeDir ").Append(Quote(demoHome));
        }
        else
        {
            string value;
            if (!config.TryGetValue("HOME_DIR", out value) || String.IsNullOrWhiteSpace(value))
                throw new InvalidOperationException("Set HOME_DIR in launch.env to open Real mode.");
            string[,] paths = { { "HOME_DIR", "-HomeDir" }, { "STAGING_HOME", "-StagingHome" },
                                { "BRIDGE_HOME", "-BridgeHome" }, { "COLLECTOR_ROOT", "-CollectorRoot" }, { "MARKET_HOME", "-MarketHome" },
                                { "MACRO_HOME", "-MacroHome" }, { "DISCLOSURE_HOME", "-DisclosureHome" }, { "ENRICHMENT_HOME", "-EnrichmentHome" } };
            for (int i = 0; i < paths.GetLength(0); i++)
                if (config.TryGetValue(paths[i, 0], out value) && !String.IsNullOrWhiteSpace(value))
                    a.Append(' ').Append(paths[i, 1]).Append(' ').Append(Quote(value));
        }
        var psi = new ProcessStartInfo("powershell.exe", a.ToString())
        {
            UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = appRoot,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
        };
        string launchId = Guid.NewGuid().ToString("N");
        psi.EnvironmentVariables["AQR_DESKTOP_LAUNCH_ID"] = launchId;
        psi.EnvironmentVariables.Remove("AQR_DESKTOP_DEMO_HOME");
        if (server == demo)
        {
            psi.EnvironmentVariables["AQR_DESKTOP_DEMO_HOME"] = demoHome;
            var toRemove = new List<string>();
            foreach (string key in psi.EnvironmentVariables.Keys)
            {
                if (key != null && key.StartsWith("EGXLAB_", StringComparison.OrdinalIgnoreCase))
                    toRemove.Add(key);
            }
            foreach (string key in toRemove)
                psi.EnvironmentVariables.Remove(key);
            psi.EnvironmentVariables["EGXLAB_CONFIG"] = Path.Combine(demoHome, "desktop-demo.toml");
        }
        Log("launching " + server.Mode + " at " + server.Url);
        Process p = server.Launcher = Process.Start(psi);
        try
        {
            p.OutputDataReceived += (s, e) => { if (e.Data != null) lock (server.Output) server.Output.AppendLine(e.Data); };
            p.ErrorDataReceived += (s, e) => { if (e.Data != null) lock (server.Output) server.Output.AppendLine(e.Data); };
            p.BeginOutputReadLine(); p.BeginErrorReadLine();
            p.StandardInput.Close();

            var deadline = DateTime.UtcNow.AddSeconds(120);
            while (!closing && DateTime.UtcNow < deadline)
            {
                if (p.HasExited)
                {
                    p.WaitForExit();
                    string receipt = ReusedInstance(server);
                    if (p.ExitCode == 0 && receipt != null && await Answers(server, receipt))
                    {
                        server.Instance = receipt;
                        server.Launcher = null;
                        p.Dispose();
                        Log("reused " + server.Mode + " at " + server.Url);
                        return;
                    }
                    if (closing) return;
                    throw new InvalidOperationException("Could not start " + server.Mode + " mode on " + server.Url + ":\n\n" + Tail(server));
                }
                if (await Answers(server, launchId))
                {
                    server.Instance = launchId;
                    Log("started " + server.Mode + " at " + server.Url);
                    return;
                }
                if (!closing) await Task.Delay(500);
            }
            if (!closing) throw new TimeoutException("Could not confirm " + server.Mode + " mode at " + server.Url + ":\n\n" + Tail(server));
        }
        catch
        {
            StopOwnInterface(server);
            throw;
        }
    }

    static string ReusedInstance(Interface server)
    {
        const string prefix = "AQR_DESKTOP_REUSE=";
        lock (server.Output)
        {
            foreach (string line in server.Output.ToString().Split('\n'))
            {
                string trimmed = line.Trim();
                Guid parsed;
                if (trimmed.StartsWith(prefix, StringComparison.Ordinal) &&
                    Guid.TryParseExact(trimmed.Substring(prefix.Length), "N", out parsed))
                    return parsed.ToString("N");
            }
        }
        return null;
    }

    static async Task<bool> Answers(Interface server, string instance)
    {
        try
        {
            using (var response = await SessionClient.GetAsync(server.Url + "api/v1/session"))
            {
                if (!response.IsSuccessStatusCode) return false;
                string json = await response.Content.ReadAsStringAsync();
                var envelope = new JavaScriptSerializer().DeserializeObject(json) as Dictionary<string, object>;
                object value;
                if (envelope == null || !envelope.TryGetValue("data", out value)) return false;
                var data = value as Dictionary<string, object>;
                return data != null && data.TryGetValue("instance_id", out value) && instance == value as string
                    && data.TryGetValue("mode", out value) && server.Mode == value as string;
            }
        }
        catch { return false; }
    }

    static string Tail(Interface server)
    {
        lock (server.Output)
        {
            string all = server.Output.ToString().Trim();
            return all.Length > 3000 ? "…" + all.Substring(all.Length - 3000) : (all.Length == 0 ? "(no output)" : all);
        }
    }

    void Fail(string message)
    {
        Log("error " + message);
        ExitCode = 1;
        MessageBox.Show(this, message, "AQR Lab", MessageBoxButtons.OK, MessageBoxIcon.Warning);
        Close();
    }

    void StopOwnInterface(Interface server)
    {
        var p = server.Launcher;
        server.Launcher = null;
        server.Instance = null;
        if (p == null) return;
        try
        {
            if (!p.HasExited)
            {
                using (var k = Process.Start(new ProcessStartInfo("taskkill.exe", "/PID " + p.Id + " /T /F")
                    { UseShellExecute = false, CreateNoWindow = true }))
                    k.WaitForExit(10000);
            }
            Log("stopped " + server.Mode + " launcher owned by this window (pid " + p.Id + ")");
        }
        catch (Exception ex) { Log("stop failed: " + ex.Message); }
        finally { p.Dispose(); }
    }
}
