"""Capture commands once, outside the language model, with bounded resources."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import threading
import time

from .compact import compact
from .report import command_family
from .store import Store


@dataclass(frozen=True)
class RunResult:
    text: str
    exit_code: int
    stdout_ref: str
    stderr_ref: str
    result_ref: str
    elapsed_seconds: float
    timed_out: bool
    output_limited: bool
    stdout_bytes: int
    stderr_bytes: int
    original_chars: int
    emitted_chars: int
    strategy: str = 'generic'
    diagnostic_ref: str | None = None
    diagnostic_count: int = 0
    group_count: int = 0
    inventory_complete: bool | None = None
    budget_exceeded: bool = False
    deferred_groups: tuple[str, ...] = ()
    evidence_receipt: str | None = None
    evidence_response_ref: str | None = None
    evidence_deduplicated: bool = False
    comparison: dict | None = None
    token_measurement: dict | None = None
    profile: str = 'conservative'
    baseline_ref: str | None = None


def _kill_group(process: subprocess.Popen) -> None:
    try:
        if os.name != 'posix':
            process.kill()
            return
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except PermissionError:
            # Darwin can report EPERM for a group whose leader just exited.
            # Reap the leader and retry: a missing group is benign, but a
            # still-existing, unsignalable group must remain an actual error.
            if process.poll() is None:
                try:
                    process.wait(timeout=0.1)
                except subprocess.TimeoutExpired:
                    raise PermissionError('Could not terminate live process group') from None
            os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def run_command(argv: list[str], *, store: Store, cwd: str | Path | None = None,
                timeout: float = 120, max_chars: int = 6000,
                max_output_bytes: int = 64 * 1024 * 1024, strategy: str = 'auto',
                progressive: bool | None = None, plain_small: bool | None = None,
                compare_to: str | None = None, session_id: str | None = None,
                epoch: str | None = None, known_refs: list[str] | None = None,
                adaptive: bool | None = None, token_budget: int | None = None,
                encoding: str | None = None, env: dict[str,str] | None = None,
                compare_last: bool | None = None, profile: str | None = None) -> RunResult:
    from .diagnostics import STRATEGIES, analyze, archive_report
    from .evidence import validate_scope, run_evidence, fingerprint
    from .policy import effective
    from .sessions import resolve_scope
    from .baseline import baseline_key, previous_baseline, qualified, save_baseline
    policy = effective(store.root, profile)
    session_id, epoch = resolve_scope(store, session_id, epoch, environ=env)
    scope = validate_scope(session_id, epoch, known_refs)
    adaptive = policy['adaptive'] if adaptive is None else adaptive
    implicit_balanced_passthrough = plain_small is None and policy['profile']=='balanced'
    plain_small = policy['plain_small'] if plain_small is None else plain_small
    compare_last = policy['compare_last'] if compare_last is None else compare_last
    token_budget = policy['token_budget'] if token_budget is None else token_budget
    from .budget import TokenBudget
    meter = TokenBudget(token_budget, encoding, adaptive)
    # The benchmark showed that deferring distinct evidence caused costly
    # recall. Balanced is evidence-first; aggressive/explicit progressive may defer.
    progressive_mode = progressive if progressive is not None else (adaptive and policy['profile'] != 'balanced')
    if strategy not in STRATEGIES:
        raise ValueError('strategy must be one of: ' + ', '.join(STRATEGIES))
    if not argv or any(not isinstance(a, str) or '\x00' in a for a in argv):
        raise ValueError('argv must contain non-NUL strings')
    if not 0 < timeout <= 86400:
        raise ValueError('timeout must be greater than zero and at most 86400 seconds')
    if isinstance(max_chars, bool) or not isinstance(max_chars, int) or max_chars < 1200:
        raise ValueError('Command max_chars must be at least 1200')
    if not 1 <= max_output_bytes <= 1024 * 1024 * 1024:
        raise ValueError('Output cap must be between 1 byte and 1 GiB')
    working = Path(cwd or store.root).resolve()
    history_key = baseline_key(store,argv,working,env,strategy,session_id) if compare_last else None
    auto_previous = previous_baseline(store,history_key) if compare_to is None else None
    start = time.monotonic()
    limited = threading.Event()
    lock = threading.Lock()
    total = [0]
    errors: list[BaseException] = []
    timed_out = False
    with tempfile.TemporaryDirectory(prefix='capture-', dir=store.base) as tmp:
        paths = [Path(tmp) / 'stdout', Path(tmp) / 'stderr']
        process = subprocess.Popen(argv, cwd=working, env=env, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   start_new_session=(os.name == 'posix'))

        def drain(stream, path):
            try:
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, 'wb') as f:
                    while True:
                        chunk = stream.read(65536)
                        if not chunk:
                            break
                        with lock:
                            left = max_output_bytes - total[0]
                            keep = chunk[:max(0, left)]
                            total[0] += len(keep)
                            if len(chunk) > left:
                                limited.set()
                        f.write(keep)
                        if limited.is_set():
                            break
            except BaseException as exc:
                errors.append(exc)
                limited.set()
            finally:
                stream.close()

        threads = [threading.Thread(target=drain, args=(s, p), daemon=True)
                   for s, p in zip((process.stdout, process.stderr), paths)]
        for t in threads:
            t.start()
        try:
            while True:
                if limited.is_set():
                    _kill_group(process)
                    break
                done = process.poll() is not None and not any(t.is_alive() for t in threads)
                if done:
                    # A drainer may set the limit between the first check and
                    # finishing. Kill descendants even after their leader exits.
                    if limited.is_set():
                        _kill_group(process)
                    break
                if time.monotonic()-start >= timeout:
                    timed_out = True
                    _kill_group(process)
                    break
                time.sleep(0.01)
            process.wait(timeout=3)
            for t in threads:
                t.join(timeout=3)
            if any(t.is_alive() for t in threads):
                _kill_group(process)
                raise RuntimeError('Output pipe remained open after process termination')
        except BaseException:
            _kill_group(process)
            process.wait()
            for t in threads:
                t.join(timeout=3)
            raise
        if errors:
            raise OSError('Failed to capture command output') from errors[0]
        stdout, stderr = (p.read_bytes() for p in paths)
    elapsed = time.monotonic()-start
    exit_code = 124 if timed_out else 125 if limited.is_set() else process.returncode
    if exit_code < 0:
        exit_code = 128 - exit_code
    meta = {'argv': argv, 'cwd': str(working), 'exit_code': exit_code,
            'timed_out': timed_out, 'output_limited': limited.is_set(),
            'elapsed_seconds': round(elapsed, 4)}
    out_ref = store.save_bytes(stdout, 'stdout', meta)
    err_ref = store.save_bytes(stderr, 'stderr', meta)
    out_text = stdout.decode('utf-8', errors='backslashreplace')
    err_text = stderr.decode('utf-8', errors='backslashreplace')
    body = ('STDERR:\n' + err_text if stderr else '') + ('\nSTDOUT:\n' + out_text if stdout else '')
    result_meta = {**meta, 'stdout_ref': out_ref, 'stderr_ref': err_ref}
    raw_ref = store.save(body, 'command-result', result_meta)
    state = 'timeout; INCOMPLETE capture' if timed_out else 'output cap; INCOMPLETE capture' if limited.is_set() else 'completed'
    header = f'[LeanContext exit={exit_code}; {state}; {elapsed:.3f}s]\n'
    footer = f'\nRaw stdout={out_ref} stderr={err_ref}\n'
    # Adapt only the rendering of already captured bytes. Never rerun the
    # command, never cut a semantic report mid-block, and keep raw refs.
    ceiling = max_chars
    cap = meter.char_limit(ceiling, minimum=1200)
    receipt_reserve = 150 if scope else 0
    def render(limit):
        return compact(body, store=store, max_chars=limit-len(header)-len(footer)-receipt_reserve,
                       kind='command-result', metadata=result_meta, strategy=strategy,
                       progressive=progressive_mode)
    view = render(cap)
    preferred = meter.char_limit(ceiling, strategy=view.strategy, exit_code=exit_code, minimum=1200)
    if preferred < cap:
        cap = preferred
        view = render(cap)
    for _ in range(3):
        smaller = meter.next_limit(cap, header + view.text + footer, 1200)
        if smaller >= cap:
            break
        cap = smaller
        candidate = render(cap)
        if meter.count(header + candidate.text + footer) >= meter.count(header + view.text + footer):
            break
        view = candidate
    result_text = header + view.text + footer
    # This opt-in affects presentation only, not capture, recovery or status.
    actual_strategy = view.strategy
    # Avoid replacing a small already-useful diagnostic with a larger wrapper.
    # Balanced auto only: preserve complete raw source and snapshot reference.
    # Never expand large captures or override an explicitly requested view.
    if (policy['profile']=='balanced' and strategy=='auto' and progressive is None
            and token_budget is None and view.diagnostic_ref and not scope
            and not (timed_out or limited.is_set()) and len(body)<=max_chars):
        exact = header + body + f'\nDiagnostic snapshot: {view.diagnostic_ref}\n' + footer
        if len(exact)<=max_chars and len(exact.encode('utf-8')) < len(result_text.encode('utf-8')):
            result_text = exact
            actual_strategy = 'diagnostic-raw'
    passthrough_limit = min(2048,max_chars) if implicit_balanced_passthrough else 512
    if (plain_small and not view.changed and exit_code == 0 and not stderr
            and len(stdout) <= passthrough_limit and b'\x00' not in stdout):
        try:
            result_text = stdout.decode('utf-8')
        except UnicodeDecodeError:
            pass
        else:
            actual_strategy = 'plain-small'
    comparison = None
    diagnostic_ref = view.diagnostic_ref
    selected_baseline = compare_to or auto_previous
    history_ref = None
    if selected_baseline or history_key:
        try:
            current = analyze(body, strategy=strategy, metadata=result_meta)
            if (history_key and not (timed_out or limited.is_set()) and qualified(current)
                    and history_key == baseline_key(store,argv,working,env,strategy,session_id)):
                history_ref = archive_report(store,current,raw_ref=raw_ref)
                diagnostic_ref = history_ref
            if selected_baseline:
                if current is None or (compare_to is None and not history_ref):
                    raise ValueError('Current output has no qualified comparable inventory')
                from .differential import compare_inventory
                comparison = compare_inventory(store, selected_baseline, diagnostic_ref or raw_ref,
                                               after_report=current, after_raw_ref=raw_ref,
                                               max_chars=cap-len(header)-len(footer)-receipt_reserve)
                diagnostic_ref = comparison['ref']
                result_text = header + comparison['text'] + footer
                actual_strategy = 'differential'
        except (ValueError, OSError, TypeError, KeyError, RecursionError):
            if selected_baseline:
                result_text = header + view.text + '\n[Comparison unavailable; normal view retained.]\n' + footer
        if history_ref:
            save_baseline(store,history_key,history_ref)
    evidence_receipt = evidence_response = None
    deduplicated = False
    if scope and not (timed_out or limited.is_set()):
        evidence_text = comparison['text'] if comparison else view.text
        key = fingerprint([argv, str(working), out_ref, err_ref, exit_code, actual_strategy,
                           evidence_text, token_budget, encoding, adaptive])
        status_text = header + footer
        if comparison:
            status_text += (f'Differential snapshots: before={comparison["before_ref"]} '
                            f'after={comparison["ref"]}. Counts: {comparison["counts"]}\n')
        try:
            result_text, evidence_receipt, evidence_response, deduplicated = run_evidence(
                store, scope, key, result_text, status_text=status_text, max_chars=cap)
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            # Optional receipt persistence must not turn command success into a failure.
            pass
    result_text, token_measurement = meter.finish(result_text)
    if token_measurement:
        token_measurement['original_tokens'] = meter.count(out_text + err_text)
        token_measurement['original_basis'] = 'decoded captured stdout followed by stderr, without wrapper framing'
    # This local ledger includes preview/reference overhead and retrieval events.
    store.record({'operation': 'run', 'command_family': command_family(argv),
                  'strategy': actual_strategy, 'capture_complete': not (timed_out or limited.is_set()),
                  'artifact_refs': [raw_ref, out_ref, err_ref, view.ref, diagnostic_ref, evidence_response,
                                    evidence_receipt, history_ref, selected_baseline, *(known_refs or [])],
                  'session_id': session_id, 'epoch': epoch, 'evidence_deduplicated': deduplicated,
                  'profile':policy['profile'], 'origin':'runner', 'automatic_baseline':bool(auto_previous and comparison),
                  'token_measurement': token_measurement,
                  'original_chars': len(body),
                  'emitted_chars': len(result_text), 'original_bytes': len(stdout)+len(stderr),
                  'emitted_bytes': len(result_text.encode('utf-8')),
                  'exit_code': exit_code, 'result_ref': raw_ref,
                  'elapsed_seconds': elapsed})
    return RunResult(result_text, exit_code, out_ref, err_ref, raw_ref, elapsed,
                     timed_out, limited.is_set(), len(stdout), len(stderr),
                     len(body), len(result_text), actual_strategy, diagnostic_ref,
                     view.diagnostic_count, view.group_count, view.inventory_complete,
                     len(result_text) > max_chars, view.deferred_groups, evidence_receipt,
                     evidence_response, deduplicated, comparison, token_measurement, policy['profile'],
                     selected_baseline if comparison else None)


def run_batch(commands: list[list[str]], *, store: Store, jobs: int = 1,
              cwd: str | Path | None = None, timeout: float = 120,
              max_chars: int = 6000, max_output_bytes: int = 64*1024*1024,
              strategy: str = 'auto', progressive: bool | None = None, plain_small: bool | None = None,
              adaptive: bool | None = None, token_budget: int | None = None, encoding: str | None = None,
              session_id: str | None = None, epoch: str | None = None,
              known_refs: list[str] | None = None, compare_last: bool | None = None,
              profile: str | None = None) -> list[RunResult]:
    if not 1 <= jobs <= 8 or not 1 <= len(commands) <= 16:
        raise ValueError('Use 1–8 workers and 1–16 commands; parallel jobs must be independent')
    def one(command):
        return run_command(command, store=store, cwd=cwd, timeout=timeout,
                           max_chars=max_chars, max_output_bytes=max_output_bytes, strategy=strategy, progressive=progressive, plain_small=plain_small,
                           adaptive=adaptive, token_budget=token_budget, encoding=encoding,
                           session_id=session_id, epoch=epoch, known_refs=known_refs,
                           compare_last=compare_last, profile=profile)
    if jobs == 1:
        return [one(c) for c in commands]
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        return list(pool.map(one, commands))
