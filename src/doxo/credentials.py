"""Where a credential comes from: the environment, then the researcher's own credentials file.

doxo looks each credential up under today's names in two places, in this order: the environment, and one
flat file of the researcher's -- `credentials.toml` in a `doxo` folder under `$XDG_CONFIG_HOME`, or under
`~/.config` when that is unset. Never a field of `doxo.toml`, which is committed with the search, and never
a word on the command line, which lands in a shell history and in a log. The file sits outside every
project, so no `git add` of a research project can carry a key into it (ADR 0007). Where the keys are kept
is still the researcher's own business: nothing here names a tool that keeps them, and no message prints a
value.

Three rules settle what one name is set to:

1. The environment wins, and it wins empty. A name the environment holds is that value, so the file is read
   only for a name the environment does not hold at all. A shell, a launcher and CI variables already promise
   this, and a second source must not quietly take any of them away.
2. An empty value *in the file* is a placeholder, not a credential, so the name stays unset and a stage stops
   for it. A file is edited by hand, and a line left blank means "to fill in", which is exactly what a
   preflight is for. `store` refuses to write one, so the blank is caught going in as well as coming out.
3. No file means nothing is set in it, and that is not an error. A file that is not TOML doxo can read, or
   that holds one of these names as something other than text, stops the run with one line naming the file,
   and that line never holds a value.

The file is read again at each lookup rather than once and kept, so there is no cache here to go stale -- in
a long run, or between the runs of a test. The cost is one small file beside a request that waits on a server.

Reading never creates anything. A missing folder, a missing file, and a file with no line for the name all mean
the same thing, which is that the name is not set: a run that only looks a key up cannot leave a `doxo` folder
in someone's config because it failed to find one. `store` is the only writer here, and the only thing that
makes the folder -- which is why it is reached by the command that sets a key, and by nothing a stage does.

A stage declares what it asks with in `ASKS_WITH` and calls `stop_if_missing` once, right after it has chosen
its Review: before it opens a data file, before it asks a source anything. A credential it needs that nothing
sets is a mistake worth stopping for, so the run ends with one line naming it and saying where to set it,
rather than half an answer, a traceback, or a request sent with no key in it. `doxo search` is the stage that
does not: it asks for none up front, and a key nothing sets costs it that one **Source**, which is a different
trade -- a seed search has four places to look and one missing key should not lose the other three.
"""
import contextlib
import os
import pathlib
import re
import sys
import time
import tomllib

try:
    import fcntl
except ImportError:  # pragma: no cover -- not every platform has it
    fcntl = None

# How one process waits for another on this platform: a whole-file `flock`, a byte range through `os.locking`
# (the name Windows answers with, where the interpreter has it), or neither -- which is settled once here so a
# refusal is a fact about the machine and not a guess about its version.
LOCK = "flock" if fcntl is not None else ("locking" if hasattr(os, "locking") else None)

# Every credential doxo reads, in the order a report of them prints: the names the stages declare in
# `ASKS_WITH`, plus the ones a source sends only where set. tests/test_credentials.py keeps this list and
# those declarations the same, so a name a stage starts reading cannot miss the place that sets it. A name
# outside it is nothing doxo reads, so `store` refuses to write one.
CREDENTIAL_NAMES = ("openalex_api_key", "semantic_scholar_api_key", "core_api_key", "serpapi_key",
                    "crossref_mailto", "unpaywall_email", "zotero_api_url", "zotero_api_key",
                    "zotero_user_id")

# A credential doxo renamed is not read under its old name, and the old name is not aliased to the new one:
# two spellings deciding one key is the ambiguity this module exists to remove. What an old name still set
# means is an upgrade that stopped halfway, and `renamed` below is how the stage that reads the new name finds
# out, so the researcher is told what to call it instead of meeting a stop for a key they can see they set.
RENAMED = (("altero_api_url", "zotero_api_url"), ("altero_api_key", "zotero_api_key"),
           ("altero_user_id", "zotero_user_id"))

# What every stop line about the file says, in the same words: the run stopped, the researcher's files are as
# they were, and nothing came out of the file. One line, naming the file, never a value.
READ_TAIL = "so your files are not written, and no key is taken from it"

