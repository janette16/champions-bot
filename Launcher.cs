// XinRosaMacro.exe (ChampionsBot.exe before v22): opens the macro's window with no black console behind it.
// Only a small starter: the macro stays as normal files in the "macro" folder (named "bot" before v22: both are
// looked for) so updates can
// replace them. First time on a PC it runs setup.ps1 (installs Python + the packages, in a window you can watch).
// Built by build_exe.bat (in that folder) with the C# compiler that comes with Windows (no Python needed to build it).
using System;
using System.Diagnostics;
using System.Reflection;
using System.IO;
using System.Text;
using System.Windows.Forms;

// (who made it and what it is: Windows Security trusts a program with this filled in more than a blank one)
[assembly: AssemblyTitle("XinRosa Macro")]
[assembly: AssemblyDescription("Starter for XinRosa Macro (Anime Champions X raid macro): opens the macro's window.")]
[assembly: AssemblyCompany("XinRosa")]
[assembly: AssemblyProduct("XinRosa Macro")]
[assembly: AssemblyCopyright("XinRosa")]
[assembly: AssemblyVersion("1.2.0.0")]
[assembly: AssemblyFileVersion("1.2.0.0")]

static class Launcher
{
    const string Title = "XinRosa Macro";
    const string ReadyCheck = "import importlib.util as u, sys; sys.exit(0 if all(u.find_spec(m) for m in ['mss', 'numpy', 'cv2', 'rapidocr_onnxruntime']) else 3)";

    static void Box(string text)
    {
        MessageBox.Show(text, Title, MessageBoxButtons.OK, MessageBoxIcon.Error);
    }

    static string SavedPython(string root)
    {
        try
        {
            string path = File.ReadAllText(Path.Combine(root, ".python"), Encoding.UTF8).Trim();
            return (path.Length > 0 && File.Exists(path)) ? path : null;
        }
        catch (Exception)
        {
            return null;
        }
    }

    static bool Ready(string py)
    {
        try
        {
            ProcessStartInfo info = new ProcessStartInfo(py, "-c \"" + ReadyCheck + "\"");
            info.UseShellExecute = false;
            info.CreateNoWindow = true;
            using (Process p = Process.Start(info))
            {
                if (!p.WaitForExit(90000)) { try { p.Kill(); } catch (Exception) { } return false; }
                return p.ExitCode == 0;
            }
        }
        catch (Exception)
        {
            return false;
        }
    }

    [STAThread]
    static void Main()
    {
        // the macro's files are in the "macro" folder next to this program (a download from before v22 has them in
        // a folder named "bot": that one is used when there is no "macro" folder)
        string here = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
        string root = Path.Combine(here, "macro");
        if (!File.Exists(Path.Combine(root, "gui.py")))
        {
            root = Path.Combine(here, "bot");
        }
        if (!File.Exists(Path.Combine(root, "gui.py")))
        {
            Box("The macro folder is missing next to this program.\n\nUnzip the whole folder first (right-click the zip > Extract All), then open " + Path.GetFileName(Application.ExecutablePath) + " from the new folder.");
            return;
        }
        string py = SavedPython(root);
        if (py == null || !Ready(py))
        {
            string setup = Path.Combine(root, "setup.bat");
            if (!File.Exists(setup) || !File.Exists(Path.Combine(root, "setup.ps1")))
            {
                Box(Path.GetFileName(root) + "\\setup.bat is missing. Unzip the whole folder first.");
                return;
            }
            try
            {
                // first run on this PC: Python and the packages get installed, in a window you can watch
                // (the setup runs from setup.bat in that folder, a file anyone can open and read, in a window you can watch)
                ProcessStartInfo s = new ProcessStartInfo(setup);
                s.WorkingDirectory = root;
                s.UseShellExecute = true;
                using (Process p = Process.Start(s)) { p.WaitForExit(); }
            }
            catch (Exception e)
            {
                Box("Couldn't start the setup: " + e.Message);
                return;
            }
            py = SavedPython(root);
            if (py == null || !Ready(py))
            {
                Box("Setup didn't finish.\n\nCheck the internet connection and open the program again.");
                return;
            }
        }
        string pyw = Path.Combine(Path.GetDirectoryName(py), "pythonw.exe");
        try
        {
            ProcessStartInfo g = new ProcessStartInfo(File.Exists(pyw) ? pyw : py, "-W ignore gui.py");
            g.WorkingDirectory = root;
            g.UseShellExecute = false;
            g.CreateNoWindow = true;
            Process.Start(g);
        }
        catch (Exception e)
        {
            Box("Couldn't open the macro: " + e.Message);
        }
    }
}
