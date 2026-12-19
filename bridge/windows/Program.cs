// clida-voice.exe: the Windows host bridge of CLIDA's voice input (bridge/PROTOCOL.md).
//
// Started by the CLIDA server (clida/voice/launch.py) with CLIDA_BRIDGE_URL and CLIDA_BRIDGE_TOKEN in
// its environment. It registers the hotkey, reports it pressed and let go, and records on the
// server's command; what to make of a key (held or toggled, how long) the server decides. One runs at
// a time (a second one ends at once). It ends on the server's bye, when the server refuses it, or
// after ten minutes without reaching it; and from its icon's menu.
//
// clida-voice.exe --selftest <messages.json> [<result file>] checks the parsing and framing against
// the examples the server's tests use (tests/test_voice_platform.py runs it).

using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace Clida.Voice
{
    static class Program
    {
        [STAThread]
        static int Main(string[] args)
        {
            if (args.Length >= 2 && args[0] == "--selftest")
                return SelfTest.Run(args[1], args.Length >= 3 ? args[2] : null);
            string url = Environment.GetEnvironmentVariable("CLIDA_BRIDGE_URL");
            string token = Environment.GetEnvironmentVariable("CLIDA_BRIDGE_TOKEN");
            Environment.SetEnvironmentVariable("CLIDA_BRIDGE_TOKEN", null);
            Uri uri;
            if (string.IsNullOrEmpty(token) || !Uri.TryCreate(url ?? "", UriKind.Absolute, out uri))
                return 2;  // started by hand: nothing to connect to
            bool first;
            using (var single = new Mutex(true, @"Local\clida-voice-bridge", out first))
            {
                if (!first)
                    return 0;  // one runs already; it reconnects by itself
                Application.EnableVisualStyles();
                Application.Run(new Bridge(uri, token));
            }
            return 0;
        }
    }

    class Bridge : ApplicationContext
    {
        readonly SynchronizationContext ui;
        readonly Tray tray;
        readonly HotkeyWindow hotkey = new HotkeyWindow();
        readonly Microphone microphone = new Microphone();
        readonly Link link;
        readonly System.Windows.Forms.Timer watch = new System.Windows.Forms.Timer();
        readonly object gate = new object();
        string device = "";
        int maxSeconds = 120;
        int recording = -1;  // the utterance being recorded, or -1
        uint seq;
        DateTime began;
        string hotkeyState = "invalid";

        public Bridge(Uri url, string token)
        {
            ui = new WindowsFormsSynchronizationContext();
            SynchronizationContext.SetSynchronizationContext(ui);
            tray = new Tray(Quit);
            link = new Link(url, token);
            link.Welcome += message => Post(() => Configure(Protocol.Get(message, "config") as Dictionary<string, object>));
            link.Message += OnMessage;
            link.Lost += why => Post(() => { Drop(); tray.Show(TrayState.Offline, Tray.T("CLIDA nicht erreichbar", "CLIDA not reached")); });
            link.Ended += why => Post(() => Ended(why));
            hotkey.Down += () => Key("down");
            hotkey.Up += () => Key("up");
            watch.Interval = 500;
            watch.Tick += delegate { Watch(); };
            watch.Start();
            link.Start();
        }

        void Post(Action action)
        {
            ui.Post(_ => action(), null);
        }

        // -- the server's messages (on the link's thread) ------------------------------------

        void OnMessage(Dictionary<string, object> message)
        {
            string type = Protocol.GetString(message, "type", "");
            int id = (int)Protocol.GetLong(message, "id", -1);
            switch (type)
            {
                case "config":
                    Post(() => Configure(Protocol.Get(message, "config") as Dictionary<string, object>));
                    break;
                case "rec.start":
                    StartRecording(id);
                    break;
                case "rec.stop":
                    StopRecording(id, "stopped");
                    break;
                case "rec.cancel":
                    lock (gate)
                    {
                        if (recording != id)
                            return;
                        recording = -1;
                    }
                    microphone.Stop(false);
                    Post(ShowReady);
                    break;
                case "focus":
                    Post(() => Tray.FocusClida());
                    break;
            }
        }

        void Configure(Dictionary<string, object> config)
        {
            if (config == null)
                return;
            device = Protocol.GetString(config, "device", "");
            maxSeconds = (int)Protocol.GetLong(config, "max_seconds", 120);
            string wanted = Protocol.GetString(config, "hotkey", "ctrl+alt+space");
            if (hotkey.Current != wanted || hotkeyState != "registered")
                hotkeyState = hotkey.Register(wanted);
            string mic = Microphone.Denied() ? "denied" : Microphone.Devices().Count == 0 ? "missing" : "ok";
            link.Send(Protocol.Message("status", "mic", mic, "hotkey", hotkeyState, "devices", Microphone.Devices(), "device", device));
            if (hotkeyState != "registered")
                tray.Tell("CLIDA", hotkeyState == "taken"
                    ? Tray.T("Die Tastenkombination " + wanted + " ist schon belegt.", "The key combination " + wanted + " is taken already.")
                    : Tray.T("Diese Tastenkombination geht nicht: " + wanted, "This key combination does not work: " + wanted), true);
            ShowReady();
        }

        void ShowReady()
        {
            if (!link.Up)
                return;
            if (hotkeyState != "registered")
                tray.Show(TrayState.Problem, Tray.T("Tastenkombination nicht registriert", "hotkey not registered"));
            else
                tray.Show(TrayState.Ready, Tray.T("bereit, ", "ready, ") + hotkey.Current);
        }

        // -- recording ---------------------------------------------------------------------

        void StartRecording(int id)
        {
            lock (gate)
            {
                recording = id;
                seq = 0;
                began = DateTime.UtcNow;
            }
            string error = microphone.Start(device, (bytes, length) => Frame(id, bytes, length));
            if (error != null)
            {
                lock (gate)
                    recording = -1;
                link.Send(Protocol.Message("error", "code", error, "message", error));
                Post(() => tray.Show(TrayState.Problem, error == "mic_denied"
                    ? Tray.T("Mikrofon in Windows gesperrt", "microphone blocked by Windows")
                    : Tray.T("Mikrofon nicht verfügbar", "microphone not available")));
                return;
            }
            link.Send(Protocol.Message("rec.started", "id", id));
            Post(() => tray.Show(TrayState.Recording, Tray.T("nimmt auf", "recording")));
        }

        void Frame(int id, byte[] bytes, int length)
        {
            uint n;
            lock (gate)
            {
                if (recording != id)
                    return;
                n = seq++;
            }
            link.SendBinary(Protocol.PackAudio(id, n, bytes, length));
        }

        void StopRecording(int id, string reason)
        {
            lock (gate)
            {
                if (recording != id)
                    return;
            }
            microphone.Stop(true);  // the rest of the audio goes out before rec.ended
            uint frames;
            lock (gate)
            {
                recording = -1;
                frames = seq;
            }
            link.Send(Protocol.Message("rec.ended", "id", id, "frames", frames, "reason", reason));
            Post(ShowReady);
        }

        // A recording the connection's end makes worthless: the server has dropped it already.
        void Drop()
        {
            lock (gate)
                recording = -1;
            microphone.Stop(false);
        }

        void Watch()
        {
            int id;
            lock (gate)
                id = recording;
            if (id < 0)
                return;
            if ((DateTime.UtcNow - began).TotalSeconds > maxSeconds + 1)
                ThreadPool.QueueUserWorkItem(_ => StopRecording(id, "max_length"));
            else if (microphone.Silent.TotalSeconds > 2)
            {
                // The driver stopped delivering (a microphone pulled out): the server hears why.
                uint frames;
                lock (gate)
                {
                    recording = -1;
                    frames = seq;
                }
                microphone.Stop(false);
                link.Send(Protocol.Message("error", "code", "mic_error", "message", "no audio from the device"));
                link.Send(Protocol.Message("rec.ended", "id", id, "frames", frames, "reason", "error"));
                ShowReady();
            }
        }

        void Key(string state)
        {
            if (!link.Up)
            {
                if (state == "down")
                    tray.Tell("CLIDA", Tray.T("CLIDA ist nicht erreichbar.", "CLIDA cannot be reached."), true);
                return;
            }
            link.Send(Protocol.Message("hotkey", "state", state));
        }

        // -- the end -----------------------------------------------------------------------

        void Ended(string why)
        {
            if (why.StartsWith("unsupported"))
                tray.Tell("CLIDA", Tray.T("Diese Voice-Bridge passt nicht zur CLIDA-Version: clida voice install baut sie neu.",
                                          "This voice bridge does not fit the CLIDA version: clida voice install builds it anew."), true);
            Quit();
        }

        void Quit()
        {
            link.Stop();
            Drop();
            watch.Stop();
            hotkey.Dispose();
            tray.Dispose();
            ExitThread();
        }
    }

    static class SelfTest
    {
        public static int Run(string fixtures, string resultFile)
        {
            var log = new StringBuilder();
            int failed = 0;
            Action<bool, string> check = (ok, what) =>
            {
                if (!ok) failed++;
                log.AppendLine((ok ? "ok    " : "FAIL  ") + what);
            };
            try
            {
                var all = Protocol.ParseObject(File.ReadAllText(fixtures, Encoding.UTF8));
                var hotkeys = (Dictionary<string, object>)all["hotkeys"];
                foreach (var pair in (Dictionary<string, object>)hotkeys["valid"])
                {
                    string got;
                    try { got = Protocol.ParseHotkey(pair.Key).Normal; } catch (FormatException e) { got = "error " + e.Message; }
                    check(got == (string)pair.Value, "hotkey " + pair.Key + " -> " + got);
                }
                foreach (var text in (object[])hotkeys["invalid"])
                {
                    bool refused = false;
                    try { Protocol.ParseHotkey((string)text); } catch (FormatException) { refused = true; }
                    check(refused, "hotkey refused: '" + text + "'");
                }
                foreach (Dictionary<string, object> audio in (object[])all["audio"])
                {
                    byte[] pcm = Hex((string)audio["pcm_hex"]);
                    var frame = Protocol.PackAudio((int)Protocol.GetLong(audio, "id", 0), (uint)Protocol.GetLong(audio, "seq", 0), pcm, pcm.Length);
                    check(ToHex(frame) == (string)audio["frame_hex"], "audio frame " + ToHex(frame));
                }
                foreach (Dictionary<string, object> message in (object[])all["from_server"])
                {
                    var parsed = Protocol.Parse(Protocol.Encode(message));
                    check(parsed != null && Protocol.GetString(parsed, "type", "") == (string)message["type"],
                          "server message " + message["type"]);
                }
                var hello = Protocol.Parse(Protocol.Encode(Protocol.Message("hello", "protocol", Protocol.Version, "min", Protocol.MinVersion)));
                check(Protocol.GetLong(hello, "protocol", 0) == 1, "hello names version 1");
            }
            catch (Exception e)
            {
                check(false, "exception " + e);
            }
            log.AppendLine(failed == 0 ? "PASSED" : "FAILED " + failed);
            if (resultFile != null)
                File.WriteAllText(resultFile, log.ToString(), Encoding.UTF8);
            return failed == 0 ? 0 : 1;
        }

        static byte[] Hex(string hex)
        {
            var bytes = new byte[hex.Length / 2];
            for (int i = 0; i < bytes.Length; i++)
                bytes[i] = Convert.ToByte(hex.Substring(2 * i, 2), 16);
            return bytes;
        }

        static string ToHex(byte[] bytes)
        {
            var text = new StringBuilder();
            foreach (byte b in bytes)
                text.Append(b.ToString("x2"));
            return text.ToString();
        }
    }
}