# The words a credential report prints: where a value comes from, and that it does not. A place is safe to
# say; a value is not, and never is.
FROM_ENVIRONMENT = "the environment"
FROM_FILE = "the credentials file"
NOT_SET = "not set"


def write_tail(path):
    """What a refused write says: the file it would have written, and that none of it changed."""
    return f"so {path} is not written, and no name in it is lost"

# A line of the file that sets a name: `name =`, or "name" =. Anything else is a comment, a blank, or a table.
KEY_LINE = re.compile(r"""^\s*(?:"([^"]+)"|([A-Za-z0-9_.-]+))\s*=(?!=)""")
TABLE_LINE = re.compile(r"^\s*\[")
SPOT = re.compile(r"\bline (\d+)")
ONE_WORD = re.compile(r"\s")
# TOML forbids these inside a basic string, so a value carrying one cannot be stored as text at all: an
# API key holds no control character, and a paste that brought one along brought more than the key.
CONTROL = re.compile(r"[\x00-\x1f\x7f]")

# The shapes a value has to have to be worth storing, per kind of name. Each rule answers a mistake a
# researcher actually makes: an address with no @ in it, a link with no scheme, a paste that came out short,
# and the demo key a service hands out for trying it, which answers with a watermark rather than a search.
# An address may hold as many dots after the @ as a domain really has: `j.smith@cs.mit.edu` is the shape a
# university sends its Crossref polite-pool address under, and a rule that read the last label as the whole
# domain refused it (bautheac/doxo#154 asks this command to refuse an unknown name and a blank, and nothing
# else about an address). What it still refuses is the mistake: no `@`, nothing on one side of it, nothing
# after the final dot.
ADDRESS = re.compile(r"@[^@.]+(?:\.[^@.]+)+$")
LINK = re.compile(r"https?://")
SEPARATOR = re.compile(r"[:/@\\]")
KEY_LENGTH = 8
DEMO_KEYS = {"serpapi_key": "demo"}
ADDRESSES = ("crossref_mailto", "unpaywall_email")  # these two ARE an address, and a `_url` name a link

# The platform's name for the folder a user's config lives in. It is not a credential, and it is reached by
# name rather than spelled into the lookup below, because tests/test_credentials.py collects every literal
# name a module reads and holds each one to the credential names above.
CONFIG_FOLDER_VAR = "XDG_CONFIG_HOME"

# Who may read the file and its folder: the researcher, and no one else. Said as each is made, because a key
# must never sit somewhere another user of the machine can open it.
MODE_FOLDER = 0o700
MODE_FILE = 0o600


def config_folder():
    """The folder of the researcher's own doxo files: `$XDG_CONFIG_HOME/doxo`, else `~/.config/doxo`.

    The one place doxo looks for it, in the one module the environment scan of tests/test_credentials.py lets
    read the environment. `$XDG_CONFIG_HOME` unset, empty, or not a full path is no folder to use, and
    `~/.config` stands in for it, as the XDG base directory rule puts it. That is the whole platform question:
    doxo keeps XDG semantics everywhere, Windows included, because `~/.config` is the default the spec chose and
    a platform's own app-data folder would be a second location nobody picked.
    """
    named = os.environ.get(CONFIG_FOLDER_VAR, "")
    # `is_absolute`, not a leading slash: what counts as a full path is the platform's answer, and a check that
    # knows only one of them would walk past a configured folder without saying so.
    base = pathlib.Path(named) if pathlib.Path(named).is_absolute() else pathlib.Path("~/.config").expanduser()
    return base / "doxo"


def credentials_file():
    """The file the names are read from: one name, in one folder, with no search for a second one."""
    return config_folder() / "credentials.toml"


def file_values():
    """What the credentials file holds, read now: {} where there is no file.

    A file that is not TOML, or that cannot be opened, stops the run here, in one line naming it. The parse
    error's own text is never quoted, because a message about a broken line can carry part of what stands on
    it, and that part may be a key.
    """
    path = credentials_file()
    return checked(path, _parsed(path))


