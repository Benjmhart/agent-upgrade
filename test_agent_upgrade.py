# python3 test_agent_upgrade.py: the logic without herdr (memory, lost, resume commands, flag cleaning)
import json, os, subprocess, sys, tempfile, time
os.environ["HERDR_PLUGIN_STATE_DIR"] = tempfile.mkdtemp()
import agent_upgrade as au

assert au.clean("claude", ["--resume", "abc", "--permission-mode", "auto", "-c"]) == ["--permission-mode", "auto"]
assert au.clean("claude", ["--resume=abc", "--model", "opus"]) == ["--model", "opus"]
assert au.clean("pi", ["--session", "x", "-n", "work"]) == ["-n", "work"]
assert au.resume_cmd({"agent": "claude", "session": "s1", "flags": ["--permission-mode", "auto"]}) == "claude --resume s1 --permission-mode auto"
assert au.resume_cmd({"agent": "pi", "session": "s2"}) == "pi --session s2"
assert au.resume_cmd({"agent": "gemini", "session": "s3"}) is None and au.resume_cmd({"agent": "claude"}) is None

mem = {"t1": {"agent": "claude", "session": "a", "pane": "w1:p1"},   # still running
       "t2": {"agent": "claude", "session": "b", "pane": "w2:p1"},   # exited, terminal still there: lost
       "t3": {"agent": "pi", "session": "c", "pane": "w3:p1"}}      # pane closed: forgotten
panes = [{"pane_id": "w1:p1", "terminal_id": "t1"}, {"pane_id": "w2:p9", "terminal_id": "t2"}]
agents = [{"pane_id": "w1:p1", "terminal_id": "t1"}]
out = au.lost(mem, panes, agents)
assert [(t, p) for t, _, p in out] == [("t2", "w2:p9")], out   # found by terminal, at its pane id now
assert "t3" not in mem and "t1" in mem
au.save(mem); assert au.load() == mem
_m = dict(mem); assert au.lost(_m, [], []) == [] and _m == mem   # herdr still starting, no pane yet: nothing forgotten
# the popup: what `remember` saved while it stood open stays; an agent that came back is not typed into; herdr's errors
# (several lines) don't end it; the selected row is in view
import curses, types
class Scr:
    def __init__(s, keys): s.keys, s.drawn = list(keys), []
    def getmaxyx(s): return 6, 80
    def addnstr(s, y, x, text, n, attr=0):
        if "\n" in text or y > 5: raise curses.error
        s.drawn.append((text[:n], attr))
    def getch(s):
        k = s.keys.pop(0)
        return ord(k) if isinstance(k, str) else k() or ord("r")
    def erase(s): s.drawn.clear()
    refresh = lambda s: None
_o = {k: getattr(au, k) for k in ("herdr", "run")}; _cu = curses.curs_set, curses.use_default_colors
curses.curs_set, curses.use_default_colors = lambda n: None, lambda: None
live, typed = [], []
def _herdr(*a, **k):
    if live == "down": raise RuntimeError("herdr:\nno server")
    return {"panes": [{"pane_id": f"p{i}", "terminal_id": f"T{i}"} for i in range(8)], "agents": [{"terminal_id": x} for x in live], "workspaces": []}
au.herdr, au.run = _herdr, lambda *a, **k: typed.append(a) or ""
many = {f"T{i}": {"agent": "claude", "session": f"s{i}", "pane": f"p{i}"} for i in range(6)}
try:
    au.save(many)
    def late(): m_ = au.load(); m_["T7"] = {"agent": "claude", "session": "s7", "pane": "p7"}; live.append("T7"); au.save(m_)
    class Late(Scr):   # remembered while the popup waits for a key, then x
        def getch(s):
            if len(s.keys) == 2: late()
            return super().getch()
    au.ui(Late("xq"))
    assert "T0" not in au.load() and "T7" in au.load(), au.load()
    class Back(Scr):
        def getch(s):
            if len(s.keys) == 2: live.append("T1")
            return super().getch()
    au.ui(Back("\nq")); assert not typed, typed
    s = Scr("jjjq"); s.erase = lambda: s.drawn.clear(); au.ui(s)
    assert any("s5" in x and at == curses.A_REVERSE for x, at in s.drawn), s.drawn   # 4 lost, 3 rows
    live = "down"; s = Scr("q"); au.ui(s); assert any("no server" in x for x, _ in s.drawn), s.drawn
finally:
    curses.curs_set, curses.use_default_colors = _cu
    for k, v in _o.items(): setattr(au, k, v)
# --- upgrade (the claude-restart port): the pure parts
import json, time
kb = {"bindings": [{"context": "Chat", "bindings": {"enter": "chat:newline", "alt+enter": "chat:submit", "shift+enter": "chat:submit", "ctrl+enter": "chat:submit"}},
                    {"context": "Autocomplete", "bindings": {"alt+enter": "autocomplete:accept"}}]}
assert au.keybindings(kb) == ("alt+enter", "alt+enter")   # alt+enter: an attach viewer drops ctrl+enter
assert au.keybindings({}) == ("tab", "enter") and au.keybindings([]) == ("tab", "enter")
assert au.keybindings({"bindings": [{"context": "Chat", "bindings": {"ctrl+enter": "chat:newline", "shift+enter": "chat:submit"}}]}) == ("tab", "shift+enter")
# the first Chat block that binds a key decides it: a later block's chat:submit does not count
assert au.keybindings({"bindings": [{"context": "Chat", "bindings": {"ctrl+enter": "chat:newline"}}, {"context": "Chat", "bindings": {"ctrl+enter": "chat:submit"}}]})[1] == "enter"

