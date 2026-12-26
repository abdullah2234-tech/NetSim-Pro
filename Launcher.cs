// Tiny Windows bootstrap. The simulation and interface are Python.
using System;
using System.IO;
using System.Diagnostics;
using System.Reflection;
using System.Windows.Forms;
using System.IO.Compression;
[assembly: AssemblyTitle("NetSim Pro 3")]
[assembly: AssemblyDescription("Offline transport layer lab")]
[assembly: AssemblyVersion("3.0.0.0")]
class Launcher {
    [STAThread]
    static int Main(string[] args) {
        bool test = args.Length == 1 && args[0] == "--check";
        string dir = Path.Combine(Path.GetTempPath(), "NetSim-" + Guid.NewGuid().ToString("N"));
        string output = Path.Combine(Environment.CurrentDirectory,"NetSim-check");
        try {
            Directory.CreateDirectory(dir);
            foreach (string archive in new[]{"runtime","project"}) {
                using (Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream(archive))
                using (ZipArchive z = new ZipArchive(s,ZipArchiveMode.Read)) z.ExtractToDirectory(dir);
            }
            var info = new ProcessStartInfo(Path.Combine(dir,"python.exe"),
                "-I -B -S -X utf8 start.py" + (test ? " --check" : ""));
            info.WorkingDirectory = dir;
            info.UseShellExecute = false;
            info.CreateNoWindow = true;
            info.RedirectStandardError = true;
            if(test) {
                Directory.CreateDirectory(output);
                info.EnvironmentVariables["NETSIM_CHECK"] = output;
            }
            using (var proc=Process.Start(info)) {
                string errors = proc.StandardError.ReadToEnd();
                proc.WaitForExit();
                if(test) File.WriteAllText(Path.Combine(output,"runtime.txt"),errors);
                if(proc.ExitCode != 0) throw new Exception("Exit " + proc.ExitCode + "\n" +errors);
            }
            return 0;
        } catch(Exception ex) {
            if(test) {
                Directory.CreateDirectory(output);
                File.WriteAllText(Path.Combine(output,"error.txt"),ex.ToString());
            } else MessageBox.Show(ex.Message,"NetSim Pro 3",MessageBoxButtons.OK,MessageBoxIcon.Error);
            return 1;
        } finally {
            try {Directory.Delete(dir,true);} catch(IOException) {} catch(UnauthorizedAccessException) {}
        }
    }
}
