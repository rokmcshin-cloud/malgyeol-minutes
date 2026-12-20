// 말결 회의록 실행기: exe 하나만 두 번 누르면 되게 만든다.
// 처음 실행 때 안에 든 프로그램(파이썬·받아쓰기·AI 실행 파일)을 %LOCALAPPDATA%\MalgyeolMinutes 에 풀고,
// 내 컴퓨터 안에서만 도는 서버를 켠 뒤 브라우저로 화면을 연다. 작업 표시줄 오른쪽 아이콘으로 열기·끄기.
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Net.Sockets;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("말결 회의록")]
[assembly: AssemblyProduct("말결 회의록")]
[assembly: AssemblyDescription("녹음을 이 컴퓨터 안에서만 받아쓰고 AI로 정리하는 회의록")]
[assembly: AssemblyVersion("1.1.1.0")]
[assembly: AssemblyFileVersion("1.1.1.0")]

static class Launcher
{
    const string VER = "1.1.1";
    static string Base, AppDir, Models, Home, LogFile;
    static int Port;
    static Process Server;
    static NotifyIcon Tray;
    static Mutex One;

    [STAThread]
    static void Main()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Base = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "MalgyeolMinutes");
        Home = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), "말결 회의록");
        string exeDir = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
        string env = Environment.GetEnvironmentVariable("MALGYEOL_BASE");
        if (!string.IsNullOrEmpty(env)) { Base = env; Home = Path.Combine(env, "회의록"); }
        else if (File.Exists(Path.Combine(exeDir, "portable.txt")))
        {   // USB 등에 들고 다닐 때: exe 옆 portable.txt 가 있으면 모든 것을 exe 옆 폴더에
            Base = Path.Combine(exeDir, "말결 회의록 데이터"); Home = Path.Combine(Base, "회의록");
        }
        AppDir = Path.Combine(Base, "app-" + VER);
        Models = Path.Combine(Base, "models");
        LogFile = Path.Combine(Base, "log.txt");
        Directory.CreateDirectory(Base);

        bool fresh;
        One = new Mutex(true, "MalgyeolMinutes_single", out fresh);
        if (!fresh)
        {   // 이미 켜져 있으면 화면만 다시 연다
            int p = ReadPort();
            if (p > 0 && Healthy(p)) { OpenBrowser(p); return; }
            MessageBox.Show("말결 회의록이 켜지는 중이에요. 잠시 뒤에 다시 눌러 주세요.", "말결 회의록");
            return;
        }
        try { Run(); }
        catch (Exception e)
        {
            Log("오류: " + e);
            MessageBox.Show("말결 회의록을 열지 못했어요.\n\n" + e.Message + "\n\n기록: " + LogFile, "말결 회의록", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }

    static void Run()
    {
        Splash splash = new Splash();
        splash.Show();
        Application.DoEvents();

        if (!File.Exists(Path.Combine(AppDir, "ok.txt")))
        {
            splash.Say("처음 한 번 준비하고 있어요 (1분쯤)");
            Unpack(splash);
        }
        splash.Say("여는 중");
        Port = FreePort();
        StartServer();
        DateTime until = DateTime.Now.AddSeconds(120);
        while (!Healthy(Port))
        {
            if (Server.HasExited) throw new Exception("프로그램이 바로 꺼졌어요 (코드 " + Server.ExitCode + ")");
            if (DateTime.Now > until) throw new Exception("프로그램이 2분 안에 열리지 않았어요");
            for (int i = 0; i < 5; i++) { Application.DoEvents(); Thread.Sleep(100); }
        }
        File.WriteAllText(Path.Combine(Base, "port.txt"), Port.ToString());
        splash.Close();
        OpenBrowser(Port);
        MakeTray();
        Server.EnableRaisingEvents = true;
        Server.Exited += delegate { Tray.Visible = false; Application.Exit(); };
        Application.Run();
        if (!Server.HasExited) { try { Server.Kill(); } catch { } }
        Tray.Visible = false;
    }

    static void Unpack(Splash splash)
    {
        string tmp = AppDir + ".part";
        if (Directory.Exists(tmp)) Directory.Delete(tmp, true);
        Directory.CreateDirectory(tmp);
        using (Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream("payload.zip"))
        using (ZipArchive z = new ZipArchive(s, ZipArchiveMode.Read))
        {
            int n = 0, all = z.Entries.Count;
            foreach (ZipArchiveEntry e in z.Entries)
            {
                string dst = Path.GetFullPath(Path.Combine(tmp, e.FullName));
                if (!dst.StartsWith(tmp, StringComparison.OrdinalIgnoreCase)) continue;
                if (e.FullName.EndsWith("/")) { Directory.CreateDirectory(dst); continue; }
                Directory.CreateDirectory(Path.GetDirectoryName(dst));
                e.ExtractToFile(dst, true);
                if (++n % 40 == 0) { splash.Progress(n * 100 / all); Application.DoEvents(); }
            }
        }
        if (Directory.Exists(AppDir)) Directory.Delete(AppDir, true);
        Directory.Move(tmp, AppDir);
        File.WriteAllText(Path.Combine(AppDir, "ok.txt"), VER);
        foreach (string d in Directory.GetDirectories(Base, "app-*"))   // 예전 판은 지움 (회의 기록·모델은 따로 있어서 그대로)
            if (!d.Equals(AppDir, StringComparison.OrdinalIgnoreCase)) { try { Directory.Delete(d, true); } catch { } }
    }

    static void StartServer()
    {
        ProcessStartInfo si = new ProcessStartInfo();
        si.FileName = Path.Combine(AppDir, "python", "python.exe");
        si.Arguments = "-X utf8 \"" + Path.Combine(AppDir, "app", "server.py") + "\" --port " + Port + " --no-browser --auto-setup";
        si.WorkingDirectory = Path.Combine(AppDir, "app");
        si.UseShellExecute = false;
        si.CreateNoWindow = true;
        si.RedirectStandardOutput = true;
        si.RedirectStandardError = true;
        si.StandardOutputEncoding = Encoding.UTF8;
        si.StandardErrorEncoding = Encoding.UTF8;
        si.EnvironmentVariables["MALGYEOL_HOME"] = Home;
        si.EnvironmentVariables["MALGYEOL_MODELS"] = Models;
        si.EnvironmentVariables["PYTHONUTF8"] = "1";
        si.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
        si.EnvironmentVariables.Remove("PYTHONPATH");
        si.EnvironmentVariables.Remove("PYTHONHOME");
        try { File.WriteAllText(LogFile, DateTime.Now + " 시작 " + VER + "\r\n"); } catch { }
        Server = new Process();
        Server.StartInfo = si;
        Server.OutputDataReceived += delegate (object o, DataReceivedEventArgs a) { if (a.Data != null) Log(a.Data); };
        Server.ErrorDataReceived += delegate (object o, DataReceivedEventArgs a) { if (a.Data != null) Log(a.Data); };
        Server.Start();
        Server.BeginOutputReadLine();
        Server.BeginErrorReadLine();
    }

    static readonly object LogLock = new object();
    static void Log(string s)
    {
        lock (LogLock) { try { File.AppendAllText(LogFile, s + "\r\n", Encoding.UTF8); } catch { } }
    }

    static int FreePort()
    {
        for (int p = 8765; p < 8800; p++)
        {
            try { TcpListener l = new TcpListener(IPAddress.Loopback, p); l.Start(); l.Stop(); return p; }
            catch (SocketException) { }
        }
        TcpListener any = new TcpListener(IPAddress.Loopback, 0); any.Start();
        int q = ((IPEndPoint)any.LocalEndpoint).Port; any.Stop(); return q;
    }

    static int ReadPort()
    {
        try { return int.Parse(File.ReadAllText(Path.Combine(Base, "port.txt")).Trim()); } catch { return 0; }
    }

    static bool Healthy(int p)
    {
        try
        {
            HttpWebRequest r = (HttpWebRequest)WebRequest.Create("http://127.0.0.1:" + p + "/api/health");
            r.Timeout = 1500; r.Proxy = null;
            using (HttpWebResponse w = (HttpWebResponse)r.GetResponse()) return w.StatusCode == HttpStatusCode.OK;
        }
        catch { return false; }
    }

    static void OpenBrowser(int p)
    {
        try { Process.Start("http://127.0.0.1:" + p + "/"); } catch { }
    }

    static void MakeTray()
    {
        Tray = new NotifyIcon();
        Tray.Icon = Logo();
        Tray.Text = "말결 회의록 (켜져 있음)";
        ContextMenu menu = new ContextMenu();
        menu.MenuItems.Add("말결 회의록 열기", delegate { OpenBrowser(Port); });
        menu.MenuItems.Add("회의록 폴더 열기", delegate { Directory.CreateDirectory(Home); Process.Start("explorer.exe", "\"" + Home + "\""); });
        menu.MenuItems.Add("-");
        menu.MenuItems.Add("끄기", delegate { try { Server.Kill(); } catch { } Tray.Visible = false; Application.Exit(); });
        Tray.ContextMenu = menu;
        Tray.DoubleClick += delegate { OpenBrowser(Port); };
        Tray.Visible = true;
        Tray.ShowBalloonTip(4000, "말결 회의록", "브라우저에서 열렸어요. 다시 열려면 이 아이콘을 두 번 누르세요.", ToolTipIcon.Info);
    }

    static Icon Logo()
    {
        Icon own = Icon.ExtractAssociatedIcon(Assembly.GetExecutingAssembly().Location);
        return own ?? SystemIcons.Application;
    }
}

class Splash : Form
{
    Label msg;
    ProgressBar bar;
    public Splash()
    {
        Text = "말결 회의록";
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false; MinimizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        ClientSize = new Size(380, 130);
        BackColor = Color.White;
        Font = new Font("Malgun Gothic", 10f);
        try { Icon = Icon.ExtractAssociatedIcon(Assembly.GetExecutingAssembly().Location); } catch { }
        Label t = new Label();
        t.Text = "말결 회의록"; t.Font = new Font("Malgun Gothic", 13f, FontStyle.Bold);
        t.AutoSize = true; t.Location = new Point(22, 18);
        msg = new Label();
        msg.Text = "여는 중"; msg.AutoSize = true; msg.Location = new Point(24, 54); msg.ForeColor = Color.FromArgb(89, 99, 95);
        bar = new ProgressBar();
        bar.Location = new Point(24, 86); bar.Size = new Size(332, 12); bar.Style = ProgressBarStyle.Marquee;
        Controls.Add(t); Controls.Add(msg); Controls.Add(bar);
    }
    public void Say(string s) { msg.Text = s; Application.DoEvents(); }
    public void Progress(int p) { bar.Style = ProgressBarStyle.Continuous; bar.Value = Math.Max(0, Math.Min(100, p)); }
}