RULE = "\x1b[0m\x1b[38;2;189;147;249m" + "─" * 40 + " docs-site 🐺 ─\x1b[0m\r"
RULE2 = "\x1b[0m\x1b[38;2;189;147;249m" + "─" * 60 + "\x1b[0m\r"
STATUS = "  \x1b[0m\x1b[1m\x1b[38;5;3mINSERT\x1b[0m · ctx 68%\r"
scr = lambda *box: "\n".join(["old " + "─" * 3, RULE2, "\x1b[0m✻ Baked for 9s\x1b[0m\r", RULE, *box, RULE2, STATUS])
assert au.box_text(scr("❯ \r")) == []                                   # empty: prompt mark + NBSP
assert au.box_text(scr("❯ \x1b[2mpush it\x1b[0m\r")) == []             # dim suggestion is not a draft
assert au.box_text(scr("❯ fix the \x1b[1mbug\x1b[0m\r", "  and this\r")) == ["fix the bug", "and this"]
assert au.box_text(scr("❯ /restart\r", "/restart\r")) == ["/restart", "/restart"]
assert au.box_text("no rules here") == [] and au.box_text(RULE2 + "\nabove only") == []
assert au.box_text("draft\n" + RULE2) == ["draft"]                         # one rule: everything above it (as the chore)

menu = "\n".join(["  ⎿ hi\r", "   /review   Review a PR\r", "  ❯ /restart   Restart Claude Code\r", "    /resume\r", "─" * 9 + "\r", "❯ /restart\r", "─" * 9 + "\r", "  INSERT"])
assert au.menu_sel(menu) == "/restart"
assert au.menu_sel(menu.replace("❯ /restart   R", "❯ /deep-research R")) == "/deep-research"
assert au.menu_sel("  ❯ /restart\n" + "─" * 9) == ""                         # under two rules: nothing (as the chore)
assert au.menu_sel("\n".join(["  ❯ /restart"] + ["x"] * 20 + ["─", "❯", "─"])) == ""   # only the 19 lines above the box
assert au.rc_menu_sel("  ❯ /remote-control  Connect\n─\n❯ /remote-control\n─") == "/remote-control"

j = lambda role, *c: json.dumps({"message": {"role": role, "content": list(c)}})
wake = lambda **i: {"type": "tool_use", "name": "ScheduleWakeup", "input": i}
text = lambda t: {"type": "text", "text": t}
ls = au.loop_state_lines
assert ls([]) == "none" and ls(["not json", j("user", "plain")]) == "none"
assert ls([j("assistant", wake(prompt="/loop /babysit-prs", delaySeconds=60))]) == "active /loop /babysit-prs"
assert ls([j("assistant", wake(prompt="<<autonomous-loop>> go"))]) == "active /loop"
assert ls([j("assistant", wake(prompt="/loop x")), j("assistant", wake(stop=True))]) == "none"
assert ls([j("assistant", {"type": "tool_use", "name": "CronCreate", "input": {"cron": "*/5 * * * *"}})]) == "active"
assert ls([j("assistant", {"type": "tool_use", "name": "CronCreate", "input": {"durable": True}})]) == "none"
assert ls([j("assistant", wake(prompt="/loop a")), j("assistant", text("done.\nRESTART-READY /loop /babysit-prs lane-2`"))]) == "ready /loop /babysit-prs lane-2"
assert ls([j("user", text("RESTART-READY /loop x"))]) == "none"               # only the agent's own reply counts
assert ls([j("assistant", text("RESTART-READY /loopy"))]) == "none"
# a one-shot reminder is no loop; CronDelete ends one; a bare RESTART-READY (no loop) is ready
assert ls([j("assistant", {"type": "tool_use", "name": "CronCreate", "input": {"recurring": False}})]) == "none"
cron = j("assistant", {"type": "tool_use", "name": "CronCreate", "input": {}})
assert ls([cron]) == "active"
assert ls([cron, j("assistant", {"type": "tool_use", "name": "CronDelete", "input": {"id": "x"}})]) == "none"
assert ls([j("assistant", text("done.\nRESTART-READY"))]) == "ready"
# asked again after its READY (refused for background work): wait for a new READY; a first ask keeps a loop
ready = j("assistant", text("RESTART-READY /loop /x"))
again = json.dumps({"message": {"role": "user", "content": "[agent-upgrade] /restart was refused: ..."}})
assert ls([ready, again]) == "none"
assert ls([ready, again, j("assistant", text("RESTART-READY /loop /x"))]) == "ready /loop /x"
assert ls([j("assistant", wake(prompt="/loop a")), again]) == "active /loop a"
assert ls([ready, json.dumps({"message": {"role": "user", "content": "thanks"}})]) == "ready /loop /x"

assert au.shell_why("   30 /bin/zsh -c source shell-snapshots/x\n  400 /bin/zsh -c source shell-snapshots/y\n") == "a shell running 6 min"
assert au.shell_why("  400 node mcp-server\n   99 zsh shell-snapshots/a\n") == ""
d = tempfile.mkdtemp(); now = time.time()
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t))
def agent(name, start, mtime):
    p = os.path.join(d, name); open(p, "w").write(json.dumps({"timestamp": iso(start)}, separators=(",", ":")) + "\n"); os.utime(p, (mtime, mtime))  # compact, as Claude Code writes it
