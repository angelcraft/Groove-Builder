"""Diagnostic staging mode (GE-155 / GE-154 comment 7257065167; contract: DIAG_INSTALLER_CONTRACT.md @ 5c16651).

A SEPARATE, explicit mode: it prepares ONLY a brand-new `sd:/groove-diag/` root for the volatile diagnostic
engine profile. It never reads, writes, deletes, redirects or adopts anything under `sd:/groove/`, `atmosphere/`,
saves, JKSV, other mods or any pre-existing folder. The normal installer (installer.py) is unchanged and never
points here. No `engine.json`, no engine module, no subsdk/IPS, no saves, no game asset is ever written.

Layout created (and nothing else):
    groove-diag/levels/<id>/{manifest.json, timeline.gtf|gtl}   <= user-provided .groove packages, validated
    groove-diag/slots.json                                       <= groove-slots/1; slot A = e291e52f, slot B = 2247d7d8 (BY ID)
    groove-diag/profile.txt                                      <= exactly b"groove-diag/1\\n" (14 bytes), LAST
    groove-diag/.installer.mutex                                 <= permanent OS mutex (same design as normal mode)
    groove-diag/.installer/{lock,journal.json}                   <= gate sentinel + journal, removed when done
The engine's logs (groove-diag/log/**) are written later by the game, not by us.

Rules (GE-154):
  * the root must NOT exist (case-insensitively, also as file/link/junction). If something is there it is COPIED to
    the PC, listed with SHA-256, and the installer STOPS having deleted nothing (DIAG_ROOT_EXISTS).
  * packages must pass the same strict validation as normal mode (the 3 valid / 113 invalid corpus) and be
    compatible with the registry (A/B, groove-slots/1). By default only the repo's synthetic ids A/B are accepted and
    they are placed in their slot BY ID, whatever order they were passed in (see testkit.py: corpus fixtures vs the
    pinned GE-151 kit, version 1.2.0, never mixed);
    anything else needs an explicit allow-id. At most 2 packages. No engine.json is read or emitted: a fixed
    diagnostic target (no production marker) is used for the compatibility check.
  * inventory (relative path, size, SHA-256) is written OUTSIDE the SD copy, on the PC, BEFORE the first SD write.
  * profile.txt is published last (tmp + atomic replace) after the whole tree and every hash has been verified.
  * mutex + sentinel + journal live inside groove-diag. Gate = sentinel OR journal present.
  * uninstall removes only files of the inventory whose SHA-256 still matches (profile first), then only EMPTY
    directories. Any discrepancy (changed file, unknown file, link) stops it before the first removal and keeps
    the evidence. New engine logs are copied to the PC separately and are NOT deleted unless explicitly requested
    after a verified copy. No recursive delete anywhere.
  * the journal and the inventory are untrusted input: strict schema, derived paths only, hashes verified before
    mutation. Hashes detect inconsistency; they do not authenticate (offline, trusted file system).
Linux fault injection is not proof of FAT/exFAT power-loss durability.
"""
import hashlib
import json
import os
import re
import secrets
import stat
import time

from . import __version__, jsonstrict
from . import slots as slotreg
from . import testkit
from .engine import BASE_CAPS, check_compat, make_target
from .errors import InstallError
from .fsops import FS
from .lock import InstallerLock
from .manifest import valid_id_syntax, load_json_strict
from .safefs import check_chain, check_tree, is_link_like, lstat_or_none, read_bounded
from .validator import validate_installed, validate_package

DIAG_DIR = "groove-diag"
PROFILE_BYTES = b"groove-diag/1\n"
STATE_DIR = ".installer"
MUTEX_NAME = ".installer.mutex"
JOURNAL_FORMAT = "groove-diag-journal/1"
INVENTORY_FORMAT = "groove-diag-inventory/1"
# The two synthetic A/B ids and the two contents allowed to carry them ("corpus" fixtures vs the pinned GE-151 "v0-kit",
# version 1.2.0) live in testkit.py. Slots are assigned BY ID (e291e52f = A, 2247d7d8 = B), never by argument order.
SYNTH_IDS = frozenset((*testkit.SLOT_IDS, testkit.C_ID))
DIAG_BUILD_ID = "03FF4A3BEC96BDE3A2E37CE3AA4CAA0CAE8935A8"
DIAG_CAPS = list(BASE_CAPS) + ["timeline.gtf", "timeline.gtl"]
MAX_PACKAGES = 2
MAX_ENTRIES = 8
MAX_FILE = 64 * 1024
MAX_JSON = 16 * 1024
MAX_COPY_FILE = 256 * 1024 * 1024
MAX_COPY_FILES = 50000
EMPTY_SHA = hashlib.sha256(b"").hexdigest()
HEX64 = re.compile(r"[0-9a-f]{64}")
HEX12 = re.compile(r"[0-9a-f]{12}")
KEEP_CODES = ("DIAG_DISCREPANCY", "DIAG_JOURNAL_CORRUPT", "DIAG_JOURNAL_TAMPERED")
LEVEL_PATH = re.compile(r"levels/([^/]+)/(manifest\.json|timeline\.gtf|timeline\.gtl)")


class DiagError(InstallError):
    def __init__(self, code, message, details=None):
        super().__init__(code, message)
        self.details = details or {}


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def default_inventory_dir():
    return os.path.join(os.path.expanduser("~"), "GrooveInstaller", "diag")


def _norm(name):
    return name.rstrip(" .").casefold()


def valid_diag_path(p):
    if not isinstance(p, str):
        return False
    if p in ("slots.json", "profile.txt"):
        return True
    m = LEVEL_PATH.fullmatch(p)
    return bool(m) and valid_id_syntax(m.group(1))


