"""Reviewable project configuration merges, with immutable byte-exact backups."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shlex
import stat
import tempfile
import tomllib


_BEGIN = "<!-- leancontext:begin -->"
_END = "<!-- leancontext:end -->"
_HOOK_LABEL = "LeanContext output budget"


def _instructions(root: Path, launcher: list[str], *, mcp: bool = False) -> str:
    run = shlex.join(launcher + ["run", "--"])
    recovery = shlex.join(launcher + ["recall-many", "REF", "G1"])
    extra = (" Optional MCP is for archived evidence or useful batched symbol queries, not ordinary reads."
             if mcp else "")
    return f"""{_BEGIN}
## LeanContext
Use native read/search/edit tools and short commands. Only for likely verbose tests, builds or logs, run `{run} COMMAND ARGS` from this project. Keep normal permissions and exit status. If needed, recover missing diagnostic groups together with `{recovery}` (F/D IDs for individual details); never rerun just to recover output. Absent tests are not proof of a fix. If unavailable, use native tools; do not retry a failed integration call blindly.{extra}
{_END}"""


def _managed_marker(root, name):
    path = _checked_path(root, name)
    if not path.exists():
        return False
    text = path.read_bytes().decode("utf-8")
    return _without_instructions(text) != text


def _check_cache_untracked(root):
    # An ignore rule cannot protect already-tracked private artifacts.
    import shutil
    import subprocess
    if not shutil.which('git'):
        return
    try:
        check=subprocess.run(['git','-C',str(root),'ls-files','-z','--','.leancontext/state'],
                             capture_output=True,timeout=5)
    except (OSError,subprocess.TimeoutExpired) as exc:
        raise ValueError('Cannot verify workspace cache tracking; choose --cache-location global') from exc
    if check.returncode==0 and check.stdout:
        raise ValueError('Private workspace cache is already tracked; untrack it or use --cache-location global')


def _ignore_cache(text, _):
    if text.splitlines() and text.splitlines()[-1] == "/state/":
        return text
    return text + ("\n" if text and not text.endswith("\n") else "") + "/state/\n"


def _merge_instructions(text: str, block: str) -> str:
    begins, ends = text.count(_BEGIN), text.count(_END)
    if begins == ends == 0:
        return text + ("\n\n" if text and not text.endswith("\n") else "\n" if text else "") + block + "\n"
    if begins != 1 or ends != 1 or text.index(_END) < text.index(_BEGIN):
        raise ValueError("Malformed or duplicate LeanContext instruction markers; no files changed")
    start, end = text.index(_BEGIN), text.index(_END) + len(_END)
    return text[:start] + block + text[end:]


def _object_pairs(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _json_object(text: str, path: Path) -> dict:
    try:
        data = json.loads(text.lstrip("\ufeff"), object_pairs_hook=_object_pairs) if text else {}
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Cannot merge invalid JSON in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return data


def _mapping(parent: dict, key: str) -> dict:
    if key not in parent:
        parent[key] = {}
    if not isinstance(parent[key], dict):
        raise ValueError(f"Cannot merge {key}: expected an object/table")
    return parent[key]


def _merge_mcp_json(text: str, path: Path, command: str, args: list[str]) -> str:
    original = _json_object(text, path)
    data = deepcopy(original)
    server = _mapping(_mapping(data, "mcpServers"), "leancontext")
    if "url" in server or server.get("type", "stdio") != "stdio":
        raise ValueError("An existing non-stdio server is named leancontext; rename it before setup")
    server.update({"command": command, "args": args})
    return text if data == original else json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def _merge_hooks(text: str, path: Path, launcher: list[str]) -> str:
    original = _json_object(text, path)
    data = deepcopy(original)
    hooks = _mapping(data, "hooks")
    entries = hooks.setdefault("PostToolUse", [])
    if not isinstance(entries, list):
        raise ValueError("hooks.PostToolUse must be an array")
    managed = {"matcher": "^Bash$", "hooks": [{
        "type": "command", "command": shlex.join(launcher + ["hook", "claude", "--root", str(path.parent.parent)]),
        "timeout": 10, "statusMessage": _HOOK_LABEL,
    }]}
    found = False
    updated = []
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("hooks"), list):
            raise ValueError("Each PostToolUse entry must contain a hooks array")
        old_hooks = entry["hooks"]
        ours = [h for h in old_hooks if isinstance(h, dict)
                and h.get("type") == "command" and h.get("statusMessage") == _HOOK_LABEL]
        if not ours:
            updated.append(entry)
            continue
        remaining = [h for h in old_hooks if h not in ours]
        if remaining:
            updated.append({**entry, "hooks": remaining})
        if not found:
            updated.append(managed)
            found = True
    if not found:
        updated.append(managed)
    hooks["PostToolUse"] = updated
    return text if data == original else json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def _equivalent(a: object, b: object) -> bool:
    if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
        return True
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_equivalent(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_equivalent(x, y) for x, y in zip(a, b))
    return a == b


def _table_path(line: str) -> tuple[str, ...] | None:
    """Read a normal TOML header with tomllib, including quoted key forms."""
    if not re.fullmatch(r"\s*\[[^\[\]\r\n]+\]\s*(?:#[^\r\n]*)?(?:\r?\n)?", line):
        return None
    try:
        data = tomllib.loads(line + "\n__leancontext_probe = true\n")
    except tomllib.TOMLDecodeError:
        return None
    parts = []
    while isinstance(data, dict) and len(data) == 1:
        key, value = next(iter(data.items()))
        if key == "__leancontext_probe":
            return tuple(parts)
        parts.append(key)
        data = value
    return None


def _replace_toml_fields(lines: list[str], values: dict, newline: str) -> list[str]:
    rendered = {key: f"{key} = {json.dumps(value, ensure_ascii=False)}{newline}"
                for key, value in values.items()}
    result = [lines[0] if lines[0].endswith("\n") else lines[0] + newline]
    found: set[str] = set()
    i = 1
    pattern = re.compile(r"^\s*(command|args|\"command\"|\"args\"|'command'|'args')\s*=")
    while i < len(lines):
        match = pattern.match(lines[i])
        if not match:
            result.append(lines[i])
            i += 1
            continue
        key = match.group(1).strip("\"'")
        end = i + 1
        while end <= len(lines):
            try:
                parsed = tomllib.loads("".join(lines[i:end]))
            except tomllib.TOMLDecodeError:
                end += 1
                continue
            if key in parsed:
                break
            end += 1
        if end > len(lines):
            raise ValueError(f"Cannot safely locate the TOML value for {key}")
        result.append(rendered[key])
        found.add(key)
        i = end
    for key in values.keys() - found:
        result.insert(1, rendered[key])
    return result


def _merge_codex(text: str, command: str, args: list[str]) -> str:
    try:
        original = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"Cannot merge invalid Codex TOML: {exc}") from exc
    expected = deepcopy(original)
    servers = _mapping(expected, "mcp_servers")
    existed = "leancontext" in servers
    server = _mapping(servers, "leancontext")
    if "url" in server:
        raise ValueError("An existing HTTP MCP server is named leancontext; rename it before setup")
    values = {"command": command, "args": args}
    server.update(values)
    if _equivalent(original, expected):
        return text
    newline = "\r\n" if "\r\n" in text else "\n"
    if not existed:
        separator = newline * (1 if text.endswith(("\n", "\r")) else 2) if text else ""
        replacement = text + separator + "[mcp_servers.leancontext]" + newline
        replacement += "".join(f"{key} = {json.dumps(value, ensure_ascii=False)}{newline}"
                               for key, value in values.items())
    else:
        lines = text.splitlines(keepends=True)
        start = next((i for i, line in enumerate(lines)
                      if _table_path(line) == ("mcp_servers", "leancontext")), None)
        if start is None:
            raise ValueError("Use an explicit [mcp_servers.leancontext] table before updating this TOML layout")
        end = next((i for i in range(start + 1, len(lines))
                    if _table_path(lines[i]) is not None or lines[i].lstrip().startswith("[[")), len(lines))
        replacement = "".join(lines[:start] + _replace_toml_fields(lines[start:end], values, newline) + lines[end:])
    try:
        merged = tomllib.loads(replacement)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError("Cannot safely merge this TOML layout; no files changed") from exc
    # Semantic validation makes even unusual strings/header layouts fail safely.
    if not _equivalent(merged, expected):
        raise ValueError("TOML merge would change unrelated settings; no files changed")
    return replacement


def _checked_path(root: Path, relative: str) -> Path:
    path = root / relative
    current = root
    for part in Path(relative).parts:
        current /= part
        if current.is_symlink():
            raise ValueError(f"Refusing symlink configuration path: {current}")
        if current != path and current.exists() and not current.is_dir():
            raise ValueError(f"Expected a configuration directory: {current}")
    if path.exists() and not path.is_file():
        raise ValueError(f"Expected a regular file: {path}")
    return path


def _atomic_write(path: Path, data: bytes, mode: int) -> None:
    fd, temporary = tempfile.mkstemp(prefix=".leancontext-write-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def setup_project(root: Path, agent: str, launcher: list[str], *,
                  hooks: bool | None = None, dry_run: bool = False, profile: str | None = None,
                  mcp: bool = False, cache_location: str = 'project') -> dict:
    """Plan or apply project-only integration, never global config or permissions.

    Returns full proposed contents for review. All parsing and merges finish
    before the first write. File replacement is atomic; backups retain exact
    prior bytes. Concurrent edits detected at application time abort the write.
    """
    root = Path(root).expanduser().resolve()
    if not root.is_dir():
        raise ValueError("Project root must be an existing directory")
    if agent not in {"codex", "claude", "both"}:
        raise ValueError("agent must be codex, claude, or both")
    if type(mcp) is not bool or cache_location not in ('project','global'):
        raise ValueError('Expected boolean mcp and project/global cache_location')
    if hooks and agent == "codex":
        raise ValueError("Automatic hooks are only supported for Claude Code")
    if (not isinstance(launcher, list) or not launcher
            or any(not isinstance(value, str) or not value or "\x00" in value
                   or "\n" in value or "\r" in value for value in launcher)):
        raise ValueError("launcher must be a nonempty list of executable/argument strings")
    launcher = list(launcher)
    server_args = launcher[1:] + ["serve", "--root", str(root)]
    block = _instructions(root, launcher, mcp=mcp)
    from .policy import load_config, workspace_cache
    previous = load_config(root)
    if cache_location == 'project':
        workspace_cache(root, require_ignore=False)
        _check_cache_untracked(root)
    report = _edit_project(root, agent, dry_run, lambda plan: _install_edits(
        plan, root, agent, launcher, server_args, block, hooks, profile, mcp, cache_location))
    report["integration"] = "mcp-opt-in" if mcp else "wrapper-only"
    report["cache_location"] = cache_location
    report["notes"].append("Native source tools remain preferred; optional MCP is not required.")
    if mcp and agent in ("codex", "both"):
        report["notes"].append("Codex may require project trust before loading project MCP; no trust setting is changed.")
    if cache_location == 'project' and previous['cache_location'] != 'project':
        from .store import Store
        old = Store.global_state_dir(root)
        if old.is_dir():
            report["notes"].append(f"Previous global cache retained: {old}. Use --state-dir with that path to recover older references.")
    return report


def _install_edits(plan, root, agent, launcher, server_args, block, hooks, profile, mcp, cache_location):
    from .policy import CONFIG, merged_config
    if cache_location == 'project':
        plan(".leancontext/.gitignore", _ignore_cache)
    plan(CONFIG, lambda text, _: merged_config(text,profile=profile,cache_location=cache_location))
    if agent in {"codex", "both"}:
        if mcp:
            plan(".codex/config.toml", lambda text, _: _merge_codex(text, launcher[0], server_args))
        else:
            owned = _managed_marker(root, "AGENTS.md")
            plan(".codex/config.toml", lambda text, _: _remove_codex(text, root, owned), existing_only=True)
        plan("AGENTS.md", lambda text, _: _merge_instructions(text, block))
    if agent in {"claude", "both"}:
        if mcp:
            plan(".mcp.json", lambda text, path: _merge_mcp_json(text, path, launcher[0], server_args))
        else:
            owned = _managed_marker(root, "CLAUDE.md")
            plan(".mcp.json", lambda text, path: _remove_claude(text, path, root, owned), existing_only=True)
        plan("CLAUDE.md", lambda text, _: _merge_instructions(text, block))
        if hooks is True:
            plan(".claude/settings.local.json", lambda text, path: _merge_hooks(text, path, launcher))
        elif hooks is False:
            plan(".claude/settings.local.json", _remove_hooks, existing_only=True)
        else:
            def refresh_existing(text, path):
                return _merge_hooks(text, path, launcher) if _remove_hooks(text, path) != text else text
            plan(".claude/settings.local.json", refresh_existing, existing_only=True)


def _edit_project(root, agent, dry_run, edits):
    """Preflight every edit; preserve exact private backups and atomic writes."""
    planned: list[tuple[Path, bytes | None, bytes, dict]] = []

    def plan(relative: str, merge, *, existing_only: bool = False) -> None:
        path = _checked_path(root, relative)
        before = path.read_bytes() if path.exists() else None
        if existing_only and before is None:
            return
        try:
            text = before.decode("utf-8") if before is not None else ""
        except UnicodeDecodeError as exc:
            raise ValueError(f"Expected UTF-8 in {path}") from exc
        content = merge(text, path)
        after = content.encode("utf-8")
        changed = before != after
        backup = None
        if changed and before is not None:
            digest = hashlib.sha256(before).hexdigest()[:12]
            backup = path.with_name(path.name + ".leancontext-backup." + digest)
            _checked_path(root, str(backup.relative_to(root)))
            if backup.exists() and backup.read_bytes() != before:
                raise ValueError(f"Conflicting backup file: {backup}")
        entry = {"path": str(path), "changed": changed, "content": content,
                 "backup": str(backup) if backup else None}
        planned.append((path, before, after, entry))

    edits(plan)
    report = {"root": str(root), "agent": agent, "dry_run": dry_run,
              "changed": any(item[3]["changed"] for item in planned),
              "files": [item[3] for item in planned],
              "notes": ["Restart the host and review its project trust/MCP prompts.",
                        "No global settings, model selection, or permission rules are changed."]}
    if dry_run:
        return report
    for path, before, after, entry in planned:
        if not entry["changed"]:
            continue
        _checked_path(root, str(path.relative_to(root)))
        current = path.read_bytes() if path.exists() else None
        if current != before:
            raise ValueError(f"Configuration changed during integration edit; rerun the command: {path}")
        path.parent.mkdir(parents=True, exist_ok=True)
        mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o600
        if entry["backup"]:
            backup = Path(entry["backup"])
            if not backup.exists():
                fd = os.open(backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                with os.fdopen(fd, "wb") as stream:
                    stream.write(before)
                    stream.flush()
                    os.fsync(stream.fileno())
        _atomic_write(path, after, mode)
    return report


def _without_instructions(text: str) -> str:
    begins, ends = text.count(_BEGIN), text.count(_END)
    if not begins and not ends:
        return text
    if begins != 1 or ends != 1 or text.index(_END) < text.index(_BEGIN):
        raise ValueError("Malformed LeanContext instruction markers; no files changed")
    start, end = text.index(_BEGIN), text.index(_END) + len(_END)
    return text[:start] + text[end:]


def _owned_server(server, root):
    if (not isinstance(server, dict) or set(server) - {"command", "args", "type"}
            or not isinstance(server.get("command"), str)
            or server.get("type", "stdio") != "stdio"
            or not isinstance(server.get("args"), list)
            or not all(isinstance(a, str) for a in server["args"])
            or server["args"][-3:] != ["serve", "--root", str(root)]):
        raise ValueError("LeanContext server has custom or unrecognized settings; remove it manually")


def _remove_codex(text, root, marked):
    original = tomllib.loads(text)
    servers = original.get("mcp_servers", {})
    if not isinstance(servers, dict):
        raise ValueError("Invalid mcp_servers table")
    if "leancontext" not in servers:
        return text
    if not marked:
        raise ValueError("Missing managed AGENTS.md marker; refusing to remove an unowned server")
    _owned_server(servers["leancontext"], root)
    lines = text.splitlines(keepends=True)
    start = next((i for i, line in enumerate(lines)
                  if _table_path(line) == ("mcp_servers", "leancontext")), None)
    if start is None:
        raise ValueError("Remove nonstandard LeanContext TOML layout manually")
    end = next((i for i in range(start+1, len(lines))
                if _table_path(lines[i]) is not None or lines[i].lstrip().startswith("[[")), len(lines))
    # Keep comments/blank lines, but remove only the two known fields; refuse
    # unusual layouts rather than rewriting surrounding settings.
    remaining = []
    j = start + 1
    while j < end:
        line = lines[j]
        if not line.strip() or line.lstrip().startswith("#"):
            remaining.append(line)
            j += 1
            continue
        match = re.match(r"^\s*(command|args|\"command\"|\"args\"|'command'|'args')\s*=", line)
        if not match:
            raise ValueError("Remove nonstandard LeanContext TOML fields manually")
        last = j + 1
        while last <= end:
            try:
                parsed = tomllib.loads("".join(lines[j:last]))
                if match[1].strip("\"'") in parsed:
                    break
            except tomllib.TOMLDecodeError:
                pass
            last += 1
        if last > end:
            raise ValueError("Cannot locate managed TOML value")
        j = last
    replacement = "".join(lines[:start] + remaining + lines[end:])
    expected = deepcopy(original)
    del expected["mcp_servers"]["leancontext"]
    actual = tomllib.loads(replacement)
    if not expected["mcp_servers"] and "mcp_servers" not in actual:
        del expected["mcp_servers"]
    if not _equivalent(actual, expected):
        raise ValueError("Uninstall would change unrelated TOML settings")
    return replacement


def _remove_claude(text, path, root, marked):
    data = _json_object(text, path)
    servers = data.get("mcpServers", {})
    if not isinstance(servers, dict):
        raise ValueError("Invalid mcpServers object")
    if "leancontext" not in servers:
        return text
    if not marked:
        raise ValueError("Missing managed CLAUDE.md marker; refusing to remove an unowned server")
    _owned_server(servers["leancontext"], root)
    del servers["leancontext"]
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def _remove_hooks(text, path):
    data = _json_object(text, path)
    hooks = data.get("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError("Invalid Claude hooks object")
    entries = hooks.get("PostToolUse", [])
    if not isinstance(entries, list):
        raise ValueError("Invalid PostToolUse list")
    result = []
    changed = False
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("hooks"), list):
            raise ValueError("Invalid PostToolUse entry")
        remaining = [h for h in entry["hooks"] if not (
            isinstance(h, dict) and h.get("type") == "command" and h.get("statusMessage") == _HOOK_LABEL)]
        if len(remaining) == len(entry["hooks"]):
            result.append(entry)
        else:
            changed = True
            if remaining:
                result.append({**entry, "hooks": remaining})
    if not changed:
        return text
    hooks["PostToolUse"] = result
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def uninstall_project(root: Path, agent: str, *, dry_run: bool = False) -> dict:
    """Remove project-owned settings only; never touch archives or global config."""
    root = Path(root).expanduser().resolve()
    if not root.is_dir() or agent not in {"codex", "claude", "both"}:
        raise ValueError("Expected an existing project root and supported agent")

    def edits(plan):
        def marked(name):
            path = _checked_path(root, name)
            if not path.exists():
                return False
            text = path.read_bytes().decode("utf-8")
            return _without_instructions(text) != text
        if agent in {"codex", "both"}:
            owned = marked("AGENTS.md")
            plan(".codex/config.toml", lambda text, _: _remove_codex(text, root, owned), existing_only=True)
            plan("AGENTS.md", lambda text, _: _without_instructions(text), existing_only=True)
        if agent in {"claude", "both"}:
            owned = marked("CLAUDE.md")
            plan(".mcp.json", lambda text, path: _remove_claude(text, path, root, owned), existing_only=True)
            plan("CLAUDE.md", lambda text, _: _without_instructions(text), existing_only=True)
            plan(".claude/settings.local.json", _remove_hooks, existing_only=True)
    report = _edit_project(root, agent, dry_run, edits)
    report["notes"] = ["Restart the host. Artifacts, backups, permissions and global settings are retained."]
    return report


def inspect_project(root: Path, launcher: list[str]) -> dict:
    """Check configured integration mode without changing trust or permissions."""
    root = Path(root).expanduser().resolve()
    results = {}
    from .policy import load_config
    for agent in ("codex", "claude"):
        try:
            name = "AGENTS.md" if agent == "codex" else "CLAUDE.md"
            target = _checked_path(root, ".codex/config.toml" if agent == "codex" else ".mcp.json")
            data = (tomllib.loads(target.read_text(encoding="utf-8")) if agent == "codex" else
                    _json_object(target.read_text(encoding="utf-8"),target)) if target.exists() else {}
            servers = data.get("mcp_servers" if agent == "codex" else "mcpServers", {})
            if not isinstance(servers, dict):
                raise ValueError("Invalid MCP server mapping")
            present = "leancontext" in servers
            configured = _managed_marker(root, name)
            cache = load_config(root)['cache_location']
            proposed = setup_project(root, agent, launcher, dry_run=True, mcp=present,
                                     cache_location=cache if configured else 'project')
            files = proposed["files"]
            results[agent] = {
                "status": "not_configured" if not configured else
                          "needs_setup_or_upgrade" if proposed["changed"] else "configured",
                "integration": "mcp-opt-in" if present else "wrapper-only",
                "mcp": "configured" if present else "disabled",
                "files": [{"path": str(Path(f["path"]).relative_to(root)), "matches": not f["changed"]}
                          for f in files],
            }
            if agent == "claude":
                hooks = setup_project(root, agent, launcher, hooks=True, dry_run=True, mcp=present,
                                      cache_location=cache if configured else 'project')
                hook = next(f for f in hooks["files"] if Path(f["path"]).name=="settings.local.json")
                results[agent]["optional_hook"] = "configured" if not hook["changed"] else "not_configured_or_stale"
        except (OSError, ValueError, TypeError) as exc:
            results[agent] = {"status": "configuration_error", "error": str(exc)}
    return {"root": str(root), "agents": results,
            "live_host_verified": False,
            "notes": ["Wrapper-only needs no project MCP trust. Optional Codex MCP may require trust; check the live host."]}