agent("agent-a.jsonl", now - 600, now - 300)    # finished writing 5 min ago: not in flight
agent("agent-b.jsonl", now - 60, now)           # started 1 min ago: light
assert au.subagent_why(d, now) == ""
agent("agent-c.jsonl", now - 400, now - 10)     # started ~6 min ago, still writing: substantial
assert au.subagent_why(d, now) == "a subagent working 6 min", au.subagent_why(d, now)
assert au.subagent_why(os.path.join(d, "missing"), now) == ""

# resume flags: the session's own, minus its old session choice; quoted for the shell
argv = ["--resume", "abc", "--permission-mode", "auto", "-c", "--name", "a b", "--session-id=x"]
assert au.resume_cmd({"agent": "claude", "session": "s9", "flags": au.clean("claude", argv)}) == "claude --resume s9 --permission-mode auto --name 'a b'"
print("ok")

# refused(): the refusal under the LAST `❯ /restart`, however many times Claude redrew it in place
scr = "● done\n❯ /restart\n  ⎿  Can't restart while work is running in the background\n\n❯ /restart\n  ⎿  Can't restart while work is running in the background\n─────\n❯ \n"
assert "work is running" in au.refused(scr)
assert au.refused("❯ /restart\n  ⎿  Can't restart while x\n❯ /restart\n  ⎿  Successfully updated from 2.1.328 to version 2.1.329\n") == ""
assert au.refused("no command here\n") == ""
# holders(): this process's own children, with age and the eval'd command's head
import subprocess as _sp
_c = _sp.Popen(["bash", "-c", "eval 'sleep 30'"])
try:
    import time as _t; _t.sleep(0.3)
    h_ = au.holders(os.getpid())
    assert f"pid {_c.pid} (0 min)" in h_ and "sleep 30" in h_, h_
finally:
    _c.kill()
print("ok")
# agent view (claude agents, 2.1.330): never typed into
bx = lambda *b: "\n".join([RULE, *b, RULE2, STATUS])
AV = "\n".join(["❯ Needs input", "  ✻ billing-api   press Start", RULE2, "❯ describe a task for a new session\r", RULE2,
                "  enter to collapse · ctrl+x to remove all · ? for shortcuts"])
assert au.agent_view(AV) and not au.agent_view(bx("❯ \r"))
au.screen = lambda pane, ansi=False: AV
assert au.untypable("w1:p1").startswith("it shows Claude's agent view")
assert au.say("w1:p1", "/restart")[0] is False and au.rc_slash("w1:p1") is False
au.screen = lambda pane, ansi=False: bx("❯ accept the flagged choices\r")
assert au.untypable("w1:p1") == "draft in box: 'accept the flagged choices'"
assert au.say("w1:p1", "hello") == (False, "draft in box: 'accept the flagged choices'")
au.screen = lambda pane, ansi=False: bx("❯ \r")
au.h = lambda *a, **k: (False, "")   # no herdr here: not blocked
assert au.untypable("w1:p1") == ""
print("ok")

# --- agent-upgrade 0.1: tmux keys, the session hook's record, setup's units, status from the record
assert [au.tmux_key(k) for k in ("enter", "c-c", "ctrl+enter", "up", "tab", "escape", "shift+enter")] == \
    ["Enter", "C-c", "C-Enter", "Up", "Tab", "Escape", "S-Enter"]
assert au.tmux("%3") and not au.tmux("w1:p2")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "hooks"))
import record
r = record.update({}, "start", {"session_id": "s1", "cwd": "/x"})
assert r["state"] == "idle" and r["session"] == "s1"
r = record.update(r, "prompt", {"prompt": "/loop 5m /check"})
assert r["state"] == "working" and r["loop"] == "/loop 5m /check"
r = record.update(r, "prompt", {"prompt": "hello"})
assert r["loop"] == "/loop 5m /check"                      # a later prompt keeps the loop
assert record.update(r, "stop", {})["state"] == "idle"
assert record.update(r, "prompt", {"prompt": "/loop stop"})["loop"] is None
for _p, _s in (("/remote-control", "idle"), ("/model opus", "idle"), ("/model-review x", "working"), ("", "working")):   # the first two agent-upgrade types: no turn
    assert record.update({"state": "idle"}, "prompt", {"prompt": _p})["state"] == _s, _p
