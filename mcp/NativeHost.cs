using System;
using System.Diagnostics;
using System.IO;
using System.Threading;

class NativeHost {
    static int Main() {
        string folder = AppDomain.CurrentDomain.BaseDirectory;
        var info = new ProcessStartInfo(Path.Combine(folder, "runtime", "python.exe"),
                                        "-X utf8 -u assistant.py --native");
        info.WorkingDirectory = folder;
        info.UseShellExecute = false;
        info.CreateNoWindow = true;
        info.RedirectStandardInput = true;
        info.RedirectStandardOutput = true;
        using (var child = Process.Start(info)) {
            var input = new Thread(() => {
                try {
                    using (var sink = child.StandardInput.BaseStream) {
                        var source = Console.OpenStandardInput();
                        var buffer = new byte[65536];
                        int count;
                        while ((count = source.Read(buffer, 0, buffer.Length)) > 0) {
                            sink.Write(buffer, 0, count);
                            sink.Flush();
                        }
                    }
                } catch (IOException) { }
            });
            input.IsBackground = true;
            input.Start();
            child.StandardOutput.BaseStream.CopyTo(Console.OpenStandardOutput());
            child.WaitForExit();
            return child.ExitCode;
        }
    }
}
