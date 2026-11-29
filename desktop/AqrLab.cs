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

    readonly string settingsDir;
    readonly string appRoot = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
    readonly WebView2 view = new WebView2();
    readonly Label status = new Label();
    readonly StringBuilder launcherOut = new StringBuilder();
    Process launcher;          // this window’s launcher process, tracked from start
    bool closing;
    string logPath;
    public int ExitCode;

    public MainForm(string settings)
    {
        settingsDir = settings;
        Text = "AQR Lab";
        var area = Screen.PrimaryScreen.WorkingArea;      // physical pixels now: size from the screen, not a fixed count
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
        FormClosing += (s, e) => { closing = true; StopOwnInterface(); };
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

    Dictionary<string, string> ReadSettings(string file)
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

    static string Quote(string v) { return "\"" + v.TrimEnd('\\') + "\""; }

    async Task StartAsync()
    {
        string file = Path.Combine(settingsDir, "launch.env");
        Log("start " + Application.ExecutablePath + " settings " + settingsDir);
        Dictionary<string, string> cfg;
        try { cfg = ReadSettings(file); }
        catch (Exception ex) { Fail("AQR Lab could not read its launch settings (" + file + "): " + ex.Message); return; }

        int port;
        if (!cfg.ContainsKey("PORT") || !int.TryParse(cfg["PORT"], out port) || port < 1024 || port > 65535)
        { Fail("launch.env must set PORT (1024-65535): " + file); return; }

        var a = new StringBuilder("-NoProfile -NonInteractive -ExecutionPolicy Bypass -File ");
        a.Append(Quote(Path.Combine(appRoot, "scripts", "egx_app.ps1"))).Append(" -NoBrowser -Port ").Append(port);
        string[,] map = { { "MODE", "-Mode" }, { "HOME_DIR", "-HomeDir" }, { "STAGING_HOME", "-StagingHome" },
                          { "BRIDGE_HOME", "-BridgeHome" }, { "COLLECTOR_ROOT", "-CollectorRoot" }, { "MARKET_HOME", "-MarketHome" },
                          { "MACRO_HOME", "-MacroHome" }, { "DISCLOSURE_HOME", "-DisclosureHome" }, { "ENRICHMENT_HOME", "-EnrichmentHome" } };
        for (int i = 0; i < map.GetLength(0); i++)
        {
            string v;
            if (!cfg.TryGetValue(map[i, 0], out v) || v.Length == 0) continue;
            if (v.IndexOf('"') >= 0) { Fail(map[i, 0] + " in launch.env must not contain a double quote."); return; }
            a.Append(' ').Append(map[i, 1]).Append(' ').Append(map[i, 0] == "MODE" ? v : Quote(v));
        }
        Log("launcher " + a);

        var psi = new ProcessStartInfo("powershell.exe", a.ToString())
        {
            UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = appRoot,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
        };
        string launchId = Guid.NewGuid().ToString("N");
        psi.EnvironmentVariables["AQR_DESKTOP_LAUNCH_ID"] = launchId;
        Process p;
        try { launcher = p = Process.Start(psi); }
        catch (Exception ex) { Fail("Windows PowerShell could not be started: " + ex.Message); return; }
        p.OutputDataReceived += (s, e) => { if (e.Data != null) lock (launcherOut) launcherOut.AppendLine(e.Data); };
        p.ErrorDataReceived += (s, e) => { if (e.Data != null) lock (launcherOut) launcherOut.AppendLine(e.Data); };
        p.BeginOutputReadLine(); p.BeginErrorReadLine();
        p.StandardInput.Close();      // input redirected and closed: the launcher never waits for Enter

        string url = "http://127.0.0.1:" + port + "/";
        var deadline = DateTime.UtcNow.AddSeconds(120);
        bool ready = false;
        while (!closing && DateTime.UtcNow < deadline)
        {
            if (p.HasExited)
            {
                p.WaitForExit();  // drain redirected output before looking for the reuse receipt
                string receipt = ReusedInstance();
                if (p.ExitCode == 0 && receipt != null && await Answers(port, receipt))
                {
                    launcher = null;
                    ready = true;
                    break;
                }
                if (closing) return;
                Fail("AQR Lab could not confirm the server (launcher exit code " + p.ExitCode + "):\n\n" + Tail());
                return;
            }
            if (await Answers(port, launchId)) { ready = true; break; }
            if (!closing) await Task.Delay(500);
        }
        if (closing) return;
        lock (launcherOut) Log("launcher output:\n" + launcherOut);
        if (!ready) { Fail("AQR Lab could not confirm its server on " + url + " within 120 seconds:\n\n" + Tail()); return; }
        Log((launcher != null ? "started " : "reused ") + url);

        try
        {
            view.CreationProperties = new CoreWebView2CreationProperties { UserDataFolder = Path.Combine(settingsDir, "webview2") };
            await view.EnsureCoreWebView2Async(null);
        }
        catch (Exception ex)
        {
            if (closing) return;
            Fail("The WebView2 Runtime could not be started: " + ex.Message +
                 "\n\nInstall the Evergreen WebView2 Runtime from Microsoft, or open " + url + " in a browser.");
            return;
        }
        if (closing) return;
        var core = view.CoreWebView2;
        core.Settings.IsStatusBarEnabled = false;
        core.NavigationCompleted += (s, e) => Log("navigation " + core.Source + " success=" + e.IsSuccess + " status=" + e.HttpStatusCode);
        core.DocumentTitleChanged += (s, e) => Text = string.IsNullOrEmpty(core.DocumentTitle) ? "AQR Lab" : "AQR Lab: " + core.DocumentTitle;
        core.NewWindowRequested += (s, e) =>
        {
            // same interface: stay in this window; anything else (a source link) opens in the default browser
            e.Handled = true;
            if (e.Uri.StartsWith(url, StringComparison.OrdinalIgnoreCase)) core.Navigate(e.Uri);
            else if (e.Uri.StartsWith("http://", StringComparison.OrdinalIgnoreCase) || e.Uri.StartsWith("https://", StringComparison.OrdinalIgnoreCase))
                Process.Start(new ProcessStartInfo(e.Uri) { UseShellExecute = true });
        };
        core.NavigationStarting += (s, e) =>
        {
            // only this interface may load in the window; web links open in the default browser
            if (e.Uri.StartsWith(url, StringComparison.OrdinalIgnoreCase) || e.Uri == "about:blank"
                || e.Uri.StartsWith("blob:" + url, StringComparison.OrdinalIgnoreCase)) return;   // blob: the app's own file exports
            e.Cancel = true;
            if (e.Uri.StartsWith("http://", StringComparison.OrdinalIgnoreCase) || e.Uri.StartsWith("https://", StringComparison.OrdinalIgnoreCase))
                Process.Start(new ProcessStartInfo(e.Uri) { UseShellExecute = true });
        };
        status.Visible = false;
        view.Visible = true;
        core.Navigate(url);
    }

    string ReusedInstance()
    {
        const string prefix = "AQR_DESKTOP_REUSE=";
        lock (launcherOut)
        {
            foreach (string line in launcherOut.ToString().Split('\n'))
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

    static async Task<bool> Answers(int port, string instance)
    {
        try
        {
            using (var response = await SessionClient.GetAsync("http://127.0.0.1:" + port + "/api/v1/session"))
            {
                if (!response.IsSuccessStatusCode) return false;
                string json = await response.Content.ReadAsStringAsync();
                var envelope = new JavaScriptSerializer().DeserializeObject(json) as Dictionary<string, object>;
                object value;
                if (envelope == null || !envelope.TryGetValue("data", out value)) return false;
                var data = value as Dictionary<string, object>;
                return data != null && data.TryGetValue("instance_id", out value) && instance == value as string;
            }
        }
        catch { return false; }
    }

    string Tail()
    {
        string all;
        lock (launcherOut) all = launcherOut.ToString().Trim();
        return all.Length > 3000 ? "…" + all.Substring(all.Length - 3000) : (all.Length == 0 ? "(no output)" : all);
    }

    void Fail(string message)
    {
        Log("error " + message);
        ExitCode = 1;
        status.Text = "AQR Lab could not start. Details were shown and saved in " + (logPath ?? settingsDir);
        MessageBox.Show(this, message, "AQR Lab", MessageBoxButtons.OK, MessageBoxIcon.Warning);
        Close();
    }

    void StopOwnInterface()
    {
        if (launcher == null) return;
        try
        {
            if (!launcher.HasExited)
            {
                // the launcher and the Python interface it started, and nothing else
                var k = Process.Start(new ProcessStartInfo("taskkill.exe", "/PID " + launcher.Id + " /T /F") { UseShellExecute = false, CreateNoWindow = true });
                k.WaitForExit(10000);
            }
            Log("stopped the interface this window started (launcher pid " + launcher.Id + ")");
        }
        catch (Exception ex) { Log("stop failed: " + ex.Message); }
        launcher = null;
    }
}