assert record.update({"state": "working"}, "prompt", {"prompt": "/model opus"})["state"] == "working"   # typed mid-turn
_st = au.CR_STATE
try:
    au.CR_STATE = tempfile.mkdtemp()
    f = au.setup("systemd", write=False)
    svc = next(v for k, v in f.items() if k.endswith(".service"))
    assert "ExecStart=" in svc and svc.rstrip().endswith(" once") and "Environment=PATH=" in svc
    assert "OnCalendar=*:0/10" in next(v for k, v in f.items() if k.endswith(".timer"))
    plist = next(v for k, v in au.setup("launchd", write=False).items() if k.endswith(".plist"))
    _saved = {k: os.environ.pop(k) for k in au.SETTINGS if k in os.environ}
    os.environ["AGENT_UPGRADE_TELL"] = "/x/orchestrator"   # herdr's startup entry gets its settings from the saved file
    assert au.setup("herdr", write=False) == {au.CONF: "AGENT_UPGRADE_TELL=/x/orchestrator\n"}
    del os.environ["AGENT_UPGRADE_TELL"]; os.environ.update(_saved)
    _env = dict(os.environ, XDG_CONFIG_HOME=au.CR_STATE); _env.pop("AGENT_UPGRADE_STATE", None)
    os.makedirs(os.path.join(au.CR_STATE, "agent-upgrade"))
    open(os.path.join(au.CR_STATE, "agent-upgrade", "env"), "w").write("AGENT_UPGRADE_STATE=/x/st\nPATH=/evil\n")
    out = subprocess.run([sys.executable, "-c", "import agent_upgrade as a, os; print(a.CR_STATE, os.environ['PATH'] != '/evil')"],
                         env=_env, capture_output=True, text=True, cwd=os.path.dirname(os.path.abspath(au.__file__))).stdout
    assert out.split() == ["/x/st", "True"], out
    # the hook writes where the passes read: the saved folder too, not only the environment's
    open(os.path.join(au.CR_STATE, "agent-upgrade", "env"), "w").write(f"AGENT_UPGRADE_STATE={au.CR_STATE}/saved\n")
    subprocess.run([sys.executable, "-c", "import sys, os; sys.path.insert(0, 'hooks'); import record; "
                    "record.claude_pid = lambda: os.getpid(); record.main('start')"], input='{"session_id": "s9"}', check=True,
                   env=dict(_env, XDG_STATE_HOME=au.CR_STATE + "/default"), text=True, cwd=os.path.dirname(os.path.abspath(au.__file__)))
    assert len(os.listdir(os.path.join(au.CR_STATE, "saved", "sessions"))) == 1
    assert os.path.exists(os.path.join(au.CR_STATE, "saved", "current", "agent_upgrade.py"))
    assert "<integer>600</integer>" in plist and "<string>once</string>" in plist
    try:
        au.setup("cron", write=False); assert False
    except RuntimeError:
        pass
    _conf, _hb = au.CONF, au.HERDR   # a command that failed is said, and the exit code with it
    au.CONF, au.HERDR = os.path.join(au.CR_STATE, "c", "env"), "/no/such/herdr"
    try:
        au.setup("herdr"); raise AssertionError("a failed setup passed")
    except RuntimeError as x:
        assert "plugin link" in str(x), x
    finally:
        au.CONF, au.HERDR = _conf, _hb
    au.RECORDS = os.path.join(au.CR_STATE, "sessions"); os.makedirs(au.RECORDS)
    open(os.path.join(au.RECORDS, "42.json"), "w").write('{"state": "working"}')
    _cp = au.claude_pid
    au.claude_pid = lambda pane: "42"
    assert au.status("%1") == "working"
    au.claude_pid = lambda pane: "43"
    assert au.status("%1") == ""                           # tmux, no record: unknown, so it waits
    au.claude_pid = _cp
finally:
    au.CR_STATE = _st

# after RESTART-READY, the session's leftover Bash-tool shells (and their children) are found, to be named
# back to the agent (never killed)
kid = subprocess.Popen(["sh", "-c", ": shell-snapshots; sleep 60 & wait"])
time.sleep(0.3)
assert str(kid.pid) in au.own_shells(os.getpid()) and len(au.own_shells(os.getpid())) == 2   # the shell and its sleep
assert "shell-snapshots" in au.holders(os.getpid())
assert "these shells" in au.LEFT % ("these shells of yours are still running: x", "them")
kid.kill(); kid.wait()
os.system(f"pkill -P {kid.pid} 2>/dev/null")
time.sleep(0.3)
plain = subprocess.Popen(["sleep", "60"])   # not a Bash-tool shell: left alone
assert au.own_shells(os.getpid()) == []
plain.kill(); plain.wait()

# a pane that shows a daemon background session (agent view's attach) is recognised
_c = au.CLAUDE
try:
    au.CLAUDE = tempfile.mkdtemp()
    os.makedirs(os.path.join(au.CLAUDE, "daemon", "attach-journal"))
    start = open(f"/proc/{os.getpid()}/stat").read().rsplit(") ", 1)[1].split()[19]
    json.dump({"workers": {"8711": {"cwd": os.getcwd()}, "b842": {"cwd": "/elsewhere"}}},
              open(os.path.join(au.CLAUDE, "daemon", "roster.json"), "w"))
    assert au.viewing(os.getpid()) == ""
    json.dump({"pid": os.getpid(), "procStart": start}, open(os.path.join(au.CLAUDE, "daemon", "attach-journal", "g.json"), "w"))
    assert au.viewing(os.getpid()) == "8711"
    json.dump({"pid": os.getpid(), "procStart": "1"}, open(os.path.join(au.CLAUDE, "daemon", "attach-journal", "g.json"), "w"))
    assert au.viewing(os.getpid()) == ""                 # a reused pid is not the one that attached
finally:
    au.CLAUDE = _c

# 0.2.0: `claude attach ID` names its session; workers() reads `claude agents --json` (background sessions only)
_argv = au.argv
au.argv = lambda pid: ["claude", "--name", "x", "attach", "b84282cd"]
assert au.viewing(os.getpid()) == "b84282cd"
au.argv = _argv
fake = os.path.join(tempfile.mkdtemp(), "claude")
open(fake, "w").write("#!/bin/sh\necho '[{\"id\": \"b842\", \"pid\": 7, \"kind\": \"background\"}, "
                      "{\"pid\": 8, \"kind\": \"interactive\"}]'\n")
os.chmod(fake, 0o755)
_cur = au.U["cur"]
au.U["cur"] = fake
assert list(au.workers()) == ["b842"] and au.workers()["b842"]["pid"] == 7
au.U["cur"] = "/nonexistent"
assert au.workers() == {}
au.U["cur"] = _cur

