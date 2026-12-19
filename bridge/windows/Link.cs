// The connection to the CLIDA server: a WebSocket to ws://127.0.0.1:<port>/ws/voice/bridge with
// the bridge's token, hello and welcome, pings both ways, and a new attempt after it breaks (half a
// second, then doubling up to ten, with a little chance in it). It gives up for good when the
// server refuses the token (403: a new bridge with the right one will come), when no version fits
// (4001), when another bridge took over (4002), when the server says bye, or after ten minutes
// without reaching it.

using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Net.WebSockets;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace Clida.Voice
{
    class Link
    {
        static readonly TimeSpan GiveUpAfter = TimeSpan.FromMinutes(10);
        const int PingEveryMs = 15000;
        const int SilenceMaxMs = 45000;
        const int ConnectTimeoutMs = 10000;

        readonly Uri url;
        readonly string token;
        readonly Random random = new Random();
        volatile bool stopping;
        volatile bool up;
        volatile bool reached;  // this attempt got its welcome
        ClientWebSocket socket;
        BlockingCollection<Tuple<bool, byte[]>> outbox;
        DateTime lastHeard;

        public event Action<Dictionary<string, object>> Welcome;  // connected; the welcome message
        public event Action<Dictionary<string, object>> Message;  // every other message
        public event Action<string> Lost;  // the connection broke; a new attempt follows
        public event Action<string> Ended;  // it gives up for good: the reason

        public Link(Uri url, string token)
        {
            this.url = url;
            this.token = token;
        }

        public bool Up { get { return up; } }

        public void Start()
        {
            var thread = new Thread(Run);
            thread.IsBackground = true;
            thread.Name = "link";
            thread.Start();
        }

        public void Stop()
        {
            stopping = true;
            var current = socket;
            if (current != null)
            {
                try { current.Abort(); } catch (Exception) { }
            }
        }

        public void Send(Dictionary<string, object> message)
        {
            Enqueue(true, Encoding.UTF8.GetBytes(Protocol.Encode(message)));
        }

        public void SendBinary(byte[] frame)
        {
            Enqueue(false, frame);
        }

        void Enqueue(bool text, byte[] data)
        {
            var queue = outbox;
            if (queue == null || !Up)
                return;  // not connected: a message for a connection that is gone means nothing to the next
            try { queue.Add(Tuple.Create(text, data)); } catch (InvalidOperationException) { }
        }

        void Run()
        {
            DateTime lastUp = DateTime.UtcNow;
            int delayMs = 500;
            while (!stopping)
            {
                string why = Session();
                if (stopping)
                    break;
                if (why.StartsWith("end:"))
                {
                    Fire(Ended, why.Substring(4));
                    return;
                }
                if (reached)
                {
                    lastUp = DateTime.UtcNow;
                    delayMs = 500;
                    reached = false;
                }
                Fire(Lost, why);
                if (DateTime.UtcNow - lastUp > GiveUpAfter)
                {
                    Fire(Ended, "unreachable");
                    return;
                }
                Thread.Sleep(delayMs + random.Next(250));
                delayMs = Math.Min(delayMs * 2, 10000);
            }
        }

        // One connection, from connecting to its end. Returns why it ended; "end:..." for good.
        string Session()
        {
            var ws = new ClientWebSocket();
            ws.Options.SetRequestHeader("Authorization", "Bearer " + token);
            ws.Options.KeepAliveInterval = TimeSpan.Zero;  // the pings below do it, and notice a dead server
            socket = ws;
            var queue = new BlockingCollection<Tuple<bool, byte[]>>();
            Timer pinger = null;
            try
            {
                try
                {
                    if (!ws.ConnectAsync(url, CancellationToken.None).Wait(ConnectTimeoutMs))
                        return "connect timed out";
                }
                catch (AggregateException e)
                {
                    if (Refused(e))
                        return "end:refused";
                    return "cannot connect";
                }
                SendNow(ws, Protocol.Message("hello", "protocol", Protocol.Version, "min", Protocol.MinVersion,
                                             "os", Protocol.OsName(),
                                             "version", Protocol.BridgeVersion, "caps", new[] { "hotkey", "mic" }));
                var welcome = Receive(ws, ConnectTimeoutMs);
                if (welcome == null)
                    return Closed(ws, "no welcome");
                string type = Protocol.GetString(welcome, "type", "");
                if (type == "error" && Protocol.GetString(welcome, "code", "") == "protocol_unsupported")
                    return "end:unsupported " + Protocol.GetString(welcome, "message", "");
                if (type != "welcome")
                    return Closed(ws, "no welcome");
                outbox = queue;
                lastHeard = DateTime.UtcNow;
                up = reached = true;
                var sender = new Thread(() => Pump(ws, queue));
                sender.IsBackground = true;
                sender.Name = "link-send";
                sender.Start();
                pinger = new Timer(_ => Ping(ws), null, PingEveryMs, PingEveryMs);
                Fire(Welcome, welcome);
                while (!stopping)
                {
                    var message = Receive(ws, Timeout.Infinite);
                    if (message == null)
                        return Closed(ws, "closed");
                    lastHeard = DateTime.UtcNow;
                    string kind = Protocol.GetString(message, "type", "");
                    if (kind == "ping")
                        Send(Protocol.Message("pong"));
                    else if (kind == "bye")
                    {
                        string reason = Protocol.GetString(message, "reason", "");
                        if (reason == "shutdown" || reason == "disabled")
                            return "end:" + reason;
                    }
                    else if (kind != "pong")
                        Fire(Message, message);
                }
                return "stopped";
            }
            catch (Exception e)
            {
                return "broken: " + e.GetType().Name;
            }
            finally
            {
                up = false;
                if (pinger != null)
                    pinger.Dispose();
                queue.CompleteAdding();
                outbox = null;
                try { ws.Abort(); } catch (Exception) { }
                ws.Dispose();
                socket = null;
            }
        }

        string Closed(ClientWebSocket ws, string fallback)
        {
            if (!ws.CloseStatus.HasValue)
                return fallback;
            int code = (int)ws.CloseStatus.Value;
            if (code == Protocol.CloseUnsupported)
                return "end:unsupported " + ws.CloseStatusDescription;
            if (code == Protocol.CloseReplaced)
                return "end:replaced";
            if (code == 1000 && ws.CloseStatusDescription == "disabled")
                return "end:disabled";
            if (code == 1001)
                return "end:shutdown";
            return "closed " + code + " " + ws.CloseStatusDescription;
        }

        static bool Refused(Exception e)
        {
            for (Exception inner = e; inner != null; inner = inner.InnerException)
            {
                var web = inner as WebException;
                var response = web == null ? null : web.Response as HttpWebResponse;
                if (response != null && response.StatusCode == HttpStatusCode.Forbidden)
                    return true;
                var aggregate = inner as AggregateException;
                if (aggregate != null)
                    foreach (var each in aggregate.InnerExceptions)
                        if (Refused(each))
                            return true;
            }
            return false;
        }

        void Ping(ClientWebSocket ws)
        {
            if ((DateTime.UtcNow - lastHeard).TotalMilliseconds > SilenceMaxMs)
            {
                try { ws.Abort(); } catch (Exception) { }
                return;
            }
            Send(Protocol.Message("ping"));
        }

        static void SendNow(ClientWebSocket ws, Dictionary<string, object> message)
        {
            var data = Encoding.UTF8.GetBytes(Protocol.Encode(message));
            ws.SendAsync(new ArraySegment<byte>(data), WebSocketMessageType.Text, true, CancellationToken.None).Wait();
        }

        static void Pump(ClientWebSocket ws, BlockingCollection<Tuple<bool, byte[]>> queue)
        {
            try
            {
                foreach (var item in queue.GetConsumingEnumerable())
                {
                    var kind = item.Item1 ? WebSocketMessageType.Text : WebSocketMessageType.Binary;
                    ws.SendAsync(new ArraySegment<byte>(item.Item2), kind, true, CancellationToken.None).Wait();
                }
            }
            catch (Exception)
            {
                try { ws.Abort(); } catch (Exception) { }  // the reader ends the session
            }
        }

        // The next text message; null when the socket closed, broke or (timeout) stayed silent.
        static Dictionary<string, object> Receive(ClientWebSocket ws, int timeoutMs)
        {
            var buffer = new byte[16384];
            using (var data = new MemoryStream())
            {
                while (true)
                {
                    Task<WebSocketReceiveResult> task = ws.ReceiveAsync(new ArraySegment<byte>(buffer), CancellationToken.None);
                    if (!task.Wait(timeoutMs))
                        return null;
                    WebSocketReceiveResult result = task.Result;
                    if (result.MessageType == WebSocketMessageType.Close)
                        return null;
                    data.Write(buffer, 0, result.Count);
                    if (data.Length > 65536)
                        return null;
                    if (!result.EndOfMessage)
                        continue;
                    if (result.MessageType != WebSocketMessageType.Text)
                    {
                        data.SetLength(0);
                        continue;  // the server sends no binary frames
                    }
                    var message = Protocol.Parse(Encoding.UTF8.GetString(data.ToArray()));
                    if (message != null)
                        return message;
                    data.SetLength(0);
                }
            }
        }

        static void Fire<T>(Action<T> handler, T value)
        {
            if (handler == null)
                return;
            try { handler(value); } catch (Exception) { }
        }
    }
}
