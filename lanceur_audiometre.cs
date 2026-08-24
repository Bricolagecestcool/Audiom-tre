using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

internal static class Program
{
    [STAThread]
    private static void Main()
    {
        string appDir = AppDomain.CurrentDomain.BaseDirectory;
        string scriptPath = Path.Combine(appDir, "audiometre_bouchons.py");

        if (!File.Exists(scriptPath))
        {
            MessageBox.Show(
                "Impossible de trouver audiometre_bouchons.py dans le dossier de l'application.",
                "Audiometre",
                MessageBoxButtons.OK,
                MessageBoxIcon.Error);
            return;
        }

        string[][] candidates = new string[][]
        {
            new string[] { Environment.GetEnvironmentVariable("AUDIOMETRE_PYTHON"), Quote(scriptPath) },
            new string[] { Path.Combine(appDir, ".venv", "Scripts", "pythonw.exe"), Quote(scriptPath) },
            new string[] { Path.Combine(appDir, ".venv", "Scripts", "python.exe"), Quote(scriptPath) },
            new string[] { Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "Python", "Python310", "pythonw.exe"), Quote(scriptPath) },
            new string[] { Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "Python", "Python310", "python.exe"), Quote(scriptPath) },
            new string[] { FindOnPath("pythonw.exe"), Quote(scriptPath) },
            new string[] { FindOnPath("python.exe"), Quote(scriptPath) },
            new string[] { FindOnPath("py.exe"), "-3 " + Quote(scriptPath) },
        };

        foreach (string[] candidate in candidates)
        {
            string exePath = candidate[0];
            if (String.IsNullOrWhiteSpace(exePath) || !File.Exists(exePath))
            {
                continue;
            }

            try
            {
                ProcessStartInfo startInfo = new ProcessStartInfo
                {
                    FileName = exePath,
                    Arguments = candidate[1],
                    WorkingDirectory = appDir,
                    UseShellExecute = false,
                    WindowStyle = ProcessWindowStyle.Normal
                };
                Process.Start(startInfo);
                return;
            }
            catch
            {
                // Try the next Python candidate.
            }
        }

        MessageBox.Show(
            "Python est introuvable. Installe Python 3.10+ ou définis la variable AUDIOMETRE_PYTHON vers pythonw.exe.",
            "Audiometre",
            MessageBoxButtons.OK,
            MessageBoxIcon.Error);
    }

    private static string Quote(string value)
    {
        return "\"" + value.Replace("\"", "\\\"") + "\"";
    }

    private static string FindOnPath(string executableName)
    {
        string path = Environment.GetEnvironmentVariable("PATH") ?? "";
        foreach (string folder in path.Split(Path.PathSeparator))
        {
            if (String.IsNullOrWhiteSpace(folder))
            {
                continue;
            }

            try
            {
                string candidate = Path.Combine(folder.Trim(), executableName);
                if (File.Exists(candidate))
                {
                    return candidate;
                }
            }
            catch
            {
                // Ignore invalid PATH entries.
            }
        }

        return null;
    }
}