def preflight():
    """Read and check the credentials file now, before a caller opens anything of its own.

    A stage that stops for no key -- `doxo search`, which gives up the one Source whose key is missing rather
    than the run (bautheac/doxo#162) -- never reaches `stop_if_missing`, so it would otherwise meet a file it
    cannot read only when an optional key comes up: after its own output was opened in write mode, under a
    line claiming the run wrote nothing. `stop_if_missing` calls this too, so the promise holds everywhere.
    """
    file_values()


def _parsed(path):
    """What the file holds, or the one line that says it cannot be used: never bytes, and never a value."""
    try:
        with path.open("rb") as opened:
            return tomllib.load(opened)
    except FileNotFoundError:
        return {}
    except OSError as failure:
        sys.exit(f"doxo cannot read the credentials file {path}: "
                 f"{failure.strerror or 'it is not readable'}, {READ_TAIL}")
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as failure:
        sys.exit(f"the credentials file {path} is not TOML doxo can read ({_spot(failure)}), {READ_TAIL}")


def checked(path, held):
    """Refuse a known credential held as anything but text, whether or not this run asks for that name.

    Parsing is not validating: a file with `serpapi_key = 4711` is valid TOML, and the type is only a problem
    for the names doxo reads, so those are settled here, once, for the whole file. A name doxo has never heard
    of is left alone -- it is the researcher's own line, and nothing sends it anywhere.
    """
    for name in CREDENTIAL_NAMES:
        value = held.get(name)
        if value is not None and not isinstance(value, str):
            sys.exit(f"the credentials file {path} holds {name} as something other than text, {READ_TAIL}: "
                     f'write it as `name = "value"`')
    return held


def _spot(failure):
    """Where the file stopped parsing, as `line 3`."""
    found = SPOT.search(str(failure))
    return f"line {found.group(1)}" if found else "unreadable"


def written(name):
    """What the credentials file holds for `name`, as written, or None where it holds no such name.

    `file_values` has already refused a known name held as anything but text, so what comes back is text.
    """
    return file_values().get(name)


def credential(name):
    """The value of the credential `name`, or None when nothing sets it.

    The one place doxo looks a credential up, so a stage asks by name rather than reaching into the
    environment of its own accord. The environment first, where an empty value is the value it always was;
    then the file, where an empty value is a placeholder and not a credential (ADR 0007). Every caller names
    it in the code rather than building the name, which is what lets tests/test_credentials.py read a stage's
    needs out of its file.
    """
    held = os.environ.get(name)
    if held is not None:
        return held
    return written(name) or None


def state(name):
    """Where `name` is read from, in words: never its value, never its length, never part of it.

    The two places are not the same thing, and a report that only said "set" would hide it: a name the
    environment holds empty is set to nothing and goes out that way, while a name the file holds empty is not
    set at all and stops a stage (ADR 0007). `credential` is what a stage reads; this is the same rule seen
    from the outside, which is what a credential report prints.
    """
    held = os.environ.get(name)
    if held is not None:
        return FROM_ENVIRONMENT if held else f"{FROM_ENVIRONMENT}, set empty"
    written_value = written(name)
    if written_value is None:
        return NOT_SET
    return FROM_FILE if written_value else f"{NOT_SET}, blank in {FROM_FILE}"


def states():
    """Every credential doxo reads, each with where it comes from: the report a `keys` command prints."""
    return [(name, state(name)) for name in CREDENTIAL_NAMES]


def renamed():
    """Each credential of an earlier name that is still set, with the name doxo reads now: never a value.

    "Set" is what it means to `credential`: the environment holds the name, empty or not, or the credentials
    file holds a line for it. The file is read once, for the names above and for nothing else -- an old name
    is not in `CREDENTIAL_NAMES`, so `store` will not write one and nothing else here looks for one.

    This is the only place the old spellings are reached, and it takes their presence rather than their values:
    reading one as a credential would be the alias `RENAMED` above rules out, and no message built here can
    carry a key, because it names the variable and not what stands on it.
    """
    held = file_values()
    return [(old, new) for old, new in RENAMED
            if os.environ.get(old) is not None or held.get(old) is not None]


