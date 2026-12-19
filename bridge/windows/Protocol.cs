// The voice bridge protocol, version 1, as the Windows bridge speaks it (bridge/PROTOCOL.md; the
// server's side is clida/voice/protocol.py, and both test against bridge/fixtures/messages.json).
// C# 5, for the csc.exe of the .NET Framework 4.8 that every Windows 10 and 11 has.

using System;
using System.Collections.Generic;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;

namespace Clida.Voice
{
    static class Protocol
    {
        public const int Version = 1;
        public const int MinVersion = 1;
        public const string BridgeVersion = "1.0.0";
        public const int Rate = 16000;
        public const int FrameBytes = Rate * 2 / 10;  // 100 ms of s16le mono
        public const byte AudioKind = 1;

        public const int CloseUnsupported = 4001;
        public const int CloseReplaced = 4002;
        public const int CloseProtocol = 4003;
        public const int CloseTimeout = 4004;

        static readonly JavaScriptSerializer Json = new JavaScriptSerializer();

        // "windows 10.0.26300": Environment.OSVersion says 6.2 to a program without a manifest.
        public static string OsName()
        {
            try
            {
                using (var key = Microsoft.Win32.Registry.LocalMachine.OpenSubKey(@"SOFTWARE\Microsoft\Windows NT\CurrentVersion"))
                {
                    object major = key == null ? null : key.GetValue("CurrentMajorVersionNumber");
                    object minor = key == null ? null : key.GetValue("CurrentMinorVersionNumber");
                    object build = key == null ? null : key.GetValue("CurrentBuildNumber");
                    if (major != null && build != null)
                        return "windows " + major + "." + (minor ?? 0) + "." + build;
                }
            }
            catch (Exception) { }
            return "windows " + Environment.OSVersion.Version;
        }

        public static string Encode(Dictionary<string, object> message)
        {
            return Json.Serialize(message);
        }

        public static Dictionary<string, object> Message(string type, params object[] fields)
        {
            var message = new Dictionary<string, object>();
            message["type"] = type;
            for (int i = 0; i + 1 < fields.Length; i += 2)
                message[(string)fields[i]] = fields[i + 1];
            return message;
        }

        // A message from the server, or null for text that is none. Its type may be one this bridge
        // does not know: the caller ignores it (new types need no new version).
        public static Dictionary<string, object> Parse(string text)
        {
            var message = ParseObject(text);
            if (message == null || !(Get(message, "type") is string))
                return null;
            return message;
        }

        // Any JSON object, or null.
        public static Dictionary<string, object> ParseObject(string text)
        {
            object parsed;
            try
            {
                parsed = Json.DeserializeObject(text);
            }
            catch (ArgumentException)
            {
                return null;
            }
            catch (InvalidOperationException)
            {
                return null;
            }
            return parsed as Dictionary<string, object>;
        }

        public static object Get(Dictionary<string, object> message, string key)
        {
            object value;
            return message != null && message.TryGetValue(key, out value) ? value : null;
        }

        public static string GetString(Dictionary<string, object> message, string key, string fallback)
        {
            var value = Get(message, key) as string;
            return value ?? fallback;
        }

        public static long GetLong(Dictionary<string, object> message, string key, long fallback)
        {
            object value = Get(message, key);
            if (value is int || value is long || value is decimal || value is double)
                return Convert.ToInt64(value);
            return fallback;
        }

        // An audio frame: kind, reserved, utterance id (u16), sequence number (u32), little-endian; then PCM.
        public static byte[] PackAudio(int utterance, uint seq, byte[] pcm, int length)
        {
            var frame = new byte[8 + length];
            frame[0] = AudioKind;
            frame[1] = 0;
            frame[2] = (byte)(utterance & 0xFF);
            frame[3] = (byte)((utterance >> 8) & 0xFF);
            frame[4] = (byte)(seq & 0xFF);
            frame[5] = (byte)((seq >> 8) & 0xFF);
            frame[6] = (byte)((seq >> 16) & 0xFF);
            frame[7] = (byte)((seq >> 24) & 0xFF);
            Buffer.BlockCopy(pcm, 0, frame, 8, length);
            return frame;
        }

        // -- the hotkey: the same rules as clida/voice/protocol.py --------------------------------

        static readonly string[] Modifiers = { "ctrl", "alt", "shift", "win" };
        static readonly string[] Named = { "space", "insert", "delete", "home", "end", "pageup", "pagedown",
                                           "up", "down", "left", "right", "pause", "scrolllock" };
        static readonly Regex KeyPattern = new Regex("^(?:[a-z0-9]|f(?:[1-9]|1[0-9]|2[0-4]))$");

        static bool Alone(string key)
        {
            return key == "pause" || key == "scrolllock" || key == "insert" ||
                   (key.Length >= 2 && key[0] == 'f' && KeyPattern.IsMatch(key) && !char.IsLetter(key[1]));
        }

        public class Hotkey
        {
            public string Normal;
            public uint Modifiers;  // MOD_ALT 1, MOD_CONTROL 2, MOD_SHIFT 4, MOD_WIN 8
            public uint Key;  // a virtual-key code
        }

        // Throws FormatException for a hotkey the bridge cannot register.
        public static Hotkey ParseHotkey(string text)
        {
            if (text == null || text.Length > 40)
                throw new FormatException("not a hotkey");
            string[] parts = text.Split('+');
            for (int i = 0; i < parts.Length; i++)
                parts[i] = parts[i].Trim().ToLowerInvariant();
            string key = parts[parts.Length - 1];
            bool named = Array.IndexOf(Named, key) >= 0;
            if (key.Length == 0 || (!KeyPattern.IsMatch(key) && !named))
                throw new FormatException("unknown key " + key);
            var mods = new List<string>();
            for (int i = 0; i < parts.Length - 1; i++)
            {
                if (Array.IndexOf(Modifiers, parts[i]) < 0 || mods.Contains(parts[i]))
                    throw new FormatException("unknown or repeated modifier");
                mods.Add(parts[i]);
            }
            if (mods.Count == 0 && !Alone(key))
                throw new FormatException(key + " needs a modifier");
            var result = new Hotkey();
            var normal = new StringBuilder();
            uint[] flags = { 2, 1, 4, 8 };
            for (int i = 0; i < Modifiers.Length; i++)
            {
                if (!mods.Contains(Modifiers[i]))
                    continue;
                normal.Append(Modifiers[i]).Append('+');
                result.Modifiers |= flags[i];
            }
            result.Normal = normal.Append(key).ToString();
            result.Key = VirtualKey(key);
            return result;
        }

        static uint VirtualKey(string key)
        {
            if (key.Length == 1 && key[0] >= 'a' && key[0] <= 'z') return (uint)('A' + (key[0] - 'a'));
            if (key.Length == 1 && key[0] >= '0' && key[0] <= '9') return (uint)key[0];
            if (key[0] == 'f' && key.Length > 1 && char.IsDigit(key[1])) return 0x70u + uint.Parse(key.Substring(1)) - 1;
            switch (key)
            {
                case "space": return 0x20;
                case "insert": return 0x2D;
                case "delete": return 0x2E;
                case "home": return 0x24;
                case "end": return 0x23;
                case "pageup": return 0x21;
                case "pagedown": return 0x22;
                case "up": return 0x26;
                case "down": return 0x28;
                case "left": return 0x25;
                case "right": return 0x27;
                case "pause": return 0x13;
                case "scrolllock": return 0x91;
            }
            throw new FormatException("unknown key " + key);
        }
    }
}