# 0.4.0: a daemon session resumes in its pane with its options and name, never its first prompt
_c = au.CLAUDE
try:
    au.CLAUDE = tempfile.mkdtemp(); os.makedirs(os.path.join(au.CLAUDE, "daemon"))
    json.dump({"workers": {"8711": {"dispatch": {"respawnFlags": ["--reply-on-resume", "--permission-mode", "auto",
               "--model", "opus", "Wait for my next message."], "seed": {"name": "api-server 🐺"}}}}},
              open(os.path.join(au.CLAUDE, "daemon", "roster.json"), "w"))
    assert au.fg_cmd("8711", "s-1") == "claude --resume s-1 --name 'api-server 🐺' --permission-mode auto --model opus"
    assert au.fg_cmd("none", "s-2") == "claude --resume s-2"
finally:
    au.CLAUDE = _c
# round report: sent once, when nothing is left waiting or past the wait limit (the rest flagged then)
_st, _f, _h, _ws, _pe, _cur, _mw = au.CR_STATE, au.flag, au.h, au.ws_name, au.pane_exists, au.U["cur"], au.MAX_WAIT
_hb = au.HERDR
au.HERDR = sys.executable   # "herdr is installed" (CI has none): the notification goes to the stub below
try:
    au.CR_STATE = tempfile.mkdtemp(); au.U["cur"] = "/v/2.1.331"
    flagged, sent = [], []
    au.flag = flagged.append
    au.h = lambda *a, **k: (sent.append(a), (True, "{}"))[1]
    au.ws_name = lambda pane: {"%1": "web-app", "%2": "docs-site"}[pane]
    au.pane_exists = lambda pane: True
    au.U["last"] = {"%1": "skip %1: asked to wind down; waiting for its RESTART-READY"}
    au.round_report({"%1": "2.1.330", "%2": "2.1.330"}, {"%1": "waiting", "%2": "upgraded"})
    assert not sent                                                  # %1 still waiting, within the limit
    au.MAX_WAIT = -1
    au.round_report({"%1": "2.1.330"}, {"%1": "waiting"})
    rep = open(os.path.join(au.CR_STATE, "rounds", "2.1.331.txt")).read()
    assert flagged == ["%1"] and len(sent) == 1, (flagged, sent)
    assert "1 of 2 sessions upgraded" in rep and "docs-site: 2.1.330 -> 2.1.331" in rep, rep
    assert "web-app: still 2.1.330 (flagged): skip %1: asked to wind down" in rep, rep
    au.round_report({"%1": "2.1.330"}, {"%1": "waiting"})
    assert len(sent) == 1                                            # one report per round
finally:
    au.CR_STATE, au.flag, au.h, au.ws_name, au.pane_exists, au.U["cur"], au.MAX_WAIT = _st, _f, _h, _ws, _pe, _cur, _mw
    au.HERDR = _hb
# a loop's passes read the settings file afresh: one taken from it is not passed on (TELL removed)
_d = tempfile.mkdtemp(); os.makedirs(os.path.join(_d, "agent-upgrade"))
open(os.path.join(_d, "agent-upgrade", "env"), "w").write("AGENT_UPGRADE_TELL=/x\n")
_o = subprocess.run([sys.executable, "-c", "import agent_upgrade as a, os; print(sorted(a.FROM_CONF), os.environ['AGENT_UPGRADE_TELL'])"],
                    capture_output=True, text=True, cwd=os.path.dirname(os.path.abspath(au.__file__)),
                    env={k: v for k, v in os.environ.items() if not k.startswith("AGENT_UPGRADE")} | {"XDG_CONFIG_HOME": _d}).stdout
assert _o.strip() == "['AGENT_UPGRADE_TELL'] /x", _o
# a session herdr-queues parked is not "lost" (its pane sits at a shell on purpose)
_ps = au.parked_sessions
try:
    au.parked_sessions = lambda: {"S2"}
    _mem = {"T1": {"session": "S1"}, "T2": {"session": "S2"}}
    _rows = au.lost(_mem, [{"terminal_id": "T1", "pane_id": "p1"}, {"terminal_id": "T2", "pane_id": "p2"}], [])
    assert [r[0] for r in _rows] == ["T1"], _rows
finally:
    au.parked_sessions = _ps
# a pane whose restart failed waits 1 h, then 2, 4, 8 h; a new version or a success clears it
_st, _cur, _tt = au.CR_STATE, au.U.get("cur"), au.time.time
try:
    au.CR_STATE, au.U["cur"] = tempfile.mkdtemp(), "/v/2.1.336"
    _now = [1000000.0]; au.time.time = lambda: _now[0]
    assert au.backoff("w3:p1") == ""
    au.backoff("w3:p1", True); assert "1 time;" in au.backoff("w3:p1")
    _now[0] += 3601; assert au.backoff("w3:p1") == ""
    au.backoff("w3:p1", True); _now[0] += 3601; assert "2 times" in au.backoff("w3:p1")
    _now[0] += 3600; assert au.backoff("w3:p1") == ""
    for _ in range(5): au.backoff("w3:p1", True)
    _now[0] += 7 * 3600; assert au.backoff("w3:p1")   # capped at 8 h
    _now[0] += 3601; assert au.backoff("w3:p1") == ""
    au.U["cur"] = "/v/2.1.337"; au.backoff("w3:p1", True); assert "1 time;" in au.backoff("w3:p1")
    au.backoff("w3:p1", False); assert au.backoff("w3:p1") == ""
    # signed out: `claude auth status` says loggedIn false; anything else counts as signed in
    _sh = os.path.join(au.CR_STATE, "claude"); _sh_t = "#!/bin/sh\necho '{\"loggedIn\": %s}'\n"
    open(_sh, "w").write(_sh_t % "false"); os.chmod(_sh, 0o755); au.U["cur"] = _sh
    assert au.signed_out()
    open(_sh, "w").write(_sh_t % "true"); assert not au.signed_out()
    au.U["cur"] = "/nonexistent"; assert not au.signed_out()
