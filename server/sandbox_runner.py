"""
server/sandbox_runner.py: the child process that runs model-written Python
==========================================================================
server/sandbox.py starts this file as its own process and sends one JSON object
on stdin: {"code", "memories", "cpu_seconds", "allowed_imports"}.

check_code() in sandbox.py reads the code before it gets here, but a check of
the source text can be tricked, so this process does not rely on it:

    limits       CPU time, memory, file size, no new processes (Linux/macOS)
    filesystem   Landlock (Linux): only Python's own library folder can be read,
                 nothing can be written, no TCP connection can be opened
    builtins     the code gets a short list of safe builtins: no open, eval,
                 exec, getattr or the real __import__
    imports      `import x` works only for the allowed modules, and the code
                 gets a copy that holds their public names only. The modules
                 they imported themselves (collections._sys, statistics.sys,
                 json.codecs) are left out: through them the code could reach
                 os and open files.

`memories` is a list of JSON dicts. The memory server's run_memory_code tool
passes one simple record per memory, oldest first:
    id, time (ISO string), kind ("text" or "code"), text (the searchable text),
    decisions, bugs, constraints (lists of strings), file (code file path or "")
"""
import builtins
import json
import struct
import sys
import types

DEFAULT_IMPORTS = ("json", "re", "math", "statistics", "collections", "itertools", "datetime", "string")

SAFE_BUILTINS = (
    "abs", "all", "any", "ascii", "bin", "bool", "bytes", "callable", "chr", "complex", "dict", "dir",
    "divmod", "enumerate", "filter", "float", "format", "frozenset", "hash", "hex", "id", "int",
    "isinstance", "issubclass", "iter", "len", "list", "map", "max", "min", "next", "object", "oct",
    "ord", "pow", "print", "property", "range", "repr", "reversed", "round", "set", "slice", "sorted",
    "staticmethod", "classmethod", "str", "sum", "super", "tuple", "type", "zip",
    "True", "False", "None", "NotImplemented", "Ellipsis", "__build_class__",
)

# Public names that are still left out of a module's copy.
# string.Formatter().get_field("0.__globals__", ...) reads any attribute by its name.
HIDDEN_NAMES = {"string": {"Formatter"}}


def limit_resources(cpu_seconds):
    """Linux/macOS: cap CPU time, memory and file size, and forbid new processes,
    before any model-written code runs. The operating system enforces these even
    if code slips past check_code. (Windows has no `resource` module.)"""
    try:
        import resource
    except ImportError:
        return
    limits = {
        "RLIMIT_CPU": cpu_seconds,           # seconds of CPU time
        "RLIMIT_AS": 512 * 1024 * 1024,      # bytes of memory
        "RLIMIT_FSIZE": 1024 * 1024,         # bytes per written file
        "RLIMIT_NPROC": 0,                   # no new processes or threads
        "RLIMIT_CORE": 0,                    # no core dumps
    }
    for name, value in limits.items():
        limit = getattr(resource, name, None)
        if limit is None:
            continue
        try:
            resource.setrlimit(limit, (value, value))
        except (ValueError, OSError):
            pass                             # e.g. the hard limit is already lower