def _dirs_of(entries):
    """Directories derived from the file list (never from free-form input), deepest first."""
    ds = set()
    for e in entries:
        parts = e["path"].split("/")[:-1]
        for i in range(1, len(parts) + 1):
            ds.add("/".join(parts[:i]))
    return sorted(ds, key=lambda d: (-d.count("/"), d))


def validate_entries(entries, what):
    def bad(msg):
        raise DiagError("DIAG_JOURNAL_CORRUPT", f"{what}: {msg}")
    if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_ENTRIES:
        bad("file list must have 1..%d entries" % MAX_ENTRIES)
    seen = set()
    for i, e in enumerate(entries):
        if not isinstance(e, dict) or set(e) != {"path", "size", "sha256"}:
            bad("entry keys must be exactly path, size, sha256")
        if not valid_diag_path(e["path"]):
            bad(f"path not allowed: {e['path']!r}")
        if not jsonstrict.is_int(e["size"]) or not 0 <= e["size"] <= MAX_FILE:
            bad("invalid size")
        if not (isinstance(e["sha256"], str) and HEX64.fullmatch(e["sha256"])):
            bad("invalid sha256")
        k = e["path"].casefold()
        if k in seen:
            bad(f"duplicate or case-colliding path {e['path']}")
        seen.add(k)
        if e["path"] == "profile.txt" and i != len(entries) - 1:
            bad("profile.txt must be the last entry")
    return entries


# ----------------------------------------------------------------------------------------------- plan
class Plan:
    def __init__(self, packages, files):
        self.packages, self.files = packages, files   # files: {relpath: bytes}, profile LAST
        reg = slotreg.parse(files["slots.json"])
        self.slots = {x["id"]: "AB"[x["index"]] for x in reg["slots"] if x["id"]}   # decided by ID, see testkit

    def entries(self):
        return [{"path": p, "size": len(b), "sha256": _sha(b)} for p, b in self.files.items()]


def _check_kits(pkgs):
    """Content gates for the A/B ids: version 1.2.0 only as the pinned kit bytes; corpus and kit never mixed; an A/B
    package never installs together with an outside (developer-allowed) package."""
    kinds = [testkit.classify(p) for p in pkgs]
    for p, k in zip(pkgs, kinds):
        if k == "phase3c-modified":
            raise DiagError("DIAG_PACKAGE_NOT_ALLOWED", "Custom Remix C requires its reviewed version and exact package SHA-256",
                            {"expected_sha256": testkit.C_SHA256, "actual_sha256": p.sha256})
        if k == "v0-kit-modified":
            want = testkit.KIT_SHA256[testkit.slot_index(p.id)]
            raise DiagError("DIAG_PACKAGE_NOT_ALLOWED",
                            f"{p.id}: version {testkit.KIT_VERSION} is reserved for the pinned test kit "
                            f"(expected package SHA-256 {want}, got {p.sha256})",
                            {"expected_sha256": want, "actual_sha256": p.sha256})
    named = {k for k in kinds if k}
    if len(named) > 1 or (named and None in kinds):
        raise DiagError("DIAG_PACKAGE_NOT_ALLOWED", "packages from different synthetic kits (or a kit package plus "
                        "an outside package) cannot be installed together; use the corpus pair or the v0 kit pair")


def canonical_order(pkgs):
    """A (e291e52f) first, then B (2247d7d8), independent of the order the caller passed; outside ids keep their order."""
    return sorted(pkgs, key=lambda p: (0, testkit.slot_index(p.id)) if p.id in testkit.SLOT_IDS else (1, 0))


_ENGINE_KEYS = {"format", "profile", "id", "version", "title", "engine_min", "engine_contract", "adapter",
                "timeline", "required_capabilities", "results"}


def _engine_words(line, gtf):
    """First three words of a timeline line, split like v0_loader.cpp (comments: '#', and '//' for gtf)."""
    def stop(i):
        return line[i:i + 1] == b"#" or (gtf and line[i:i + 2] == b"//")
    i, n, words = 0, len(line), []
    while i < n and line[i] in b" \t\r":
        i += 1
    while i < n and not stop(i) and len(words) < 3:
        j = i
        while j < n and not stop(j) and line[j] not in b" \t\r":
            j += 1
        if j - i > 255:
            return None
        words.append(line[i:j])
        i = j
        while i < n and line[i] in b" \t\r":
            i += 1
    return words


