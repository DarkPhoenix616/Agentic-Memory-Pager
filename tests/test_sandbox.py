"""
tests/test_sandbox.py — server/sandbox.py: running model-written Python safely.

Run with:
    pytest tests/test_sandbox.py -v
"""
import json
import os
import subprocess
import time
import sys

import pytest

from harness.guardrails import SandboxResult, _scrub_secrets
from server.sandbox import MAX_OUTPUT_CHARS, MAX_PAYLOAD_BYTES, RUNNER, run_code

MEMORIES = [
    {"id": "m1", "time": "2026-10-01T10:00:00", "kind": "text", "text": "We use PostgreSQL for the vault.",
     "decisions": ["Use PostgreSQL"], "bugs": [], "constraints": [], "file": ""},
    {"id": "m2", "time": "2026-10-02T10:00:00", "kind": "code", "text": "chat/u1_1.py\ndef add(a, b):",
     "decisions": [], "bugs": [], "constraints": [], "file": "chat/u1_1.py"},
    {"id": "m3", "time": "2026-10-05T10:00:00", "kind": "text", "text": "Switched the vault database to MongoDB.",
     "decisions": ["Switch to MongoDB"], "bugs": ["Fixed the KeyError in pager.py"], "constraints": [], "file": ""},
]


def runner_processes() -> int:
    if os.name == "nt":
        return 0
    found = subprocess.run(["pgrep", "-f", "sandbox_runner.py"], capture_output=True, text=True)
    return len(found.stdout.split())


# ---------------------------------------------------------------------------
# Normal use
# ---------------------------------------------------------------------------

def test_code_sees_the_memories_and_its_output_comes_back():
    code = ("db = [m for m in memories if m['kind'] == 'text']\n"
            "print(max(db, key=lambda m: m['time'])['text'])\n"
            "print(sum(len(m['bugs']) for m in memories))")
    result = run_code(code, MEMORIES)
    assert result == {"ok": True, "output": "Switched the vault database to MongoDB.\n1\n", "error": "",
                      "memories_loaded": 3}
    SandboxResult(**result)                      # the keys match the guardrails model


def test_allowed_modules_can_be_used():
    code = ("from collections import Counter\nfrom datetime import datetime\n"
            "print(Counter(m['kind'] for m in memories)['text'])\n"
            "print(datetime.fromisoformat(memories[0]['time']).year)")
    assert run_code(code, MEMORIES)["output"] == "2\n2026\n"


def test_non_english_text_survives_the_round_trip():
    memories = [{"text": "नमस्ते, 你好, ¡hola!"}]
    assert run_code("print(memories[0]['text'])", memories)["output"] == "नमस्ते, 你好, ¡hola!\n"


# ---------------------------------------------------------------------------
# Unsafe code
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("code, reason", [
    ("import os\nos.system('ls')", "import of 'os'"),
    ("import socket", "import of 'socket'"),
    ("from subprocess import run", "import from 'subprocess'"),
    ("open('/etc/passwd').read()", "'open'"),
    ("eval('1 + 1')", "'eval'"),
    ("getattr(memories, 'clear')()", "'getattr'"),
    ("print(().__class__.__bases__)", "access to '__"),
    # a module that an allowed module imported itself is the way out to os and open()
    ("import collections\nprint(collections._sys.modules['os'].getcwd())", "access to '_sys'"),
    ("from collections import _sys", "import of '_sys'"),
    ("import json._something", "import of 'json._something'"),
    # attribute names hidden inside a format string
    ("print('{0.__class__.__mro__}'.format(memories))", "str.format()"),
    ("f = '{}'.format\nprint(f(1))", "str.format()"),
    ("t = '{0.__cl' + 'ass__}'\nprint(t.format(memories))", "str.format()"),
    ("print(str.format('{0.__class__}', 1))", "str.format()"),
    ("print('{x.__class__}'.format_map({'x': 1}))", "str.format()"),
    # frames lead to the globals of the code around the sandbox
    ("g = (m for m in memories)\nprint(g.gi_frame)", "access to 'gi_frame'"),
    ("match memories:\n    case object(__class__=c):\n        print(c)", "access to '__class__'"),
])
def test_unsafe_code_is_blocked_before_it_runs(code, reason):
    result = run_code(code, MEMORIES)
    assert result["ok"] is False and result["error"].startswith("Blocked:") and reason in result["error"]


def test_ordinary_programs_still_run():
    code = ("from collections import Counter, namedtuple\nimport collections.abc\nfrom datetime import datetime\n"
            "import json, re, math, statistics, string, itertools\n"
            "Note = namedtuple('Note', 'id kind')\n"
            "class Tally:\n    def __init__(self):\n        self.n = 0\n"
            "t = Tally()\nt.n = len(memories)\n"
            "print('{} notes, {:>3} text'.format(t.n, Counter(m['kind'] for m in memories)['text']))\n"
            "print(Note('m1', 'text')._asdict()['kind'], isinstance(memories[0], collections.abc.Mapping))\n"
            "print(datetime.strptime('2026-10-05', '%Y-%m-%d').strftime('%Y'), json.dumps(sorted({m['kind'] for m in memories})))\n"
            "print(len(re.findall(r'vault', ' '.join(m['text'] for m in memories))), math.floor(statistics.mean([1, 2])))\n"
            "try:\n    memories[0]['nope']\nexcept KeyError as e:\n    print('missing', e)")
    result = run_code(code, MEMORIES)
    assert result["error"] == ""
    assert result["output"] == "3 notes,   2 text\ntext True\n2026 [\"code\", \"text\"]\n2 1\nmissing 'nope'\n"