def stop_if_missing(*names):
    """Exit with one line naming every credential in `names` that nothing sets.

    Returns nothing when all of them are set. The names go out, never the values, and the line names the two
    places the fix lives -- the file, and the variable (bautheac/doxo#162): it does not name a command, because
    the command that sets a credential is #159's to land and its value form is not this tree's to promise.

    The file is opened here even where every name given is set in the environment, because a file doxo cannot
    read is worth stopping for before a stage opens its output: `sources.py` asks an optional key, Semantic
    Scholar's, only when it makes that request, which can be long after a Search's own files were opened.
    """
    file_values()  # read it here, while nothing of the run's is open: an unreadable file stops the run early
    missing = [name for name in names if credential(name) is None]
    if missing:
        listed = " and ".join(missing)
        one = len(missing) == 1
        sys.exit(f"no {listed} set: write {'it' if one else 'them'} into {credentials_file()} as "
                 f'`name = "value"`, or set {"it" if one else "them"} in the environment, '
                 "so nothing was written")


def store(name, value):
    """Write `name = "value"` into the credentials file and return its path. Nothing prints the value.

    Only a name doxo reads goes in, and only a value that looks like a credential for it: the refusal says
    what shape was expected and quotes nothing back, because a value typed wrong is still a value.

    The folder and the file are the researcher's alone -- 0700 and 0600, said as each is made, so a key never
    sits where another user of the machine can open it. The write lands as a finished file moved over the old
    one, so a run that dies halfway leaves the file it found rather than half of the new one. What the file
    holds besides `name` stays line for line, comments and blanks included, and only the line for `name` is
    replaced: a file whose text doxo cannot rewrite without changing another name is refused rather than
    quietly tidied.

    **The invariant:** every path into that file -- making the folder, taking the lock, reading what is there,
    writing the replacement -- goes through handling that names the file and never a value, and leaves the bytes
    it found. A new filesystem call in here without it is the bug this sentence exists to prevent, because the
    promise every stop line in this module makes is exactly that one line, not a traceback.
    """
    path = credentials_file()
    kept = refusal(name, value)
    if kept:
        sys.exit(f"doxo will not store {name}: {kept}, {write_tail(path)}")
    folder = path.parent
    with guarded(folder), _locked(folder):
        lines = existing_lines(path)
        if any(TABLE_LINE.match(line) for line in lines):
            sys.exit(f"doxo will not write the credentials file {path}: it holds a table, and doxo reads one "
                     f"flat list of names, {write_tail(path)}")
        text = ("\n".join([*[line for line in lines if key_of(line) != name],
                           f"{name} = {quoted(value)}"]) + "\n")
        _refuse_a_rewrite_that_loses_a_name(path, text, name, value)
        _write_0600(path, text)
    return path


def address(name):
    """Whether this name is one that holds a link or an address, rather than a key.

    Two of the names doxo reads are not opaque tokens: `zotero_api_url` is a URL, and the two places a source
    is asked for an e-mail address send one. A colon, a slash or an at-sign is the shape of the value those
    names want, and of nothing else: for any other name one of them means a link, a path or a user@host
    address was pasted where a key belongs, and the stage would send it as the key.
    """
    return name in ADDRESSES or name.endswith("_url")


def refusal(name, value):
    """Why this is not a credential worth storing under this name, or None where it is. Never the value."""
    if name not in CREDENTIAL_NAMES:
        return "doxo has no credential of that name, so the file would hold a line nothing reads"
    if not value.strip():
        return "an empty value is a placeholder, not a credential, and doxo would read the name as unset"
    if ONE_WORD.search(value):
        return "a credential is one word, with no space or line break in it"
    if CONTROL.search(value):
        return ("a credential holds no control character, and this value carries one: a paste brought more "
                "than the key")
    if not address(name) and SEPARATOR.search(value):
        return ("a credential holds no colon, slash or at-sign: what was given is a link, a path or an "
                "address, not the key the name stands for")
    if name in DEMO_KEYS and value.lower() == DEMO_KEYS[name]:
        return "that is the key a service hands out for trying it, which answers with a watermark"
    if name in ADDRESSES and not ADDRESS.search(value):
        return "this credential is an e-mail address, and there is no address in what was given"
    if name.endswith("_url") and not LINK.match(value):
        return "this credential is a link, so it has to start with http:// or https://"
    if name.endswith("_api_key") and len(value) < KEY_LENGTH:
        return f"a key shorter than {KEY_LENGTH} characters looks like a paste that came out short"
    return None