def engine_loader_problems(files):
    """Mirror of what Codex's native loader (engine/src/v0_loader.cpp @ grok/engine-b2-integration) accepts from
    groove-diag: exact manifest keys/values, registry reference, timeline directive counts and sizes. A package our
    validator accepts but the loader would refuse must not be installed. (The native build is the oracle in
    tests/package/test_engine_native.py when an engine checkout is available.)"""
    problems = []
    try:
        reg = slotreg.parse(files["slots.json"])
    except InstallError as e:
        return [f"slots.json: {e.message}"]
    ids = [s["id"] for s in reg["slots"] if s["id"]]
    for pid in ids:
        mraw, name = files.get(f"levels/{pid}/manifest.json"), None
        if mraw is None:
            problems.append(f"{pid}: no manifest.json")
            continue
        if len(mraw) > 16384:
            problems.append(f"{pid}: manifest > 16384 bytes")
        try:
            m = load_json_strict(mraw)
        except Exception as e:                                     # noqa: BLE001 - reported, never raised here
            problems.append(f"{pid}: manifest unreadable ({e})")
            continue
        if not isinstance(m, dict) or set(m) != _ENGINE_KEYS:
            problems.append(f"{pid}: manifest keys differ from the 11 the engine requires")
            continue
        tl = m["timeline"]
        fmt = tl.get("format") if isinstance(tl, dict) else None
        want = {"format": "groove-package/1", "profile": "runtime", "engine_contract": 1, "adapter": "multi",
                "results": "custom", "id": pid}
        for k, v in want.items():
            if m[k] != v or type(m[k]) is not type(v):
                problems.append(f"{pid}: {k} must be {v!r}")
        if fmt not in ("gtf", "gtl") or not isinstance(tl, dict) or set(tl) != {"format", "path"} \
                or tl["path"] != f"timeline.{fmt}":
            problems.append(f"{pid}: timeline must be {{format: gtf|gtl, path: timeline.<format>}}")
            continue
        if m["required_capabilities"] != [f"timeline.{fmt}"]:
            problems.append(f"{pid}: required_capabilities must be exactly [timeline.{fmt}]")
        em = m["engine_min"]
        mm = re.fullmatch(r"(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})", em) \
            if isinstance(em, str) else None
        if not mm or int(mm.group(1)) != 0 or not (int(mm.group(2)) < 6 or (int(mm.group(2)) == 6 and int(mm.group(3)) == 0)):
            problems.append(f"{pid}: engine_min must be <= 0.6.0")
        t = m["title"]
        if not isinstance(t, str) or not t.strip(" ") or len(t.encode("utf-8")) > 95 or \
                any(ord(c) < 32 or ord(c) == 127 or 0x80 <= ord(c) <= 0x9F for c in t):
            problems.append(f"{pid}: title is blank, too long or has control characters")
        traw = files.get(f"levels/{pid}/timeline.{fmt}")
        if traw is None or not 0 < len(traw) <= 61440:
            problems.append(f"{pid}: timeline missing or larger than 61440 bytes")
            continue
        start = results = 0
        for line in traw.split(b"\n"):
            words = _engine_words(line, fmt == "gtf")
            if words is None:
                problems.append(f"{pid}: a timeline word is longer than 255 bytes")
                break
            if not words:
                continue
            w0 = words[0].lower()
            if w0 in (b"match", b"force", b"disable"):
                problems.append(f"{pid}: timeline uses the legacy directive {w0.decode()}")
            if w0 == b"start":
                start += 1
            if w0 == b"results":
                results += 1
                if len(words) != 2 or words[1] != b"exit":
                    problems.append(f"{pid}: only 'results exit' is accepted")
        if start != 1 or results != 1:
            problems.append(f"{pid}: timeline needs exactly one start and one results exit")
    return problems


def build_plan(package_bytes, allow_ids=()):
    """Validate everything BEFORE any filesystem access. Raises PackageError / InstallError."""
    if not isinstance(package_bytes, (list, tuple)) or not 1 <= len(package_bytes) <= MAX_PACKAGES:
        raise DiagError("DIAG_PACKAGES", f"the diagnostic root takes 1..{MAX_PACKAGES} packages (slots A and B)")
    pkgs = [validate_package(b) for b in package_bytes]
    ids = [p.id for p in pkgs]
    if len(set(ids)) != len(ids):
        raise DiagError("DIAG_PACKAGES", "the same package id was given twice")
    allowed = SYNTH_IDS | set(allow_ids)
    for p in pkgs:
        if p.id not in allowed:
            raise DiagError("DIAG_PACKAGE_NOT_ALLOWED",
                            f"{p.id} is not one of the synthetic A/B test packages; pass an explicit allow-id "
                            "only for a package you generated yourself for this diagnostic")
    _check_kits(pkgs)
    pkgs = canonical_order(pkgs)
    tgt = make_target("0.6.0", 1, DIAG_BUILD_ID, DIAG_CAPS, "diagnostic profile groove-diag/1 (no production marker)")
    reg = slotreg.default_registry()
    for p in pkgs:
        check_compat(p, tgt)
    for idx, p in enumerate(pkgs):
        slot = testkit.slot_index(p.id)
        reg = slotreg.with_assignment(reg, idx if slot is None else slot, p.id)   # by ID: B alone stays in slot B
    files = {}
    for p in sorted(pkgs, key=lambda x: x.id):
        for name, body in sorted(p.files.items()):
            files[f"levels/{p.id}/{name}"] = body
    files["slots.json"] = slotreg.dumps(reg)
    problems = engine_loader_problems(files)
    if problems:
        raise DiagError("DIAG_ENGINE_CONTRACT", "the engine's loader would refuse this package: " + "; ".join(problems),
                        {"problems": problems})
    files["profile.txt"] = PROFILE_BYTES
    return Plan(pkgs, files)


# ----------------------------------------------------------------------------------- leftover preservation
def find_root_entries(sd):
    return sorted(n for n in os.listdir(sd) if _norm(n) == DIAG_DIR)


def _copy_out(src, dst):
    h = hashlib.sha256()
    n = 0
    with open(src, "rb") as f, open(dst, "xb") as g:
        while True:
            b = f.read(1 << 20)
            if not b:
                break
            n += len(b)
            if n > MAX_COPY_FILE:
                raise OSError("file larger than the copy cap")
            h.update(b)
            g.write(b)
        g.flush()
        os.fsync(g.fileno())
    return n, h.hexdigest()


def copy_tree_out(src_top, dest, label, rows, counter):
    """Copy a tree from the SD to the PC without following links; append (rel, kind, size, sha256) rows."""
    st = lstat_or_none(src_top)
    if st is None:
        return
    if is_link_like(st):
        rows.append((label, "LINK-NOT-FOLLOWED", 0, ""))
        return
    if stat.S_ISREG(st.st_mode):
        counter[0] += 1
        try:
            n, h = _copy_out(src_top, dest)
            rows.append((label, "file", n, h))
        except OSError as e:
            rows.append((label, f"UNREADABLE:{e.errno}", 0, ""))
        return
    if not stat.S_ISDIR(st.st_mode):
        rows.append((label, "SPECIAL", 0, ""))
        return
    os.makedirs(dest, exist_ok=True)
    rows.append((label, "dir", 0, ""))
    try:
        names = sorted(os.listdir(src_top))
    except OSError as e:
        rows.append((label + "/", f"UNREADABLE:{e.errno}", 0, ""))
        return
    for n in names:
        if counter[0] >= MAX_COPY_FILES:
            rows.append((label + "/" + n, "SKIPPED-TOO-MANY", 0, ""))
            continue
        copy_tree_out(os.path.join(src_top, n), os.path.join(dest, n), label + "/" + n, rows, counter)


