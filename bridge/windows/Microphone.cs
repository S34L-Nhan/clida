// The microphone, through waveIn (winmm): 16 kHz, 16 bits, mono, in buffers of 100 ms; Windows converts
// from what the device records. Open only while recording, so Windows shows its microphone sign only
// then. A thread waits on the driver's event and hands every filled buffer on, in order.

using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Threading;
using Microsoft.Win32;

namespace Clida.Voice
{
    class Microphone
    {
        const uint WaveMapper = 0xFFFFFFFF;
        const uint CallbackEvent = 0x00050000;
        const uint WhdrDone = 0x00000001;
        const int Buffers = 4;

        [StructLayout(LayoutKind.Sequential)]
        struct WaveFormat
        {
            public ushort FormatTag;
            public ushort Channels;
            public uint SamplesPerSec;
            public uint AvgBytesPerSec;
            public ushort BlockAlign;
            public ushort BitsPerSample;
            public ushort Size;
        }

        [StructLayout(LayoutKind.Sequential)]
        struct WaveHeader
        {
            public IntPtr Data;
            public uint BufferLength;
            public uint BytesRecorded;
            public IntPtr User;
            public uint Flags;
            public uint Loops;
            public IntPtr Next;
            public IntPtr Reserved;
        }

        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
        struct WaveInCaps
        {
            public ushort Mid;
            public ushort Pid;
            public uint DriverVersion;
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 32)]
            public string Name;
            public uint Formats;
            public ushort Channels;
            public ushort Reserved;
        }

        [DllImport("winmm.dll")] static extern uint waveInGetNumDevs();
        [DllImport("winmm.dll", CharSet = CharSet.Unicode, EntryPoint = "waveInGetDevCapsW")]
        static extern uint waveInGetDevCaps(UIntPtr device, ref WaveInCaps caps, uint size);
        [DllImport("winmm.dll")] static extern uint waveInOpen(out IntPtr handle, uint device, ref WaveFormat format, IntPtr callback, IntPtr instance, uint flags);
        [DllImport("winmm.dll")] static extern uint waveInPrepareHeader(IntPtr handle, IntPtr header, uint size);
        [DllImport("winmm.dll")] static extern uint waveInUnprepareHeader(IntPtr handle, IntPtr header, uint size);
        [DllImport("winmm.dll")] static extern uint waveInAddBuffer(IntPtr handle, IntPtr header, uint size);
        [DllImport("winmm.dll")] static extern uint waveInStart(IntPtr handle);
        [DllImport("winmm.dll")] static extern uint waveInReset(IntPtr handle);
        [DllImport("winmm.dll")] static extern uint waveInClose(IntPtr handle);

        static readonly uint HeaderSize = (uint)Marshal.SizeOf(typeof(WaveHeader));

        readonly object gate = new object();
        IntPtr handle = IntPtr.Zero;
        IntPtr[] headers;
        AutoResetEvent ready;
        Thread thread;
        volatile bool running;
        int next;
        Action<byte[], int> onData;
        DateTime lastData;

        // The microphones Windows knows, by name (cut at 31 characters by waveIn).
        public static List<string> Devices()
        {
            var names = new List<string>();
            uint count = waveInGetNumDevs();
            for (uint i = 0; i < count; i++)
            {
                var caps = new WaveInCaps();
                if (waveInGetDevCaps(new UIntPtr(i), ref caps, (uint)Marshal.SizeOf(typeof(WaveInCaps))) == 0)
                    names.Add(caps.Name);
            }
            return names;
        }

        // Whether the privacy settings deny desktop apps the microphone (Settings › Privacy › Microphone).
        public static bool Denied()
        {
            const string store = @"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone";
            foreach (var root in new[] { Registry.CurrentUser, Registry.LocalMachine })
            {
                foreach (var path in new[] { store, store + @"\NonPackaged" })
                {
                    using (var key = root.OpenSubKey(path))
                    {
                        if (key != null && string.Equals(key.GetValue("Value") as string, "Deny", StringComparison.OrdinalIgnoreCase))
                            return true;
                    }
                }
            }
            return false;
        }

        public bool Recording { get { return running; } }

        // How long the driver delivered nothing while recording.
        public TimeSpan Silent { get { return running ? DateTime.UtcNow - lastData : TimeSpan.Zero; } }

        // Start recording from the device whose name contains `device` (empty: Windows' default).
        // onData gets each buffer (its bytes, how many), on the recording's thread. Returns null, or an
        // error code of the protocol: mic_denied, mic_missing, mic_error.
        public string Start(string device, Action<byte[], int> data)
        {
            lock (gate)
            {
                StopLocked(false);
                if (Denied())
                    return "mic_denied";
                var names = Devices();
                if (names.Count == 0)
                    return "mic_missing";
                uint id = WaveMapper;
                if (!string.IsNullOrEmpty(device))
                {
                    for (int i = 0; i < names.Count; i++)
                    {
                        if (names[i].IndexOf(device, StringComparison.OrdinalIgnoreCase) >= 0 ||
                            device.IndexOf(names[i], StringComparison.OrdinalIgnoreCase) >= 0)
                        {
                            id = (uint)i;
                            break;
                        }
                    }
                }
                var format = new WaveFormat();
                format.FormatTag = 1;  // PCM
                format.Channels = 1;
                format.SamplesPerSec = Protocol.Rate;
                format.BitsPerSample = 16;
                format.BlockAlign = 2;
                format.AvgBytesPerSec = Protocol.Rate * 2;
                ready = new AutoResetEvent(false);
                uint rc = waveInOpen(out handle, id, ref format, ready.SafeWaitHandle.DangerousGetHandle(), IntPtr.Zero, CallbackEvent);
                if (rc != 0)
                {
                    handle = IntPtr.Zero;
                    ready.Dispose();
                    return rc == 2 || rc == 6 ? "mic_missing" : "mic_error";  // BADDEVICEID, NODRIVER
                }
                onData = data;
                headers = new IntPtr[Buffers];
                for (int i = 0; i < Buffers; i++)
                {
                    var header = new WaveHeader();
                    header.Data = Marshal.AllocHGlobal(Protocol.FrameBytes);
                    header.BufferLength = Protocol.FrameBytes;
                    headers[i] = Marshal.AllocHGlobal((int)HeaderSize);
                    Marshal.StructureToPtr(header, headers[i], false);
                    waveInPrepareHeader(handle, headers[i], HeaderSize);
                    waveInAddBuffer(handle, headers[i], HeaderSize);
                }
                next = 0;
                lastData = DateTime.UtcNow;
                running = true;
                if (waveInStart(handle) != 0)
                {
                    StopLocked(false);
                    return "mic_error";
                }
                thread = new Thread(Loop);
                thread.IsBackground = true;
                thread.Name = "microphone";
                thread.Start();
                return null;
            }
        }

        // Stop; deliver: hand on what was recorded until now (else it is dropped).
        public void Stop(bool deliver)
        {
            lock (gate)
                StopLocked(deliver);
        }

        void StopLocked(bool deliver)
        {
            if (handle == IntPtr.Zero)
                return;
            running = false;
            var loop = thread;
            thread = null;
            if (loop != null && loop != Thread.CurrentThread)
            {
                ready.Set();
                Monitor.Exit(gate);  // the loop takes the lock to deliver
                try { loop.Join(2000); } finally { Monitor.Enter(gate); }
            }
            waveInReset(handle);  // every buffer comes back, the one being filled with what it has
            if (deliver)
                Harvest(false);
            foreach (var header in headers)
            {
                waveInUnprepareHeader(handle, header, HeaderSize);
                var h = (WaveHeader)Marshal.PtrToStructure(header, typeof(WaveHeader));
                Marshal.FreeHGlobal(h.Data);
                Marshal.FreeHGlobal(header);
            }
            waveInClose(handle);
            handle = IntPtr.Zero;
            headers = null;
            ready.Dispose();
            ready = null;
            onData = null;
        }

        void Loop()
        {
            while (running)
            {
                var signal = ready;
                if (signal == null)
                    return;
                try { signal.WaitOne(200); } catch (ObjectDisposedException) { return; }
                lock (gate)
                {
                    if (!running || handle == IntPtr.Zero)
                        return;
                    Harvest(true);
                }
            }
        }

        // The buffers done, in the order they were filled; requeued while recording goes on.
        void Harvest(bool requeue)
        {
            for (int n = 0; n < Buffers; n++)
            {
                IntPtr header = headers[next];
                var h = (WaveHeader)Marshal.PtrToStructure(header, typeof(WaveHeader));
                if ((h.Flags & WhdrDone) == 0)
                    return;
                if (h.BytesRecorded > 0)
                {
                    var bytes = new byte[h.BytesRecorded];
                    Marshal.Copy(h.Data, bytes, 0, bytes.Length);
                    lastData = DateTime.UtcNow;
                    var deliver = onData;
                    if (deliver != null)
                        deliver(bytes, bytes.Length);
                }
                if (requeue)
                {
                    h.Flags &= ~WhdrDone;
                    h.BytesRecorded = 0;
                    Marshal.StructureToPtr(h, header, false);
                    waveInAddBuffer(handle, header, HeaderSize);
                }
                next = (next + 1) % Buffers;
            }
        }
    }
}
