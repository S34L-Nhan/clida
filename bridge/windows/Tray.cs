// The bridge's only face: an icon in the notification area. Its colour says the state (grey: CLIDA
// not reached, green: ready, red: recording, amber: a problem), its tooltip says it in words, its menu
// ends the bridge. Also brings CLIDA's window to the front for the preview.

using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Globalization;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Forms;

namespace Clida.Voice
{
    enum TrayState { Offline, Ready, Recording, Problem }

    class Tray : IDisposable
    {
        [DllImport("user32.dll")] static extern bool DestroyIcon(IntPtr icon);
        [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr window);
        [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr window, int command);
        [DllImport("user32.dll")] static extern bool IsIconic(IntPtr window);
        [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr window);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowText(IntPtr window, StringBuilder text, int max);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr window, StringBuilder text, int max);
        delegate bool EnumProc(IntPtr window, IntPtr param);
        [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc proc, IntPtr param);

        static readonly bool German = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "de";

        readonly NotifyIcon icon = new NotifyIcon();
        readonly ToolStripMenuItem status = new ToolStripMenuItem();
        Icon current;

        public static string T(string de, string en)
        {
            return German ? de : en;
        }

        public Tray(Action quit)
        {
            status.Enabled = false;
            var menu = new ContextMenuStrip();
            menu.Items.Add(status);
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add(T("Beenden", "Quit"), null, delegate { quit(); });
            icon.ContextMenuStrip = menu;
            Show(TrayState.Offline, T("CLIDA nicht erreichbar", "CLIDA not reached"));
            icon.Visible = true;
        }

        public void Show(TrayState state, string text)
        {
            string line = "CLIDA " + T("Spracheingabe", "voice input") + ": " + text;
            status.Text = line;
            icon.Text = line.Length > 63 ? line.Substring(0, 63) : line;
            var old = current;
            current = Draw(state);
            icon.Icon = current;
            if (old != null)
            {
                DestroyIcon(old.Handle);
                old.Dispose();
            }
        }

        public void Tell(string title, string text, bool error)
        {
            icon.ShowBalloonTip(5000, title, text, error ? ToolTipIcon.Warning : ToolTipIcon.Info);
        }

        static Icon Draw(TrayState state)
        {
            Color fill = state == TrayState.Ready ? Color.FromArgb(46, 160, 67)
                       : state == TrayState.Recording ? Color.FromArgb(218, 54, 51)
                       : state == TrayState.Problem ? Color.FromArgb(212, 140, 20)
                       : Color.FromArgb(130, 130, 130);
            int size = SystemInformation.SmallIconSize.Width;
            using (var bitmap = new Bitmap(size, size))
            using (var g = Graphics.FromImage(bitmap))
            {
                g.SmoothingMode = SmoothingMode.AntiAlias;
                g.Clear(Color.Transparent);
                using (var brush = new SolidBrush(fill))
                    g.FillEllipse(brush, 0, 0, size - 1, size - 1);
                // A microphone: a capsule, its stand, its foot.
                float w = size / 16f;
                using (var white = new SolidBrush(Color.White))
                using (var pen = new Pen(Color.White, Math.Max(1f, 1.3f * w)))
                {
                    g.FillRectangle(white, 6.5f * w, 3f * w, 3f * w, 6f * w);
                    g.FillEllipse(white, 6.5f * w, 2f * w, 3f * w, 2.5f * w);
                    g.FillEllipse(white, 6.5f * w, 7.5f * w, 3f * w, 2.5f * w);
                    g.DrawArc(pen, 4.8f * w, 5f * w, 6.4f * w, 6f * w, 0, 180);
                    g.DrawLine(pen, 8f * w, 11f * w, 8f * w, 13f * w);
                    g.DrawLine(pen, 6f * w, 13.2f * w, 10f * w, 13.2f * w);
                }
                return Icon.FromHandle(bitmap.GetHicon());
            }
        }

        // CLIDA's window: an Edge or Chrome app window titled "CLIDA" or "(n) CLIDA". False if none.
        public static bool FocusClida()
        {
            IntPtr found = IntPtr.Zero;
            EnumWindows(delegate (IntPtr window, IntPtr param)
            {
                if (!IsWindowVisible(window))
                    return true;
                var title = new StringBuilder(256);
                var kind = new StringBuilder(256);
                GetWindowText(window, title, title.Capacity);
                GetClassName(window, kind, kind.Capacity);
                string t = title.ToString();
                if (kind.ToString().StartsWith("Chrome_WidgetWin") && (t == "CLIDA" || t.EndsWith(") CLIDA")))
                {
                    found = window;
                    return false;
                }
                return true;
            }, IntPtr.Zero);
            if (found == IntPtr.Zero)
                return false;
            if (IsIconic(found))
                ShowWindow(found, 9);  // SW_RESTORE
            return SetForegroundWindow(found);
        }

        public void Dispose()
        {
            icon.Visible = false;
            icon.Dispose();
            if (current != null)
            {
                DestroyIcon(current.Handle);
                current.Dispose();
            }
        }
    }
}
