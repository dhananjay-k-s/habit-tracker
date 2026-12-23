# Starting, stopping and checking the server

Life Manager's server runs on the Windows laptop. The iPhone and the browsers only work while
it runs. Normally you never touch it: it starts by itself when you sign in to Windows, and a
check every 5 minutes starts it again if it stopped. This page is for when something seems
wrong, or when you want to stop it.

## The easy way: `server.cmd`

In the project folder there is a file called **`server.cmd`**. **Double-click it.** A window
opens, says whether the server is running, and offers a menu:

```
  RUNNING - the server is answering.

  Address               https://your-laptop.local:8443
  Server program        running since 2026-12-23 07:55
  Port 8443 (phone)     open
  Automatic start       on (at sign-in, and checked every 5 minutes)
  Log                   data\server.log

  1  Start     2  Stop     3  Restart     4  Show the log     Enter  Close
  Choose:
```

Type a number and press Enter. Press Enter on its own to close the window.

## Typing it instead

Open PowerShell or Command Prompt in the project folder and type one of these:

| Command | What it does |
| --- | --- |
| `.\server status` | Says whether the server is running and answering, and if not, why, and what to type to fix it |
| `.\server start` | Starts the server. Does nothing if it is already running. Also turns automatic start back on |
| `.\server stop` | Stops the server, and pauses automatic start so it stays stopped |
| `.\server restart` | Stops it and starts it again: the fix for almost anything |
| `.\server log` | Shows the last 30 lines of the log, with problems in red |

`status` ends with exit code 0 when the server answers and 1 when it doesn't, so other scripts
can use it.

## What the status means

| Status | Meaning | What to do |
| --- | --- | --- |
| **RUNNING** | The server is running and answers. | Nothing. If the phone still can't reach it, see "Still not working" below |
| **STOPPED** | The server is not running: it was stopped, or Windows has just started. | `.\server start` |
| **STUCK** | The server program runs but doesn't answer. | `.\server restart` |

The other lines:
- **Address:** what to open on the iPhone or in a browser.
- **Server program:** when the running server started.
- **Port 8443 (phone):** whether the laptop is accepting connections from the phone.
- **Automatic start:**
  - **on:** the server starts when you sign in, and every 5 minutes Windows starts it if it
    isn't running.
  - **paused:** you ran `stop`. It stays stopped, even after a reboot, until you run `start`
    or `restart`.
  - **not installed:** run `scripts\install-autostart.ps1` once.
- **Problems:** while the server runs, any errors since it started. When it's down, the last
  errors in the log.

## Stopping it on purpose

`.\server stop` stops the server and pauses automatic start, so the 5-minute check doesn't start
it again behind your back. It stays stopped across reboots. `.\server start` (or `restart`)
turns automatic start back on.

While it is stopped, the iPhone widget shows `Offline · last data …`. Ticks and changes can't
be saved, and Apple Reminders waits; everything catches up once the server is back.

## Still not working?

If the status says RUNNING but the iPhone can't connect:
- Check the phone is on the same Wi-Fi as the laptop.
- Check the laptop isn't asleep. The server can't answer while it sleeps.
- If the Wi-Fi is new or was changed, Windows may treat it as Public. Run
  `scripts\setup-firewall.ps1`.
- See "Troubleshooting" in the README for certificate and token problems.

If it says STUCK or STOPPED and `restart` doesn't fix it, look at `.\server log`. Problems are
shown in red. The full log is `data\server.log`; older parts are `server.log.1` to `.3`.

## How it keeps itself running

- The server is started by the Windows scheduled task **"Life Manager server"**. The task
  runs `scripts\run-server.ps1 -KeepAlive`, hidden, which starts the server again 10 seconds
  after any crash.
- The task also runs every 5 minutes. When the server is already running, Windows ignores
  that run, so it only matters if everything had stopped.
- The server watches its own port. Windows sometimes closes it after a phone drops a
  connection in the middle of connecting (`WinError 64` and `Accept failed on a socket` in
  the log). The program kept running without answering, so neither check above noticed:
  that is what "STUCK" was. Since 2026-12-23 the server notices within 5 seconds, logs
  `The public port 8443 stopped listening`, and opens the port again. If it can't, it exits,
  and the keep-alive loop starts a fresh one.

`server.cmd` runs `scripts\server.ps1`, which uses `scripts\restart-server.ps1` to stop and
start. The older scripts still work.
