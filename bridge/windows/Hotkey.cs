// The global hotkey, registered with Windows (RegisterHotKey): Windows tells this bridge when the
// combination is pressed, wherever the focus is, and nothing about any other key. No keyboard hook.
// Letting go is noticed by asking for the state of this one key (GetAsyncKeyState) while it is held.

using System;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace Clida.Voice
{
    class HotkeyWindow : NativeWindow, IDisposable
    {
        const int WmHotkey = 0x0312;
        const uint ModNoRepeat = 0x4000;
        const int Id = 0x4C44;

        [DllImport("user32.dll", SetLastError = true)] static extern bool RegisterHotKey(IntPtr window, int id, uint modifiers, uint key);
        [DllImport("user32.dll")] static extern bool UnregisterHotKey(IntPtr window, int id);
        [DllImport("user32.dll")] static extern short GetAsyncKeyState(int key);

        readonly Timer poll = new Timer();
        bool registered;
        bool held;
        uint key;

        public event Action Down;
        public event Action Up;

        public HotkeyWindow()
        {
            var cp = new CreateParams();
            cp.Parent = new IntPtr(-3);  // HWND_MESSAGE: a window for messages only, never shown
            CreateHandle(cp);
            poll.Interval = 15;
            poll.Tick += delegate
            {
                if ((GetAsyncKeyState((int)key) & 0x8000) != 0)
                    return;
                poll.Stop();
                held = false;
                if (Up != null) Up();
            };
        }

        public string Current { get; private set; }

        // Register text (as the settings hold it). Returns the protocol's state: registered, taken
        // (another program has it), invalid (not a key this bridge can register).
        public string Register(string text)
        {
            Unregister();
            Protocol.Hotkey hotkey;
            try
            {
                hotkey = Protocol.ParseHotkey(text);
            }
            catch (FormatException)
            {
                return "invalid";
            }
            if (!RegisterHotKey(Handle, Id, hotkey.Modifiers | ModNoRepeat, hotkey.Key))
                return "taken";
            registered = true;
            key = hotkey.Key;
            Current = hotkey.Normal;
            return "registered";
        }

        public void Unregister()
        {
            if (registered)
                UnregisterHotKey(Handle, Id);
            registered = false;
            Current = null;
            if (held)
            {
                poll.Stop();
                held = false;
                if (Up != null) Up();
            }
        }

        protected override void WndProc(ref Message m)
        {
            if (m.Msg == WmHotkey && m.WParam.ToInt32() == Id && !held)
            {
                held = true;
                poll.Start();
                if (Down != null) Down();
            }
            base.WndProc(ref m);
        }

        public void Dispose()
        {
            Unregister();
            poll.Dispose();
            DestroyHandle();
        }
    }
}