finally:
    au.CR_STATE, au.U["cur"], au.time.time = _st, _cur, _tt
print("ok")

# claude_pid: the pane's outermost claude, not a `claude -p` its Bash tool runs (shell parent and pane id too)
_sv = {k: getattr(au, k) for k in ("pids", "pane_of", "exe", "comm", "ppid")}
try:
    tree = {"8000": ("zsh", "1"), "9000": ("claude", "8000"), "10000": ("zsh", "9000"), "10234": ("claude", "10000")}
    au.pids = lambda: sorted(tree)   # lexicographic: the nested one comes first
    au.pane_of = lambda p: "w1:p1"
    au.exe = lambda p: au.VDIR + "/2.1.340" if tree.get(p, ("",))[0] == "claude" else "/bin/zsh"
    au.comm = lambda p: tree.get(p, ("",))[0]
    au.ppid = lambda p: tree.get(p, ("", ""))[1]
    assert au.claude_pid("w1:p1") == "9000", au.claude_pid("w1:p1")
finally:
    for k, v in _sv.items(): setattr(au, k, v)
# resume flags: a bare word is the session's first prompt, never sent again on --resume
assert au.opts(au.clean("claude", ["--resume", "abc", "--model", "opus", "do X", "--verbose"])) == ["--model", "opus", "--verbose"]
# a --model the session has left with /model is not carried into a resume, even before its first turn on the new one
_c = au.CLAUDE
try:
    au.CLAUDE = tempfile.mkdtemp(); os.makedirs(os.path.join(au.CLAUDE, "projects", "p")); os.makedirs(os.path.join(au.CLAUDE, "daemon"))
    ran = lambda m, **k: {"type": "assistant", "message": {"role": "assistant", "model": m, "content": []}, **k}
    out = lambda t: {"type": "user", "message": {"role": "user", "content": t}}
    pick = lambda n, w="and saved as your default for new sessions": out(f"<local-command-stdout>Set model to `{n}` {w}</local-command-stdout>")
    def cmd(flag, *ev):
        with open(os.path.join(au.CLAUDE, "projects", "p", "s-9.jsonl"), "w") as fh:
            fh.writelines(json.dumps(e) + "\n" for e in ev)
        return au.resume_cmd({"agent": "claude", "session": "s-9", "flags": [*flag, "--permission-mode", "auto"]})
    O5, bare = ["--model", "claude-opus-5-5"], "claude --resume s-9 --permission-mode auto"
    kept = "claude --resume s-9 --model claude-opus-5-5 --permission-mode auto"
    assert cmd(O5, ran("claude-opus-5-5"), pick("Opus 5.6")) == bare
    assert cmd(O5, pick("Opus 5.6"), ran("claude-opus-5-6"), ran("<synthetic>")) == bare
    assert cmd(["--model=claude-opus-5-5"], pick("Opus 5.6", "for this session only")) == bare
    assert cmd(O5, ran("claude-opus-5-5")) == cmd(O5) == cmd(O5, pick("Opus 5.6"), pick("Opus 5.5")) == kept
    assert cmd(O5, ran("claude-opus-5-5"), ran("claude-haiku-5-5", isSidechain=True)) == kept   # a subagent's model
    assert cmd(O5, out([{"type": "tool_result", "content": "<local-command-stdout>Set model to `Opus 5.6`"}])) == kept
    assert "--model opus" in cmd(["--model", "opus"], ran("claude-opus-5-6")) and cmd(["--model", "opus"], pick("Fable 5.2")) == bare
    assert "5-5[1m]" in cmd(["--model", "claude-opus-5-5[1m]"], ran("claude-opus-5-5"))
    cmd(O5, pick("Opus 5.6"))   # a daemon session's respawn flags too
    json.dump({"workers": {"w9": {"dispatch": {"respawnFlags": O5}}}}, open(os.path.join(au.CLAUDE, "daemon", "roster.json"), "w"))
    assert au.fg_cmd("w9", "s-9") == "claude --resume s-9"
finally:
    au.CLAUDE = _c