@contextlib.contextmanager
def _locked(folder):
    """One writer at a time, held across reading the file, checking it and replacing it.

    Two runs storing two different names can both read the file, both build a replacement, and both replace
    it: the last one to land drops what the other stored and says nothing went wrong. `_refuse_a_rewrite_that_
    loses_a_name` catches that today by re-reading at write time -- measured, two processes, 60 stores each,
    zero silent losses and one loud refusal -- but a refusal is the wrong answer for a setup command: the
    second writer did nothing wrong and is told to go away. So it waits instead.

    The lock is on a sidecar rather than on `credentials.toml` itself, whose inode the write replaces: a lock
    on a file that is about to be renamed away protects nothing. Where there is no `fcntl` there is no write
    either: the re-read refusal below narrows the window between reading and replacing, and does not close it --
    two processes can both pass it before either lands -- so a store that reported success on such a platform
    would be promising an atomicity this module cannot enforce. The guard stays because it does catch a file
    changed between the caller's read and its write; it is a narrowing, not a lock.

    Which wait the platform offers is settled in `LOCK`: `flock` takes the whole file, `os.locking` takes a
    byte range and is the name Windows answers with, and a platform with neither gets a refusal rather than a
    half-measure -- the re-read check in `store` narrows the read-to-replace window and does not close it. The
    byte-range branch has no test here: this box's CPython has no `os.locking` at all, and the repository has
    no Windows runner, so it is written against the documented call and waits for a platform to prove it.
    """
    try:  # the lock file is a filesystem call like the rest, so its failure is named, not raised
        handle = os.open(folder / "credentials.toml.lock", os.O_RDWR | os.O_CREAT, MODE_FILE)
    except OSError as failure:
        sys.exit(f"doxo cannot open the lock beside the credentials file {folder / 'credentials.toml'}: "
                 f"{failure.strerror or 'it is not writable'}, {write_tail(folder / 'credentials.toml')}")
    try:
        try:  # acquisition is the call a filesystem can refuse (ENOLCK, EOPNOTSUPP), so it is named here
            if LOCK == "flock":
                fcntl.flock(handle, fcntl.LOCK_EX)
            elif LOCK == "locking":
                _wait_for_bytes(handle)
        except OSError as failure:
            # Writing unlocked is exactly what this lock exists to prevent: two runs would each report
            # success, and the last to replace would silently drop the other's credential.
            sys.exit(f"doxo cannot lock the credentials file {folder / 'credentials.toml'}: "
                     f"{failure.strerror or 'the lock was refused'}, {write_tail(folder / 'credentials.toml')}")
        if LOCK is None:
            sys.exit(f"doxo cannot lock the credentials file {credentials_file()} on this platform, "
                     f"{write_tail(credentials_file())}: set the credential in the environment instead")
        yield
    finally:
        os.close(handle)


def _wait_for_bytes(handle, tries=200):
    """Hold the first byte of the lock file, waiting for whoever holds it now.

    `os.locking` has no wait-until-free mode that fails usefully -- `LK_LOCK` retries inside the interpreter for
    minutes before raising -- so this asks for the byte without waiting and retries here for ten seconds, which
    is one run finishing a write rather than a hung one, then says so in one line.
    """
    for _ in range(tries):
        try:
            os.locking(handle, os.LK_LOCKNB, 1)
            return
        except OSError:
            time.sleep(0.05)
    sys.exit(f"doxo is still waiting for another run to finish writing "
             f"{credentials_file()}, {write_tail(credentials_file())}")


def key_of(line):
    """The name a line of the file sets, or None where it sets none."""
    found = KEY_LINE.match(line)
    return next((part for part in found.groups() if part), None) if found else None


