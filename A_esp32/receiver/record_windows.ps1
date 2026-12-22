# Record from the ESP32 (step5_recorder) into the two files B needs:
#   <name>.wav  16 kHz, mono, 16-bit      <name>.csv  time_sec,angle_deg (every 0.1 s)
# -Seconds 0 (default): the button on the board starts and stops the recording
param([int]$Seconds = 0, [string]$Port = '', [string]$OutDir = "$PSScriptRoot\recordings")
if (!$Port) { $Port = [IO.Ports.SerialPort]::GetPortNames() | Select-Object -First 1 }
if (!$Port) { 'USB not connected'; exit 1 }
if (!('MeetingRec' -as [type])) { Add-Type @"
using System; using System.IO; using System.IO.Ports; using System.Text; using System.Globalization;
public static class MeetingRec {
  const int N = 1600, LEN = 12 + N * 2 + 2;
  public static string Run(string port, int seconds, string basePath) {
    var sp = new SerialPort(port, 921600); sp.ReadBufferSize = 1 << 20; sp.ReadTimeout = 1500;
    var pcm = new MemoryStream(); var csv = new StringBuilder("time_sec,angle_deg\n");
    var buf = new byte[LEN * 8]; int have = 0, bad = 0, lost = 0, blocks = 0, want = seconds > 0 ? seconds * 10 : int.MaxValue; bool button = seconds == 0, done = false; long first = -1, next = 0;
    var perMic = new int[4]; var sq = new double[4]; var peak = new int[4]; int clipped = 0; var line = new StringBuilder(); int prev = 0;
    sp.Open();
    try {
      sp.DiscardInBuffer(); DateTime end = button ? DateTime.Now.AddHours(4) : DateTime.Now.AddSeconds(seconds + 8);
      if (button) Console.WriteLine("READY - press the button to start");
      while (!done && blocks < want && DateTime.Now < end) {
        int r; try { r = sp.Read(buf, have, buf.Length - have); } catch (TimeoutException) { continue; }
        have += r; int p = 0;
        while (!done && have - p >= LEN && blocks < want) {
          if (!(buf[p] == 0xA5 && buf[p+1] == 0x5A && buf[p+2] == 'M' && buf[p+3] == 'R')) { p++; continue; }
          ushort s = 0; for (int i = 0; i < LEN - 2; i++) s = (ushort)((ushort)(s << 1 | s >> 15) ^ buf[p+i]);
          if (s != BitConverter.ToUInt16(buf, p + LEN - 2)) { bad++; p++; continue; }
          long seq = BitConverter.ToUInt32(buf, p + 4); int angle = BitConverter.ToUInt16(buf, p + 8), flags = buf[p+10], voice = flags & 1, mic = buf[p+11];
          if (button && (flags & 2) == 0) { p += LEN; if (blocks > 0) done = true; continue; }
          if (button && blocks == 0) Console.WriteLine("RECORDING - press the button again to stop");
          if (first < 0) { first = seq; next = seq; }
          if (seq < next) { throw new Exception("board restarted during the recording"); }
          while (next < seq && blocks < want) { pcm.Write(new byte[N*2], 0, N*2); Row(csv, blocks++, angle); next++; lost++; }
          if (blocks >= want) break;
          pcm.Write(buf, p + 12, N * 2); Row(csv, blocks++, angle); next++;
          if (voice == 1) { perMic[mic]++; for (int i = 0; i < N; i++) { int v = BitConverter.ToInt16(buf, p + 12 + i*2); sq[mic] += (double)v*v; peak[mic] = Math.Max(peak[mic], Math.Abs(v)); if (Math.Abs(v) >= 32767) clipped++; }
            if (mic != prev) { line.Append(((blocks-1)*0.1).ToString("F1", CultureInfo.InvariantCulture) + "s->" + angle + "  "); prev = mic; } }
          p += LEN;
        }
        Buffer.BlockCopy(buf, p, buf, 0, have - p); have -= p;
      }
    } finally { sp.Close(); }
    if (blocks == 0) return "no data received (is step5_recorder on the board?)";
    var d = pcm.ToArray();
    using (var w = new BinaryWriter(File.Create(basePath + ".wav"))) {
      w.Write(Encoding.ASCII.GetBytes("RIFF")); w.Write(36 + d.Length); w.Write(Encoding.ASCII.GetBytes("WAVEfmt ")); w.Write(16);
      w.Write((short)1); w.Write((short)1); w.Write(16000); w.Write(32000); w.Write((short)2); w.Write((short)16);
      w.Write(Encoding.ASCII.GetBytes("data")); w.Write(d.Length); w.Write(d); }
    File.WriteAllText(basePath + ".csv", csv.ToString(), new UTF8Encoding(false));
    var o = new StringBuilder(); o.AppendLine("seconds=" + blocks / 10.0 + " lost_blocks=" + lost + " bad_packets=" + bad + " clipped_samples=" + clipped);
    for (int m = 1; m < 4; m++) o.AppendLine("mic" + m + ": speech=" + perMic[m] / 10.0 + "s rms=" + (perMic[m] > 0 ? (int)Math.Sqrt(sq[m] / perMic[m] / N) : 0) + " peak=" + peak[m]);
    o.AppendLine("speaker changes: " + line); o.AppendLine(basePath + ".wav"); o.AppendLine(basePath + ".csv"); return o.ToString();
  }
  static void Row(StringBuilder c, int k, int a) { c.Append((k * 0.1).ToString("F1", CultureInfo.InvariantCulture)).Append(',').Append(a).Append('\n'); }
}
"@ }
New-Item -ItemType Directory -Force $OutDir | Out-Null
[MeetingRec]::Run($Port, $Seconds, (Join-Path $OutDir ("meeting_" + (Get-Date -Format 'yyyyMMdd_HHmmss'))))