# models NAME: idle ones now, busy ones on a later pass, a model picked by hand since wins; the transcript confirms
_sv = {k: getattr(au, k) for k in ("CLAUDE", "CR_STATE", "model_sessions", "status", "send_text", "key", "screen", "h", "echo")}
_sl = au.time.sleep
try:
    au.CLAUDE, au.CR_STATE = tempfile.mkdtemp(), tempfile.mkdtemp()
    os.makedirs(os.path.join(au.CLAUDE, "projects", "p")); os.makedirs(os.path.join(au.CLAUDE, "sessions"))
    tr = lambda sid: os.path.join(au.CLAUDE, "projects", "p", sid + ".jsonl")
    def add(sid, ev):
        with open(tr(sid), "a") as fh: fh.write(json.dumps(ev) + "\n")
    for x in "abc": add(x, ran("claude-opus-5-5"))
    st_, box_, sent, said = {"pa": "idle", "pb": "working", "pc": "idle"}, {"pc": "my draft"}, [], []
    au.model_sessions = lambda: [("p" + x, x, "ws-" + x) for x in "abc"]
    au.time.sleep = lambda s: None
    au.echo = lambda *a: said.append(" ".join(map(str, a)))
    au.h = lambda *a, **k: (False, "")
    au.status = lambda pane: st_[pane]
    au.screen = lambda pane, ansi=False: bx(f"❯ {box_.get(pane, '')}\r")
    au.send_text = lambda pane, text: box_.__setitem__(pane, box_.get(pane, "") + text) or True
    def key_(pane, k):
        text = box_.pop(pane, "")
        if k != "c-c" and CONFIRM:
            sent.append((pane, text)); add(pane[1:], pick("Opus 5.6"))
        return True
    au.key, CONFIRM = key_, True
    files = lambda: sorted(os.listdir(au.CR_STATE))
    assert au.models("opus") == 0 and sent == [("pa", "/model opus")], (sent, said)
    assert "model ws-a (pa): Opus 5.6" in said and [f for f in files() if f != "upgrade.lock"] == ["model-b", "model-c"], (said, files())
    assert box_ == {"pc": "my draft"}   # a draft is never touched
    st_["pb"] = "idle"; box_.clear(); add("c", pick("Fable 5.2"))   # b finished; c was given a model by hand
    assert au.models_due() == 0 and sent[1:] == [("pb", "/model opus")] and files() == ["upgrade.lock"], (sent, said)
    CONFIRM = False   # no confirmation: tried 3 times, then given up, and its own text is not left in the box
    open(os.path.join(au.CR_STATE, "model-a"), "w").write(f"opus {os.path.getsize(tr('a'))} 0")
    assert [au.models_due() for _ in range(3)] == [0, 0, 1] and files() == ["upgrade.lock"] and not box_, (said, box_)
    open(os.path.join(au.CR_STATE, "model-gone"), "w").write("opus 0 0")
    open(os.path.join(au.CR_STATE, "model-a"), "w").close()   # an empty file ended every pass
    assert au.models_due() == 0 and files() == ["upgrade.lock"]   # its session ended
    n = os.path.getsize(tr("b"))   # a reply or a tool result quoting the line is no pick
    add("b", {"type": "assistant", "message": {"role": "assistant", "model": "claude-opus-5-6", "content": [{"type": "text", "text": "<local-command-stdout>Set model to `Opus 5.6`"}]}})
    add("b", out([{"type": "tool_result", "content": "<local-command-stdout>Set model to `Opus 5.6`"}]))
    assert au.picks("b", n) == [] and au.last_model(open(tr("b"))) == "claude-opus-5-6"
    for bad in ("opus; rm x", "a b", "-x", "/restart"):
        try: au.models(bad); raise AssertionError(bad)
        except RuntimeError: pass
    au.model_sessions = lambda: []   # none found (herdr out of reach too): said, not an empty list and exit 0
    for a_ in ((), ("opus",)):
        try: au.models(*a_); raise AssertionError(a_)
        except RuntimeError as e: assert "no Claude session" in str(e)
finally:
    au.time.sleep = _sl
    for k, v in _sv.items(): setattr(au, k, v)
# a session herdr calls blocked (a permission dialog) is never typed into, whatever its hooks say
_sv = {k: getattr(au, k) for k in ("screen", "h", "session_pid", "record")}
try:
    au.screen = lambda pane, ansi=False: bx("❯ \r")
    au.session_pid = lambda pane: "42"
    au.record = lambda pid: {"state": "working"}
    au.h = lambda *a, **k: (True, json.dumps({"result": {"agents": [{"pane_id": "w1:p1", "agent_status": "blocked"}]}}))
    assert au.status("w1:p1") == "blocked" and au.untypable("w1:p1").startswith("it waits on a dialog")
    assert au.say("w1:p1", "[agent-upgrade] wind down")[0] is False
    au.h = lambda *a, **k: (True, json.dumps({"result": {"agents": [{"pane_id": "w1:p1", "agent_status": "idle"}]}}))
    assert au.status("w1:p1") == "working" and au.untypable("w1:p1") == ""
finally:
    for k, v in _sv.items(): setattr(au, k, v)
# restart(): a /loop comes back only as its RESTART-READY names it; no /restart once a prompt arrives after Remote Control
_names = ("screen", "session_pid", "sess", "loop_state", "heavy", "status", "box", "record", "bridge", "rc_off",
          "untypable", "send_text", "own_shells", "argv")
_sv, _st = {k: getattr(au, k) for k in _names}, au.CR_STATE
try:
    au.CR_STATE = tempfile.mkdtemp()
    S = {"ls": "ready", "st": "idle", "rc": False, "typed": []}
    au.screen = lambda pane, ansi=False: ""
    au.session_pid = lambda pane: "42"
    au.sess = lambda pid, k: "S1"
    au.loop_state = lambda sid: S["ls"]
    au.heavy = lambda pid, sid: ""
    au.status = lambda pane: S["st"]
    au.box = au.own_shells = lambda p: []
    au.record = lambda pid: {"loop": "/loop 5m old"}   # the hook's last /loop, ended since by ScheduleWakeup stop
    au.bridge = lambda pid: S["rc"]
    au.argv = lambda pid: ["claude"]
    def _off(pane, pid):
        S["rc"], S["st"] = False, "working"
        return True
    au.rc_off = _off
    au.untypable = lambda pane: "stop here"
    au.send_text = lambda pane, t: S["typed"].append(t)
    rl = os.path.join(au.CR_STATE, "relaunch-S1")
    au.touch("ask-42")
    assert au.restart("w1:p1") == 2 and not os.path.exists(rl)        # bare READY: no loop typed back
    os.remove(os.path.join(au.CR_STATE, "ask-42")); S["ls"] = "ready /loop 5m x"
    au.restart("w1:p1"); assert open(rl).read() == "/loop 5m x\n"     # its ask dropped (newer claude): the loop still comes back
    S["rc"], au.U["rcwas"] = True, False
    au.untypable = lambda pane: ""
    assert au.restart("w1:p1") == 2 and S["typed"] == [] and au.U["rcwas"]   # rc_restart turns it back on