def lock_filesystem():
    """Linux: shut this process out of the filesystem and the network with Landlock.

    After this call it can read Python's own library folder (so a module that
    imports another one late, like datetime.strptime, still works) and nothing
    else, it cannot create or write any file, and it cannot open or accept a
    TCP connection. Files that are already open (stdin, stdout, stderr) keep
    working. A process can only add Landlock rules, never remove them.

    Returns True if the kernel applied it, False where Landlock is missing
    (other systems, old kernels); the other protections still apply there."""
    if not sys.platform.startswith("linux"):
        return False
    try:
        import ctypes
        import os
        libc = ctypes.CDLL(None, use_errno=True)
        libc.syscall.restype = ctypes.c_long
        long = ctypes.c_long
        create_ruleset, add_rule, restrict_self = 444, 445, 446       # syscall numbers (x86-64, arm64)

        version = libc.syscall(long(create_ruleset), None, long(0), long(1))    # 1 = ask for the version
        if version < 1:
            return False
        files = (1 << 13) - 1                # execute, read, write, make and remove files and folders
        if version >= 2:
            files |= 1 << 13                 # move a file to another folder
        if version >= 3:
            files |= 1 << 14                 # truncate
        if version >= 5:
            files |= 1 << 15                 # ioctl on devices
        network = 3 if version >= 4 else 0   # bind and connect TCP
        attr = struct.pack("QQ", files, network)
        ruleset = libc.syscall(long(create_ruleset), attr, long(16 if version >= 4 else 8), long(0))
        if ruleset < 0:
            return False

        read_only = (1 << 2) | (1 << 3)      # read a file, list a folder
        folder = os.open(os.path.dirname(os.__file__), os.O_PATH | os.O_CLOEXEC)
        rule = struct.pack("=Qi", read_only, folder)                  # the rule: this folder and below
        added = libc.syscall(long(add_rule), long(ruleset), long(1), rule, long(0))
        os.close(folder)
        if added != 0:
            os.close(ruleset)
            return False

        libc.prctl(38, long(1), long(0), long(0), long(0))            # PR_SET_NO_NEW_PRIVS, needed first
        applied = libc.syscall(long(restrict_self), long(ruleset), long(0))
        os.close(ruleset)
        return applied == 0
    except Exception:
        return False


def public_view(module, root, seen=None):
    """A copy of `module` with its public names only. A submodule of the same
    package (collections.abc, json.decoder) is copied the same way; any other
    module it holds is left out."""
    seen = {} if seen is None else seen
    if id(module) in seen:
        return seen[id(module)]
    view = types.SimpleNamespace()
    seen[id(module)] = view
    hidden = HIDDEN_NAMES.get(module.__name__, ())
    for name, value in vars(module).items():
        if name.startswith("_") or name in hidden:
            continue
        if isinstance(value, types.ModuleType):
            if value.__name__.startswith(root + "."):
                setattr(view, name, public_view(value, root, seen))
            continue
        setattr(view, name, value)
    return view


def make_import(allowed):
    """The `__import__` the code gets: allowed modules only, as public copies."""
    def safe_import(name, globals=None, locals=None, fromlist=(), level=0):
        if isinstance(fromlist, list):
            # Not an import statement (those pass None or a tuple): a C function
            # inside Python asks through this hook with a list, as datetime does
            # for time and _strptime. It only needs the call to succeed and then
            # takes the module from sys.modules itself, so nothing is handed back.
            builtins.__import__(name)
            return types.SimpleNamespace()
        root = name.split(".")[0]
        if level or root not in allowed:
            raise ImportError(f"import of '{name}' is not allowed")
        builtins.__import__(name)
        # `import a.b` binds the package a; `from a.b import c` reads c from a.b
        module = sys.modules[name] if fromlist else sys.modules[root]
        return public_view(module, root)
    return safe_import


def safe_builtins(allowed):
    names = {name: getattr(builtins, name) for name in SAFE_BUILTINS}
    for name, value in vars(builtins).items():           # every exception type, so `except KeyError` works
        if isinstance(value, type) and issubclass(value, BaseException):
            names[name] = value
    names["__import__"] = make_import(allowed)
    return names


def run(payload):
    """Run the code; returns the process exit status."""
    code = payload["code"]
    memories = payload["memories"]
    if not isinstance(memories, list):
        print("TypeError: memories must be a list", file=sys.stderr)
        return 1
    allowed = set(payload.get("allowed_imports") or DEFAULT_IMPORTS)

    limit_resources(int(payload.get("cpu_seconds", 6)))
    for name in sorted(allowed) + ["_strptime"]:         # loaded now, while files can still be read
        try:
            builtins.__import__(name)
        except ImportError:
            pass
    lock_filesystem()

    namespace = {"__builtins__": safe_builtins(allowed), "__name__": "__sandbox__", "memories": memories}
    try:
        exec(compile(code, "<sandbox>", "exec"), namespace)
    except Exception as e:
        tb = e.__traceback__
        lineno = None
        while tb:
            if tb.tb_frame.f_code.co_filename == "<sandbox>":
                lineno = tb.tb_lineno
            tb = tb.tb_next
        where = f" (line {lineno})" if lineno else ""
        print(f"{type(e).__name__}: {e}{where}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(run(json.load(sys.stdin)))