def _write_listing(dest, rows, title):
    path = os.path.join(dest, "listing.tsv")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("# " + title + "\n# relative path\tkind\tsize\tsha256\n")
        for r in rows:
            f.write("\t".join(str(x) for x in r) + "\n")
    return path


def preserve_leftover(sd, names, evidence_dir):
    """Copy (read-only on the SD) + list what is at sd:/groove-diag, into a NEW folder on the PC."""
    os.makedirs(evidence_dir, exist_ok=True)
    dest = os.path.join(evidence_dir, "leftover-groove-diag-%s-%s" % (time.strftime("%Y%m%d-%H%M%S"),
                                                                       secrets.token_hex(3)))
    os.mkdir(dest)
    rows, counter = [], [0]
    for i, n in enumerate(names):
        copy_tree_out(os.path.join(sd, n), os.path.join(dest, "copy-%d" % i), n, rows, counter)
    listing = _write_listing(dest, rows, "leftover %s on the SD (copied, nothing deleted from the SD)" % DIAG_DIR)
    return {"evidence_dir": dest, "listing": listing, "names": names,
            "files": sum(1 for r in rows if r[1] == "file"),
            "links_not_followed": [r[0] for r in rows if r[1] == "LINK-NOT-FOLLOWED"],
            "unreadable": [r[0] for r in rows if r[1].startswith("UNREADABLE")],
            "inventory": [{"path": r[0], "kind": r[1], "size": r[2], "sha256": r[3]} for r in rows]}


# ------------------------------------------------------------------------------------------- inventory
def _canon(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=True).encode("ascii")


def inventory_obj(plan, install_id, state, sd_label):
    body = {"format": INVENTORY_FORMAT, "install_id": install_id, "state": state, "created": int(time.time()),
            "installer": __version__, "sd_root": sd_label, "profile": PROFILE_BYTES.decode("ascii").strip(),
            "packages": [{"id": p.id, "version": p.version, "package_sha256": p.sha256} for p in plan.packages],
            "files": plan.entries(), "infra": [MUTEX_NAME]}
    body["inventory_sha256"] = _sha(_canon(body))
    return body