def run_unchecked(code):
    """Start the child process directly, as if check_code had been tricked."""
    payload = json.dumps({"code": code, "memories": MEMORIES, "cpu_seconds": 5})
    return subprocess.run([sys.executable, "-I", "-X", "utf8", RUNNER], input=payload, capture_output=True,
                          text=True, timeout=30, env={})


@pytest.mark.parametrize("code, error", [
    ("print(open('/etc/hostname').read())", "NameError"),
    ("import os\nprint(os.getcwd())", "ImportError: import of 'os' is not allowed"),
    ("print(__import__('os'))", "ImportError"),
    ("print(__import__('os', None, None, []).getcwd())", "AttributeError"),
    ("import statistics\nprint(statistics.sys.modules)", "AttributeError"),
    ("import collections\nprint(collections._sys)", "AttributeError"),
    ("import json\nprint(json.codecs.open('/etc/hostname').read())", "AttributeError"),
    ("import string\nprint(string.Formatter().get_field('0.__class__', (1,), {}))", "AttributeError"),
    ("print(eval('1 + 1'))", "NameError"),
    ("print(getattr(memories, 'clear'))", "NameError"),
])
def test_the_child_defends_itself_without_the_source_check(code, error):
    """Some of these pass check_code (statistics.sys has no underscore): the child must refuse them itself."""
    done = run_unchecked(code)
    assert done.returncode == 1 and done.stdout == "" and error in done.stderr


LOCKED_CHILD = """
import os, socket, sys
sys.path.insert(0, {server!r})
import sandbox_runner
if not sandbox_runner.lock_filesystem():
    print("no landlock")
    sys.exit(0)
for name, action in (("read", lambda: open({secret!r}).read()),
                     ("write", lambda: open({target!r}, "w").write("x")),
                     ("list", lambda: os.listdir({folder!r})),
                     ("connect", lambda: socket.create_connection(("127.0.0.1", {port}), timeout=2))):
    try:
        action()
        print(name, "allowed")
    except OSError as e:
        print(name, "refused")
import colorsys                       # Python's own library can still be read
print("stdlib ok")
"""


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Landlock is a Linux feature")
def test_the_child_is_locked_out_of_the_filesystem_and_the_network(tmp_path):
    """Even if code got past every Python-level check, the kernel refuses the file and the connection."""
    import socket
    secret = tmp_path / "session_keys.json"
    secret.write_text('{"chat-1": "key"}')
    target = tmp_path / "written.txt"
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        script = LOCKED_CHILD.format(server=os.path.dirname(RUNNER), secret=str(secret), target=str(target),
                                     folder=str(tmp_path), port=listener.getsockname()[1])
        done = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=30)
    if done.stdout.strip() == "no landlock":
        pytest.skip("this kernel has no Landlock")
    assert done.stdout.split("\n")[:5] == ["read refused", "write refused", "list refused", "connect refused",
                                            "stdlib ok"], done.stdout + done.stderr
    assert not target.exists()


def test_errors_report_the_line():
    result = run_code("x = 1\ny = memories[99]", MEMORIES)
    assert result["ok"] is False and result["error"].strip() == "IndexError: list index out of range (line 2)"
    assert run_code("print(", MEMORIES)["error"].startswith("Blocked: SyntaxError")


def test_a_runaway_loop_is_stopped_and_killed():
    before = runner_processes()
    started = time.monotonic()
    result = run_code("while True:\n    pass", MEMORIES, timeout=1)
    assert result["ok"] is False and result["error"] == "Timed out after 1 seconds"
    assert time.monotonic() - started < 4
    assert runner_processes() == before          # nothing left spinning in the background


@pytest.mark.skipif(sys.platform in ["win32", "darwin"], reason="resource limits are set on Linux only")
def test_memory_is_capped():
    result = run_code("x = 'a' * (2 * 1024 ** 3)", MEMORIES)
    assert result["ok"] is False and result["error"].startswith("MemoryError")


# ---------------------------------------------------------------------------
# Output limits and secrets
# ---------------------------------------------------------------------------

def test_long_output_is_truncated():
    result = run_code("print('x' * 10000)", MEMORIES)
    assert len(result["output"]) < MAX_OUTPUT_CHARS + 100 and "truncated" in result["output"]


def test_secrets_are_scrubbed_even_where_the_output_is_cut():
    # The key straddles the 4,000-character cut. Scrubbing runs before truncation,
    # so no half-key survives. (The scrubber needs a word boundary before "sk-",
    # as in real text: after a space, "=", ":" or a quote.)
    key = "sk-" + "A1b2C3d4E5" * 3
    code = f"print('x' * {MAX_OUTPUT_CHARS - 10} + ' token={key}')"
    result = run_code(code, MEMORIES, scrub=_scrub_secrets)
    assert "sk-A1b" not in result["output"] and "A1b2C3" not in result["output"]   # no fragment of the key
    assert "token=[RE" in result["output"]          # replaced (the marker itself may be cut)


def test_too_much_data_is_refused():
    result = run_code("print(1)", [{"text": "x" * MAX_PAYLOAD_BYTES}])
    assert result["ok"] is False and result["error"].startswith("Too much data")