finally:
    for k, v in _sv.items(): setattr(au, k, v)
    au.CR_STATE = _st
print("ok")

# say(): a lost submit key is pressed again while the box still holds the text; a changed box (the user types) is left
_sv = {k: getattr(au, k) for k in ("untypable", "send_text", "box", "key", "status")}
_slp = au.time.sleep
try:
    au.time.sleep = lambda n: None
    def _say(lost, user=""):
        B = {"box": [], "keys": 0}
        au.untypable = lambda p: ""
        au.send_text = lambda p, t: B.update(box=[t]) or True
        au.box = lambda p: B["box"]
        au.status = lambda p: "idle" if B["box"] else "working"
        def _key(p, k):
            B["keys"] += 1
            B["box"] = [] if B["keys"] > lost else B["box"] + [user] if user else B["box"]
            return True
        au.key = _key
        return au.say("w1:p1", "carry on")[0], B["keys"]
    assert _say(0) == (True, 1) and _say(2) == (True, 3) and _say(99) == (False, 4)
    assert _say(99, "my draft") == (False, 1)
finally:
    au.time.sleep = _slp
    for k, v in _sv.items():
        setattr(au, k, v)
print("ok")

# sweep(): a restarted session (same pid, now on the current Claude) loses its wind-down markers; one still due keeps them
_sv = {k: getattr(au, k) for k in ("CR_STATE", "alive", "exe", "session_pid")}
_cur = au.U["cur"]
try:
    au.CR_STATE, au.U["cur"] = tempfile.mkdtemp(), au.__file__
    au.alive = lambda p: p != "9"
    au.exe = lambda p: "/v/old" if p == "2" else au.U["cur"]
    au.session_pid = lambda pane: {"old": "2", "viewer": "3"}[pane]
    for f in ("ask-1", "again-1", "stuck-1", "rc-1", "ask-2", "stuck-2", "ask-3", "ask-9", "model-1"):
        au.touch(f)
    au.sweep({"old": "2.1.1", "viewer": "2.1.2"})
    assert sorted(os.listdir(au.CR_STATE)) == ["ask-2", "ask-3", "model-1", "rc-1", "stuck-2"], os.listdir(au.CR_STATE)
finally:
    au.U["cur"] = _cur
    for k, v in _sv.items():
        setattr(au, k, v)
print("ok")

# the `current` link: moved only to a newer version (a session with an old plugin loaded starts too, on /clear), or when broken
_d = tempfile.mkdtemp()
def _root(v):
    os.makedirs(os.path.join(_d, v, ".claude-plugin"), exist_ok=True)
    json.dump({"version": v}, open(os.path.join(_d, v, ".claude-plugin", "plugin.json"), "w"))
    return os.path.join(_d, v)
_l = os.path.join(_d, "current")
for _v, _want in (("0.8.9", "0.8.9"), ("0.8.10", "0.8.10"), ("0.8.9", "0.8.10"), ("0.8.10", "0.8.10")):
    record.point(_l, _root(_v)); assert os.path.basename(os.path.realpath(_l)) == _want, (_v, _want)
os.remove(os.path.join(_d, "0.8.10", ".claude-plugin", "plugin.json"))   # its plugin was removed: any version is better
record.point(_l, _root("0.8.9")); assert os.path.basename(os.path.realpath(_l)) == "0.8.9"
print("ok")

# review 2026-12-27: a screen that can't be read is not an empty box: nothing is typed there
_sv = {k: getattr(au, k) for k in ("h", "status", "CR_STATE", "claude_pid", "shell_fg", "type_resume", "screen")}

try:
    au.status, au.h = lambda p: "idle", lambda *a, **k: (False, "")
    au.screen = lambda pane, ansi=False: au.h("agent", "read", pane)[1]   # as screen() does; stubbed above
    assert "can't be read" in au.untypable("w1:p1")
    # a late resume outlives a herdr that doesn't answer; only a pane herdr no longer lists drops it, and never a dry run
    au.CR_STATE = tempfile.mkdtemp(); _f = os.path.join(au.CR_STATE, "resume-s1")
    open(_f, "w").write("w1:p1\tclaude --resume s1\n")
    _dry, au.U["dry"] = au.U.get("dry"), False
    au.claude_pid, au.shell_fg, _typed = lambda p: "", lambda p: True, []
    au.type_resume = lambda *a: _typed.append(a)
    au.pending(); assert os.path.exists(_f) and not _typed
    au.h = lambda *a, **k: (True, '{"result": {"panes": [{"pane_id": "w2:p1"}]}}') if a[:2] == ("pane", "list") else (False, "")
    au.U["dry"] = True; au.pending(); assert os.path.exists(_f)
    au.U["dry"] = False; au.pending(); assert not os.path.exists(_f) and not _typed
    au.U["dry"] = _dry
    # a herdr-queues that hangs or fails doesn't end the pass
    _which, _run = au.shutil.which, au.subprocess.run
    def _hang(*a, **k): raise au.subprocess.TimeoutExpired("herdr-queues", 15)
    au.shutil.which, au.subprocess.run = lambda n: n, _hang
    try:
        au.flag("w1:p1")
    finally:
        au.shutil.which, au.subprocess.run = _which, _run
finally:
    for k, v in _sv.items():
        setattr(au, k, v)
print("ok")