def write_inventory(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    data = (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode("ascii")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def set_inventory_state(path, state):
    try:
        obj = load_inventory(path)
        body = {k: v for k, v in obj.items() if k != "inventory_sha256"}
        body["state"] = state
        body["updated"] = int(time.time())
        body["inventory_sha256"] = _sha(_canon(body))
        write_inventory(path, body)
        return True
    except (OSError, InstallError):
        return False


def load_inventory(path):
    def err(kind, msg=""):
        return DiagError("DIAG_INVENTORY_INVALID", f"inventory {path}: {msg or kind}")
    try:
        raw = read_bounded(path, MAX_JSON, "DIAG_INVENTORY_INVALID")
    except FileNotFoundError:
        raise DiagError("DIAG_INVENTORY_MISSING", f"inventory file {path} not found") from None
    obj = jsonstrict.loads(raw, MAX_JSON, err, 8)
    keys = {"format", "install_id", "state", "created", "installer", "sd_root", "profile", "packages", "files",
            "infra", "inventory_sha256"}
    if not isinstance(obj, dict) or not (keys <= set(obj) <= keys | {"updated"}):
        raise err("keys")
    if obj["format"] != INVENTORY_FORMAT:
        raise err("format")
    body = {k: v for k, v in obj.items() if k != "inventory_sha256"}
    if _sha(_canon(body)) != obj["inventory_sha256"]:
        raise DiagError("DIAG_INVENTORY_INVALID", f"inventory {path}: checksum mismatch (edited or damaged)")
    if not (isinstance(obj["install_id"], str) and HEX12.fullmatch(obj["install_id"])):
        raise err("install_id")
    if obj["state"] not in ("installing", "installed", "removed", "rolled-back"):
        raise err("state")
    if obj["infra"] != [MUTEX_NAME] or obj["profile"] != "groove-diag/1":
        raise err("infra/profile")
    try:
        validate_entries(obj["files"], "inventory")
    except DiagError as e:
        raise DiagError("DIAG_INVENTORY_INVALID", e.message) from None
    if obj["files"][-1]["path"] != "profile.txt" or not any(e["path"] == "slots.json" for e in obj["files"]):
        raise err("must end with profile.txt and include slots.json")
    return obj


# -------------------------------------------------------------------------------------------- journal
def validate_journal(j):
    def bad(msg):
        raise DiagError("DIAG_JOURNAL_CORRUPT", f"journal: {msg}")
    if not isinstance(j, dict) or set(j) != {"format", "install_id", "op", "state", "files"}:
        bad("unexpected keys")
    if j["format"] != JOURNAL_FORMAT:
        bad("unknown format")
    if not (isinstance(j["install_id"], str) and HEX12.fullmatch(j["install_id"])):
        bad("invalid install_id")
    if (j["op"], j["state"]) not in {("install", "staging"), ("install", "publishing"), ("install", "committed"),
                                     ("uninstall", "removing")}:
        bad("invalid op/state")
    validate_entries(j["files"], "journal")
    return j


class DiagSD:
    def __init__(self, sd_root, inventory_dir=None, fs=None):
        self.sd = os.path.abspath(sd_root)
        self.root = os.path.join(self.sd, DIAG_DIR)
        self.state = os.path.join(self.root, STATE_DIR)
        self.lock_path = os.path.join(self.state, "lock")
        self.journal_path = os.path.join(self.state, "journal.json")
        self.mutex_path = os.path.join(self.root, MUTEX_NAME)
        self.inv_dir = os.path.abspath(inventory_dir or default_inventory_dir())
        self.fs = fs or FS()

    # ---------------------------------------------------------------- helpers
    def p(self, rel):
        return os.path.join(self.root, *rel.split("/"))

    def _chk(self, *paths):
        for x in paths:
            check_chain(self.sd, x)

    def _check_sd(self):
        st = lstat_or_none(self.sd)
        if st is None:
            raise InstallError("SD_NOT_FOUND", f"SD root {self.sd} does not exist")
        if is_link_like(st):
            raise InstallError("SYMLINK_REFUSED", f"{self.sd} is a symlink/junction/reparse point")
        if not stat.S_ISDIR(st.st_mode):
            raise InstallError("SD_NOT_FOUND", f"SD root {self.sd} is not a directory")

    def _gate_files(self):
        return os.path.lexists(self.journal_path) or os.path.lexists(self.journal_path + ".tmp")

    def _write_journal(self, j):
        validate_journal(j)
        tmp = self.journal_path + ".tmp"
        self._chk(tmp)
        if os.path.lexists(tmp):
            self.fs.remove(tmp)
        self.fs.write_file(tmp, _canon(j))
        self.fs.replace(tmp, self.journal_path)

    def _read_journal(self):
        self._chk(self.journal_path)
        try:
            raw = read_bounded(self.journal_path, MAX_JSON, "DIAG_JOURNAL_CORRUPT")
        except FileNotFoundError:
            return None
        j = jsonstrict.loads(raw, MAX_JSON, lambda k, m: DiagError("DIAG_JOURNAL_CORRUPT", f"journal: {m}"), 4)
        return validate_journal(j)

    def _with_lock(self, fn, create_state=False):
        self._chk(self.root, self.state, self.mutex_path)
        if create_state:
            self.fs.mkdir(self.state)
        lk = InstallerLock(self.lock_path, self.mutex_path)
        lk.acquire()
        keep = False
        try:
            return fn()
        except InstallError as e:
            if e.code in KEEP_CODES or e.code == "DIAG_RECOVERY_NEEDED":
                keep = True
            raise
        except Exception:
            raise
        except BaseException:
            keep = True  # interrupted: gate stays closed until recover
            raise
        finally:
            if self._gate_files():
                keep = True
            lk.release(remove=not keep)

    def _finalize(self, clear_root):
        """After the lock was released: remove the empty state dir and, when asked, our mutex and the empty root.
        Only empty directories are removed (rmdir); never recursive."""
        pending = False
        try:
            if os.path.isdir(self.state) and not os.listdir(self.state) and not is_link_like(os.lstat(self.state)):
                self.fs.rmdir(self.state)
            if clear_root and os.path.lexists(self.mutex_path):
                st = os.lstat(self.mutex_path)
                if stat.S_ISREG(st.st_mode) and not is_link_like(st) and st.st_size == 0:
                    self.fs.remove(self.mutex_path)
            if clear_root and os.path.isdir(self.root) and not os.listdir(self.root) \
                    and not is_link_like(os.lstat(self.root)):
                self.fs.rmdir(self.root)
        except OSError:
            pending = True
        if clear_root and os.path.lexists(self.root):
            pending = True
        return pending

    # ------------------------------------------------------- verification / removal primitives
    def _read_entry(self, e):
        final = self.p(e["path"])
        self._chk(final)
        st = lstat_or_none(final)
        if st is None:
            return None, "missing"
        if is_link_like(st) or not stat.S_ISREG(st.st_mode):
            return None, "not-a-regular-file"
        try:
            data = read_bounded(final, e["size"] + 1, "DIAG_TOO_LARGE")
        except InstallError:
            return None, "size-differs"
        return data, "ok" if _sha(data) == e["sha256"] and len(data) == e["size"] else "hash-differs"

    def _classify_entries(self, entries, install_id):
        present, missing, mismatched, tmps = [], [], [], []
        for e in entries:
            _, st = self._read_entry(e)
            if st == "ok":
                present.append(e)
            elif st == "missing":
                missing.append(e["path"])
            else:
                mismatched.append({"path": e["path"], "problem": st})
            tmp = self.p(e["path"]) + ".tmp-" + install_id
            ts = lstat_or_none(tmp)
            if ts is not None:
                if is_link_like(ts) or not stat.S_ISREG(ts.st_mode):
                    mismatched.append({"path": e["path"] + ".tmp-" + install_id, "problem": "not-a-regular-file"})
                else:
                    tmps.append(tmp)
        return present, missing, mismatched, tmps

    def _remove_verified(self, entries, install_id):
        """Verify EVERYTHING first; only then remove (profile first), then empty dirs. Raises DIAG_DISCREPANCY."""
        present, missing, mismatched, tmps = self._classify_entries(entries, install_id)
        if mismatched:
            raise DiagError("DIAG_DISCREPANCY", "files differ from the inventory/journal; nothing was removed "
                            "(evidence retained)", {"mismatched": mismatched})
        for t in tmps:  # partial temp files of THIS install id (named by us) are never final content
            self.fs.remove(t)
        removed = []
        for e in reversed(present):
            self.fs.remove(self.p(e["path"]))
            removed.append(e["path"])
        for d in _dirs_of(entries):
            dp = self.p(d)
            if os.path.isdir(dp) and not is_link_like(os.lstat(dp)) and not os.listdir(dp):
                self.fs.rmdir(dp)
        return {"removed": removed, "already_missing": missing, "partial_temp_removed": len(tmps)}

    def _verify_layout(self, plan):
        """The whole tree is exactly what we planned (no stray entries) and every hash matches."""
        allowed_top = {STATE_DIR, MUTEX_NAME, "levels", "slots.json", "profile.txt"}
        top = set(os.listdir(self.root))
        if not top <= allowed_top:
            raise DiagError("DIAG_DISCREPANCY", f"unexpected entries in {DIAG_DIR}: {sorted(top - allowed_top)}",
                            {"mismatched": [{"path": n, "problem": "unexpected"} for n in sorted(top - allowed_top)]})
        want = {}
        for p in plan.files:
            m = LEVEL_PATH.fullmatch(p)
            if m:
                want.setdefault(m.group(1), set()).add(m.group(2))
        levels = self.p("levels")
        if os.path.isdir(levels) and set(os.listdir(levels)) != set(want):
            raise DiagError("DIAG_DISCREPANCY", "levels/ differs from the plan")
        for pid, names in want.items():
            if set(os.listdir(os.path.join(levels, pid))) != names:
                raise DiagError("DIAG_DISCREPANCY", f"levels/{pid} differs from the plan")
        files = {}
        for e in plan.entries():
            if e["path"] == "profile.txt" and not os.path.lexists(self.p("profile.txt")):
                continue
            data, st = self._read_entry(e)
            if st != "ok":
                raise DiagError("DIAG_DISCREPANCY", f"{e['path']}: {st}", {"mismatched": [{"path": e["path"], "problem": st}]})
            m = LEVEL_PATH.fullmatch(e["path"])
            if m:
                files.setdefault(m.group(1), {})[m.group(2)] = data
        for pid, fl in files.items():  # same re-validation as `assign` uses for installed levels
            try:
                validate_installed(fl, pid)
            except InstallError:
                raise
            except Exception as ex:  # PackageError
                raise DiagError("DIAG_DISCREPANCY", f"level {pid} fails validation: {ex}") from None
        slotreg.parse(plan.files["slots.json"])

    # ------------------------------------------------------------------------------ install
    def install(self, package_bytes, allow_ids=(), evidence_dir=None):
        plan = build_plan(package_bytes, allow_ids)             # no filesystem access yet
        self._check_sd()
        names = find_root_entries(self.sd)
        if names:
            ev = preserve_leftover(self.sd, names, evidence_dir or os.path.join(self.inv_dir, "evidence"))
            hint = " (it has an interrupted installer journal: run diag-recover)" \
                if os.path.lexists(self.journal_path) else ""
            raise DiagError("DIAG_ROOT_EXISTS",
                            f"{names} already exists on the SD{hint}. It was COPIED to {ev['evidence_dir']} and listed; "
                            "nothing was changed or deleted. Decide what to do with it, then retry.", ev)
        install_id = secrets.token_hex(6)
        entries = plan.entries()
        inv_path = os.path.join(self.inv_dir, f"groove-diag-{install_id}.inventory.json")
        write_inventory(inv_path, inventory_obj(plan, install_id, "installing", self.sd))  # BEFORE any SD write
        j = {"format": JOURNAL_FORMAT, "install_id": install_id, "op": "install", "state": "staging", "files": entries}
        st = {"rolled_back": False, "debris": False}

        def body():
            try:
                self._write_journal(j)
                levels = {m.group(1) for p in plan.files for m in [LEVEL_PATH.fullmatch(p)] if m}
                if levels:
                    self.fs.mkdir(self.p("levels"))
                    for pid in sorted(levels):
                        self.fs.mkdir(self.p("levels/" + pid))
                for pth, data in plan.files.items():
                    if pth != "profile.txt":
                        self._put(pth, data, install_id)
                self._verify_layout(plan)
                self._write_journal(dict(j, state="publishing"))
                self._put("profile.txt", PROFILE_BYTES, install_id)  # LAST, atomic
                self._verify_layout(plan)
                self._write_journal(dict(j, state="committed"))
            except Exception:
                self._rollback_in_lock(entries, install_id, st)
                raise
            try:
                self.fs.remove(self.journal_path)
            except OSError:
                st["cleanup_pending"] = True  # committed; `diag-recover` rolls forward and finishes the cleanup

        try:
            try:
                self.fs.mkdir_new(self.root)
            except FileExistsError:
                raise DiagError("DIAG_ROOT_EXISTS", f"{DIAG_DIR} appeared on the SD while installing; nothing of ours "
                                "was written. Run again to copy and list it.") from None
            st["debris"] = True
            self.fs.mkdir(self.state)
            self._with_lock(body)
        except Exception as e:
            if st["debris"] and (st["rolled_back"] or self._debris_only()):
                self._finalize(clear_root=True)
            if st["rolled_back"]:
                set_inventory_state(inv_path, "rolled-back")
            raise e
        pending = self._finalize(clear_root=False) or st.get("cleanup_pending", False)
        set_inventory_state(inv_path, "installed")             # informational; removal never depends on it
        return {"action": "diag-install", "install_id": install_id, "root": self.root, "inventory": inv_path,
                "profile": "groove-diag/1", "files": entries, "packages": [
                    {"id": p.id, "version": p.version, "slot": plan.slots[p.id]} for p in plan.packages],
                "cleanup_pending": pending}

    def _put(self, rel, data, install_id):
        final = self.p(rel)
        tmp = final + ".tmp-" + install_id
        self._chk(final, tmp)
        self.fs.write_file(tmp, data)
        self.fs.replace(tmp, final)

    def _rollback_in_lock(self, entries, install_id, st):
        """In-process failure: undo what we added (verified), keep the gate if anything is unexpected."""
        if os.path.lexists(self.journal_path + ".tmp"):
            self.fs.remove(self.journal_path + ".tmp")
        self._remove_verified(entries, install_id)
        if os.path.lexists(self.journal_path):
            self.fs.remove(self.journal_path)
        st["rolled_back"] = True

    # ------------------------------------------------------------------------------- recover
    def _debris_only(self):
        """Root holds nothing but installer scaffolding (crash right after creating it)."""
        try:
            top = set(os.listdir(self.root))
        except OSError:
            return False
        if not top <= {STATE_DIR, MUTEX_NAME}:
            return False
        if STATE_DIR in top:
            sp = self.state
            if is_link_like(os.lstat(sp)) or not set(os.listdir(sp)) <= {"lock", "journal.json.tmp"}:
                return False
        return True

    def recover(self):
        """Finish or undo an interrupted install/uninstall under the lock. Touches nothing that is not ours."""
        self._check_sd()
        names = find_root_entries(self.sd)
        if not names:
            return {"result": "clean"}
        if names != [DIAG_DIR]:
            raise DiagError("DIAG_ROOT_CASE_COLLISION", f"{names}: not touching a differently-cased folder")
        self._chk(self.root)
        check_tree(self.root)
        if not os.path.lexists(self.state):
            if self._debris_only():
                return {"result": "cleared-debris", "cleanup_pending": self._finalize(clear_root=True)}
            return {"result": "clean", "note": "no installer state in groove-diag; nothing of ours to recover"}
        out = {}

        def body():
            j = self._read_journal()
            if j is None:
                if os.path.lexists(self.journal_path + ".tmp"):
                    self.fs.remove(self.journal_path + ".tmp")
                out["result"] = "no-journal"
                out["clear"] = self._debris_only()
                return
            iid, ents = j["install_id"], j["files"]
            if j["op"] == "install" and j["state"] == "committed":
                _, _, mism, _ = self._classify_entries(ents, iid)
                if mism:
                    raise DiagError("DIAG_DISCREPANCY", "committed tree differs from the journal", {"mismatched": mism})
                self.fs.remove(self.journal_path)
                out["result"] = "rolled-forward"
                out["clear"] = False
                return
            r = self._remove_verified(ents, iid)
            if os.path.lexists(self.journal_path + ".tmp"):
                self.fs.remove(self.journal_path + ".tmp")
            self.fs.remove(self.journal_path)
            out.update(r)
            out["result"] = "rolled-back" if j["op"] == "install" else "uninstall-completed"
            out["clear"] = True

        self._with_lock(body)
        out["cleanup_pending"] = self._finalize(clear_root=bool(out.get("clear")))
        out.pop("clear", None)
        return out

    # ------------------------------------------------------------------------------- status
    def _walk_root(self, entries, install_id):
        """Read-only classification of everything under groove-diag (links are reported, never followed)."""
        exp_dirs = set(_dirs_of(entries))
        exp_files = {e["path"] for e in entries}
        res = {"extras": [], "logs": [], "links": [], "journal": False, "sentinel": False, "mutex": False}
        for d, dirs, files in os.walk(self.root, followlinks=False):
            rel_d = os.path.relpath(d, self.root).replace(os.sep, "/")
            rel_d = "" if rel_d == "." else rel_d
            for n in list(dirs) + list(files):
                rel = (rel_d + "/" + n) if rel_d else n
                lst = os.lstat(os.path.join(d, n))
                if is_link_like(lst):
                    res["links"].append(rel)
                    if n in dirs:
                        dirs.remove(n)
                    continue
                if rel in exp_files or rel in exp_dirs:
                    continue
                if rel == MUTEX_NAME:
                    res["mutex"] = True
                    if lst.st_size != 0:
                        res["extras"].append(rel)
                elif rel == STATE_DIR:
                    pass
                elif rel_d == STATE_DIR:
                    if n == "journal.json":
                        res["journal"] = True
                    elif n == "lock":
                        res["sentinel"] = True
                    elif n == "journal.json.tmp":
                        res["journal"] = True
                    else:
                        res["extras"].append(rel)
                elif rel.startswith(("log/", "save/")):
                    # engine-created artifacts (the diagnostic engine mkdirs log/ and save/ and writes there):
                    # copied to the PC and kept, never reported as foreign and never deleted without the flag
                    if n in files:
                        res["logs"].append(rel)
                elif rel in ("log", "save") and n in dirs:
                    pass
                elif install_id and rel.endswith(".tmp-" + install_id):
                    pass
                else:
                    res["extras"].append(rel)
        return res

    def status(self, inventory_path=None):
        self._check_sd()
        out = {"sd": self.sd, "root_present": False, "root_names": [], "profile": "absent", "gate": {},
               "problems": [], "inventory": None}
        names = find_root_entries(self.sd)
        out["root_names"] = names
        out["root_present"] = bool(names)
        if names and names != [DIAG_DIR]:
            out["problems"].append(f"differently-cased entries {names}: refusing to treat them as ours")
            return out
        if not names:
            return out
        self._chk(self.root)
        rst = os.lstat(self.root)
        if is_link_like(rst) or not stat.S_ISDIR(rst.st_mode):
            out["problems"].append("groove-diag is a link/junction or not a directory: not followed")
            return out
        pst = lstat_or_none(self.p("profile.txt"))
        if pst is not None:
            if is_link_like(pst) or not stat.S_ISREG(pst.st_mode):
                out["profile"] = "not-a-regular-file"
            else:
                out["profile"] = "correct" if read_bounded(self.p("profile.txt"), 64, "DIAG_TOO_LARGE") == PROFILE_BYTES \
                    else "incorrect"
        entries, iid = [], None
        if inventory_path:
            inv = load_inventory(inventory_path)
            entries, iid = inv["files"], inv["install_id"]
            present, missing, mism, tmps = self._classify_entries(entries, iid)
            out["inventory"] = {"install_id": iid, "state": inv["state"], "ok": [e["path"] for e in present],
                                "missing": missing, "mismatched": mism}
            if mism:
                out["problems"].append("files differ from the inventory")
        w = self._walk_root(entries, iid)
        out["gate"] = {"journal": w["journal"], "sentinel": w["sentinel"], "mutex_file": w["mutex"]}
        out["logs"] = w["logs"]
        if w["links"]:
            out["problems"].append(f"links/junctions inside groove-diag (never followed): {w['links']}")
        if inventory_path and w["extras"]:
            out["problems"].append(f"entries not in the inventory: {w['extras']}")
        if w["journal"] or w["sentinel"]:
            out["problems"].append("interrupted or running installer (gate closed): run diag-recover")
        if out["profile"] in ("incorrect", "not-a-regular-file"):
            out["problems"].append("profile.txt is not exactly 'groove-diag/1' + LF: the diagnostic engine will refuse it")
        return out

    # ------------------------------------------------------------------------------ uninstall
    def _collect_logs(self, logs, install_id, collect_dir):
        if not logs:
            return None
        dest = os.path.join(collect_dir, "collected-%s-%s-%s" % (install_id, time.strftime("%Y%m%d-%H%M%S"),
                                                                 secrets.token_hex(3)))
        os.makedirs(dest)
        rows, counter = [], [0]
        for rel in logs:
            src = self.p(rel)
            self._chk(src)
            target = os.path.join(dest, *rel.split("/"))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            copy_tree_out(src, target, rel, rows, counter)
        listing = _write_listing(dest, rows, "engine logs collected from groove-diag (originals kept on the SD)")
        bad = [r[0] for r in rows if r[1] != "file"]
        if bad:
            raise DiagError("DIAG_DISCREPANCY", f"logs could not be copied safely: {bad}", {"mismatched": [
                {"path": b, "problem": "log-not-copied"} for b in bad]})
        return {"dir": dest, "listing": listing, "files": {r[0]: r[3] for r in rows if r[1] == "file"}}

    def uninstall(self, inventory_path, collect_dir=None, remove_collected_logs=False):
        inv = load_inventory(inventory_path)
        entries, iid = inv["files"], inv["install_id"]
        self._check_sd()
        names = find_root_entries(self.sd)
        if not names:
            if inv["state"] not in ("removed", "rolled-back"):
                set_inventory_state(inventory_path, "removed")
            return {"action": "diag-uninstall", "result": "root-absent", "removed": [], "kept": []}
        if names != [DIAG_DIR]:
            raise DiagError("DIAG_ROOT_CASE_COLLISION", f"{names}: refusing to act on a differently-cased folder")
        self._chk(self.root)
        check_tree(self.root)          # links/junctions/reparse points anywhere inside: refuse, touch nothing
        cdir = collect_dir or os.path.join(self.inv_dir, "collected")

        def survey():
            w = self._walk_root(entries, iid)
            if w["journal"]:
                raise DiagError("DIAG_RECOVERY_NEEDED", "an interrupted installer journal exists: run diag-recover first")
            present, missing, mism, tmps = self._classify_entries(entries, iid)
            probs = list(mism) + [{"path": x, "problem": "not-in-inventory"} for x in w["extras"]]
            return w, present, missing, tmps, probs

        w, present, missing, tmps, probs = survey()             # READ-ONLY: nothing created on the SD yet
        collected = self._collect_logs(w["logs"], iid, cdir)    # evidence copy first, even if we then stop
        if probs:
            raise DiagError("DIAG_DISCREPANCY", "groove-diag differs from the inventory; nothing was removed",
                            {"mismatched": probs, "collected_logs": collected})
        out = {}

        def body():
            w2, present2, missing2, tmps2, probs2 = survey()    # again, now holding the lock
            if probs2:
                raise DiagError("DIAG_DISCREPANCY", "groove-diag changed while locking; nothing was removed",
                                {"mismatched": probs2})
            if present2:
                j = {"format": JOURNAL_FORMAT, "install_id": iid, "op": "uninstall", "state": "removing",
                     "files": present2}
                self._write_journal(j)
            r = self._remove_verified(entries, iid)
            kept = list(w2["logs"])
            if remove_collected_logs and collected:
                for rel in w2["logs"]:
                    data = read_bounded(self.p(rel), MAX_COPY_FILE, "DIAG_TOO_LARGE")
                    if _sha(data) != collected["files"].get(rel):
                        raise DiagError("DIAG_DISCREPANCY", f"{rel} changed after it was copied; kept",
                                        {"mismatched": [{"path": rel, "problem": "log-changed"}]})
                for rel in reversed(w2["logs"]):
                    self.fs.remove(self.p(rel))
                for dname in ("log", "save"):
                    dp = self.p(dname)
                    if os.path.isdir(dp) and not is_link_like(os.lstat(dp)) and not os.listdir(dp):
                        self.fs.rmdir(dp)
                kept = []
            else:
                dp = self.p("save")
                if os.path.isdir(dp) and not is_link_like(os.lstat(dp)) and not os.listdir(dp):
                    self.fs.rmdir(dp)
            if os.path.lexists(self.journal_path):
                self.fs.remove(self.journal_path)
            out.update(r)
            out["kept"] = kept

        self._with_lock(body, create_state=True)
        pending = self._finalize(clear_root=True)
        if os.path.lexists(self.root):
            out.setdefault("kept", [])
        set_inventory_state(inventory_path, "removed")
        out.update({"action": "diag-uninstall", "result": "removed", "root_removed": not os.path.lexists(self.root),
                    "collected_logs": collected,
                    "cleanup_pending": bool(pending and os.path.lexists(self.root) and not out.get("kept"))})
        return out