def quoted(value):
    """`value` as a TOML text value: only the quote and the backslash need an escape, because `refusal` has
    already turned away a space, a line break and any control character -- the rest of what TOML forbids in a
    basic string. `_refuse_a_rewrite_that_loses_a_name` parses the line anyway, so that claim is checked and
    not assumed."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def existing_lines(path):
    """The file's own lines, or one line saying doxo cannot use it: never a traceback, never a value.

    A *text* reader rather than `_parsed`, because the writer keeps the comments, the blank lines and the order
    of the names doxo does not own -- all of which parsing would discard. Same arms as `_parsed`: no file is
    nothing to keep, a file that cannot be opened and a file that is not text both refuse naming the file.
    """
    try:
        # utf-8, named: the reader of this file is `tomllib`, which demands utf-8, so the writer may not
        # follow the process's locale -- under an ASCII locale a valid file would read as broken, and a
        # non-ASCII value would be written in whatever the locale offers and then fail the next lookup.
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    except (OSError, UnicodeDecodeError) as failure:
        reason = failure.strerror if isinstance(failure, OSError) else None
        sys.exit(f"doxo cannot read the credentials file {path}: {reason or 'it is not text doxo can read'}, "
                 f"{write_tail(path)}")


@contextlib.contextmanager
def guarded(folder):
    """Make the config folder, and say it is 0700; or refuse in one line naming what lives in it.

    The folder holds the key file and its lock, so an uncreatable or unchmodable one is the same failure as an
    unreadable file: doxo declines and leaves nothing half-made.
    """
    file = folder / "credentials.toml"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        os.chmod(folder, MODE_FOLDER)  # said every time: mkdir's mode is cut by the umask, not doxo's
    except OSError as failure:
        sys.exit(f"doxo cannot use the folder of the credentials file {file}: "
                 f"{failure.strerror or 'it is not writable'}, {write_tail(file)}")
    yield


def _refuse_a_rewrite_that_loses_a_name(path, text, name, value):
    """Stop unless the text about to be persisted parses, holds `name` as `value`, and keeps the other names.

    This runs on every write, including the first one into an absent file -- which is the case that used to
    skip it, and the one that mattered: a value that serialises into TOML the parser refuses returned success,
    and every later stage then failed its preflight on a file it could not read, even a stage whose own keys
    were exported, because the file is read whole. A name doxo never reads is left alone, so a line of the
    researcher's own is no error.
    """
    lost = (f"doxo cannot rewrite the credentials file {path}: it holds a line doxo would change, "
            f"{write_tail(path)}")
    try:
        after = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        sys.exit(lost)
    if after.get(name) != value:
        sys.exit(lost)  # what doxo wrote is not what doxo would read: an escape it did not expect
    held = {key: had for key, had in file_values().items() if key != name}  # a bad file stops first
    if {key: had for key, had in after.items() if key != name} != held:
        sys.exit(lost)


def _write_0600(path, text):
    """Write `text` where only the researcher can read it, and move it into place in one step.

    The mode is said twice -- passed to `open`, then set on the finished part -- because a umask is allowed to
    take bits away from the one passed in, and `os.replace` moves a whole file, so an interrupted write leaves
    the file that was there before it, never half of this one. The part carries this run's own name, so a
    second `keys set` beside the first cannot have its half-written file unlinked by the other.
    """
    part = path.with_name(f"{path.name}.tmp.{os.getpid()}")  # this run's own, never another's to remove
    made = False
    try:
        handle = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, MODE_FILE)
        made = True
        with os.fdopen(handle, "w", encoding="utf-8") as opened:
            opened.write(text)
        os.chmod(part, MODE_FILE)
        os.replace(part, path)
    except OSError as failure:
        sys.exit(f"doxo could not write the credentials file {path}: "
                 f"{failure.strerror or 'the write failed'}, {write_tail(path)}")
    finally:
        # A part this run never opened belongs to whoever made it, and stays. Clearing it cannot fail the
        # run a second time: the file is already where it is, and a stray part says so in the folder.
        if made and part.exists():
            try:
                part.unlink()
            except OSError:
                pass
