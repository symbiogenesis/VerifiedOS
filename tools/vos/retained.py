# SPDX-License-Identifier: Apache-2.0
"""Conservative facts and candidate regions from compressed audit surfaces.

The original parsers still decide every positive candidate. One complete stream
retains pin-name lines and detects glyph/lineage needles while consuming every
gzip member and its integrity checks. Its cache belongs to one checker context
and is bound to the actual immutable compressed bytes and matcher inputs.
"""

import atexit
import codecs
import gzip
import io
import multiprocessing
import os
import re
import zlib
from collections.abc import Sequence
from concurrent.futures import Future, ProcessPoolExecutor
from contextlib import suppress
from dataclasses import dataclass
from multiprocessing import shared_memory

from vos import literalsearch, pins


class UnsupportedScanError(ValueError):
    """Use the existing complete reader rather than approximating its semantics."""


@dataclass(frozen=True)
class Facts:
    pin_name: bool
    lineage: bool
    # Sparse source retains every candidate line at its original line number.
    # None means unrequested or unsupported pin text, never a pin absence verdict.
    pin_text: str | None = None
    glyph: bool | None = None


@dataclass(frozen=True)
class _Entry:
    blob: bytes
    names: tuple[str, ...]
    sensitive: tuple[bytes, ...]
    folded: tuple[bytes, ...]
    glyphs: tuple[bytes, ...]
    facts: Facts


@dataclass(frozen=True)
class _Prepared:
    names: tuple[str, ...]
    sensitive: tuple[bytes, ...]
    folded: tuple[bytes, ...]
    glyphs: tuple[bytes, ...]
    name_matcher: literalsearch.CandidateTrie | None
    name_patterns: tuple[tuple[str, re.Pattern[str]], ...] | None
    ascii_sensitive_groups: tuple[tuple[bytes, tuple[bytes, ...]], ...]
    nonascii_sensitive: tuple[bytes, ...]
    folded_has_empty: bool
    folded_trie: re.Pattern[bytes] | None
    minimal_names_bytes: tuple[bytes, ...]
    reduced_needles: tuple[bytes, ...]
    names_trie: re.Pattern[bytes] | None
    combined_trie: re.Pattern[bytes] | None
    glyphs_require_nonascii: bool
    name_overlap: int
    byte_overlap: int


def _reduced(needles: tuple[bytes, ...]) -> tuple[bytes, ...]:
    kept: list[bytes] = []
    for needle in sorted(dict.fromkeys(needles), key=lambda item: (len(item), item)):
        if not any(short in needle for short in kept):
            kept.append(needle)
    return tuple(kept)


def _prepare(names: tuple[str, ...], sensitive: tuple[bytes, ...], folded: tuple[bytes, ...],
             glyphs: tuple[bytes, ...]) -> _Prepared:
    if any(not name.isascii() or name != name.lower() or not name
           or "\n" in name or "\r" in name for name in names):
        raise UnsupportedScanError("pin spellings require the complete Unicode reader")
    name_matcher: literalsearch.CandidateTrie | None
    if names:
        try:
            name_matcher = literalsearch.compile_names(names)
        except literalsearch.LegacyRequiredError:
            name_matcher = None
        name_patterns = pins.name_patterns(names) if name_matcher is None else None
    else:
        name_matcher = None
        name_patterns = None
    ascii_sensitive = tuple(needle for needle in sensitive if needle.isascii())
    nonascii_sensitive = tuple(needle for needle in sensitive if not needle.isascii())
    ascii_sensitive_groups = literalsearch.byte_guard_groups(ascii_sensitive)
    folded_has_empty = any(not needle for needle in folded)
    folded_trie = None if (not folded or folded_has_empty) else literalsearch.compile_bytes_trie(folded)
    minimal_names_bytes = tuple(name.encode("ascii") for name in literalsearch.minimal_substrings(names))
    reduced_needles = _reduced((*folded, *minimal_names_bytes)) if not folded_has_empty else ()
    names_trie = (literalsearch.compile_bytes_trie(minimal_names_bytes)
                  if minimal_names_bytes else None)
    combined_trie = (literalsearch.compile_bytes_trie((*folded, *minimal_names_bytes))
                     if folded and not folded_has_empty and minimal_names_bytes else None)
    name_overlap = max((len(name) for name in names), default=0) + 1
    byte_overlap = max((len(needle) for needle in (*sensitive, *folded, *glyphs)), default=1) - 1
    if names:
        byte_overlap = max(byte_overlap, name_overlap)
    return _Prepared(
        names=names, sensitive=sensitive, folded=folded, glyphs=glyphs,
        name_matcher=name_matcher, name_patterns=name_patterns,
        ascii_sensitive_groups=ascii_sensitive_groups, nonascii_sensitive=nonascii_sensitive,
        folded_has_empty=folded_has_empty, folded_trie=folded_trie,
        minimal_names_bytes=minimal_names_bytes, reduced_needles=reduced_needles,
        names_trie=names_trie, combined_trie=combined_trie,
        glyphs_require_nonascii=all(not needle.isascii() for needle in glyphs),
        name_overlap=name_overlap, byte_overlap=byte_overlap,
    )


def _bounded_name(text: str, patterns: tuple[tuple[str, re.Pattern[str]], ...], *, first: bool, final: bool,
                  matcher: literalsearch.CandidateTrie | None = None,
                  names: tuple[str, ...] | None = None) -> bool:
    """A candidate with the original pin parser's asymmetric name boundaries."""
    expected_names = tuple(name for name, _ in patterns) if names is None else names
    if matcher is not None and matcher.names == expected_names:
        try:
            return matcher.present(text, first=first, final=final)
        except literalsearch.LegacyRequiredError as error:
            raise UnsupportedScanError(str(error)) from error
    low = text.lower()
    # The old parser indexes its lowered string with original-string positions.
    # Preserve that behavior through its original implementation when lowering
    # changes length; do not silently reinterpret a Unicode source's offsets.
    if len(low) != len(text):
        raise UnsupportedScanError("Unicode lowercase changes source offsets")
    for name, pattern in patterns:
        if name not in low:
            continue
        match = pattern.search(low)
        while match is not None:
            if (match.start() or first) and (match.end() < len(low) or final):
                return True
            # A rejected window-edge hit must not hide an overlapping later hit.
            match = pattern.search(low, match.start() + 1)
    return False


def _streamable(text: str, tail: str) -> str:
    """Lower only source representations whose exact offsets remain available."""
    low = text.lower()
    if len(low) != len(text):
        raise UnsupportedScanError("Unicode lowercase changes source offsets")
    # Avoid quadratic concatenation for one enormous line; the complete reader
    # remains authoritative for that representation.
    if len(tail) > 1024 * 1024:
        raise UnsupportedScanError("archive line requires the complete reader")
    return low


_PARALLEL_MIN_BYTES = 1_048_576
_PARALLEL_CHUNK = 2 * 1024 * 1024
_WORKER_SHMS: dict[str, shared_memory.SharedMemory] = {}


def _parallel_workers() -> int:
    """Apply the same worker budget to both individual and batched scans."""
    if multiprocessing.current_process().daemon:
        return 1
    raw_workers = os.environ.get("VOS_RETAINED_WORKERS", "").strip()
    if raw_workers:
        try:
            return max(1, int(raw_workers))
        except ValueError:
            return 1
    if os.environ.get("VOS_SELFTEST_WORKER"):
        return 1
    return min(12, os.process_cpu_count() or 1)


@dataclass(frozen=True)
class _WorkerConfig:
    sensitive: tuple[tuple[bytes, tuple[bytes, ...]], ...]
    nonascii_sensitive: tuple[bytes, ...]
    folded: tuple[bytes, ...]
    minimal_names: tuple[bytes, ...]
    reduced: tuple[bytes, ...]
    glyphs: tuple[bytes, ...]
    glyphs_nonascii: bool
    names: tuple[str, ...]
    raw_sensitive: tuple[bytes, ...]


_WORKER_CONFIG: list[_WorkerConfig] = []


def _close_worker_shms() -> None:
    for shm in _WORKER_SHMS.values():
        with suppress(OSError):
            shm.close()
    _WORKER_SHMS.clear()


def _worker_init(config: _WorkerConfig) -> None:
    _WORKER_CONFIG.clear()
    _WORKER_CONFIG.append(config)
    atexit.register(_close_worker_shms)


def _worker_scan_shm(args: tuple[str, int, int]) -> tuple[bool, bool, bool, bool, bool]:
    shm_name, offset, length = args
    shm = _WORKER_SHMS.get(shm_name)
    if shm is None:
        _close_worker_shms()
        shm = shared_memory.SharedMemory(name=shm_name)
        _WORKER_SHMS[shm_name] = shm
    shm_buf = shm.buf
    if shm_buf is None:
        raise RuntimeError("shared memory buffer is closed")
    buf = bytes(shm_buf[offset:offset + length])
    cfg = _WORKER_CONFIG[0]
    is_ascii = buf.isascii()
    sens_hit = any(
        (not guard or guard in buf) and any(needle in buf for needle in group)
        for guard, group in cfg.sensitive
    )
    if not sens_hit and not is_ascii and cfg.nonascii_sensitive:
        sens_hit = any(needle in buf for needle in cfg.nonascii_sensitive)
    gly_hit = False
    if cfg.glyphs and not (cfg.glyphs_nonascii and is_ascii):
        gly_hit = any(needle in buf for needle in cfg.glyphs)
    folded_hit = False
    name_hit = False
    if cfg.reduced:
        low = buf.lower()
        if any(needle in low for needle in cfg.reduced):
            folded_hit = bool(cfg.folded) and any(needle in low for needle in cfg.folded)
            name_hit = bool(cfg.minimal_names) and any(needle in low for needle in cfg.minimal_names)
    return is_ascii, sens_hit, gly_hit, folded_hit, name_hit


def _worker_prescan_small(item: tuple[str, bytes]) -> tuple[str, Facts | None]:
    rel, blob = item
    cfg = _WORKER_CONFIG[0]
    try:
        facts = _prescan_sequential(
            blob, cfg.names, cfg.raw_sensitive, cfg.folded,
            chunk_size=256 * 1024, glyphs=cfg.glyphs,
        )
    except (OSError, EOFError, ValueError, zlib.error, UnsupportedScanError):
        return rel, None
    return rel, facts


def _prescan_parallel(blob: bytes, names: tuple[str, ...], sensitive: tuple[bytes, ...],
                      folded: tuple[bytes, ...], glyphs: tuple[bytes, ...],
                      plan: _Prepared, pool: ProcessPoolExecutor, workers: int) -> Facts:
    n_slots = workers * 2
    overlap = plan.byte_overlap
    slot_size = _PARALLEL_CHUNK + overlap
    shm = shared_memory.SharedMemory(create=True, size=n_slots * slot_size)
    shm_buf = shm.buf
    if shm_buf is None:
        shm.close()
        shm.unlink()
        raise RuntimeError("shared memory buffer is unavailable")
    any_nonascii = any_sens = any_gly = any_folded = any_name = any_cr = False
    max_line_len = current_line_len = 0
    pending: list[tuple[int, Future[tuple[bool, bool, bool, bool, bool]]]] = []
    free = list(range(n_slots))
    tail = b""

    def collect(result: tuple[bool, bool, bool, bool, bool]) -> None:
        nonlocal any_nonascii, any_sens, any_gly, any_folded, any_name
        is_ascii, sens_hit, gly_hit, folded_hit, name_hit = result
        if not is_ascii:
            any_nonascii = True
        if sens_hit:
            any_sens = True
        if gly_hit:
            any_gly = True
        if folded_hit:
            any_folded = True
        if name_hit:
            any_name = True

    try:
        with gzip.GzipFile(fileobj=io.BytesIO(blob), mode="rb") as source:
            while True:
                if not free:
                    slot, fut = pending.pop(0)
                    collect(fut.result())
                    free.append(slot)
                slot = free.pop(0)
                base = slot * slot_size
                tlen = len(tail)
                if tlen:
                    shm_buf[base:base + tlen] = tail
                nread = source.readinto(shm_buf[base + tlen:base + tlen + _PARALLEL_CHUNK])
                if not nread:
                    free.append(slot)
                    break
                chunk_view = bytes(shm_buf[base + tlen:base + tlen + nread])
                if b"\r" in chunk_view:
                    any_cr = True
                nl = chunk_view.find(b"\n")
                if nl < 0:
                    current_line_len += nread
                    if current_line_len > max_line_len:
                        max_line_len = current_line_len
                else:
                    if current_line_len + nl > max_line_len:
                        max_line_len = current_line_len + nl
                    last_nl = chunk_view.rfind(b"\n")
                    current_line_len = nread - last_nl - 1
                    if current_line_len > max_line_len:
                        max_line_len = current_line_len
                total_len = tlen + nread
                if overlap:
                    tail = bytes(shm_buf[base + max(0, total_len - overlap):base + total_len])
                pending.append((slot, pool.submit(_worker_scan_shm, (shm.name, base, total_len))))
        for _, fut in pending:
            collect(fut.result())
    finally:
        shm.close()
        shm.unlink()

    if any_nonascii or any_name or (any_cr and max_line_len > 1024 * 1024):
        return _prescan_sequential(
            blob, names, sensitive, folded, chunk_size=256 * 1024, glyphs=glyphs, _prepared=plan,
        )
    pin_text = "" if (names and max_line_len <= 1024 * 1024) else None
    return Facts(False, any_sens or any_folded, pin_text, any_gly if glyphs else None)


def _worker_config(plan: _Prepared, names: tuple[str, ...], sensitive: tuple[bytes, ...],
                   folded: tuple[bytes, ...], glyphs: tuple[bytes, ...]) -> _WorkerConfig:
    return _WorkerConfig(
        sensitive=plan.ascii_sensitive_groups,
        nonascii_sensitive=plan.nonascii_sensitive,
        folded=folded,
        minimal_names=plan.minimal_names_bytes,
        reduced=plan.reduced_needles,
        glyphs=glyphs,
        glyphs_nonascii=plan.glyphs_require_nonascii,
        names=names,
        raw_sensitive=sensitive,
    )


def prescan(blob: bytes, names: tuple[str, ...], sensitive: tuple[bytes, ...],
            folded: tuple[bytes, ...], *, chunk_size: int = 256 * 1024,
            glyphs: tuple[bytes, ...] = (),
            _prepared: _Prepared | None = None) -> Facts:
    """Sparse pin candidates and absence facts for the unchanged exact parsers.

    A non-ASCII pin spelling may have context-sensitive lowercase behavior, so
    it retains the old reader. Ordinary Unicode source text is decoded across
    chunk boundaries and participates in the same ``isalnum`` boundaries.
    """
    if chunk_size < 1:
        raise ValueError("archive scan chunk size must be positive")
    if not blob.startswith(b"\x1f\x8b"):
        raise ValueError("missing gzip header")
    plan = _prepared if _prepared is not None else _prepare(names, sensitive, folded, glyphs)
    workers = _parallel_workers()
    if (len(blob) >= _PARALLEL_MIN_BYTES and chunk_size == 256 * 1024
            and workers >= 2 and not plan.folded_has_empty):
        ctx = multiprocessing.get_context("spawn")
        cfg = _worker_config(plan, names, sensitive, folded, glyphs)
        with ProcessPoolExecutor(max_workers=workers, mp_context=ctx,
                                 initializer=_worker_init, initargs=(cfg,)) as pool:
            return _prescan_parallel(blob, names, sensitive, folded, glyphs, plan, pool, workers)
    return _prescan_sequential(blob, names, sensitive, folded, chunk_size=chunk_size,
                               glyphs=glyphs, _prepared=plan)


def _prescan_sequential(blob: bytes, names: tuple[str, ...], sensitive: tuple[bytes, ...],
                        folded: tuple[bytes, ...], *, chunk_size: int = 256 * 1024,
                        glyphs: tuple[bytes, ...] = (),
                        _prepared: _Prepared | None = None) -> Facts:
    if chunk_size < 1:
        raise ValueError("archive scan chunk size must be positive")
    if not blob.startswith(b"\x1f\x8b"):
        raise ValueError("missing gzip header")
    plan = _prepared if _prepared is not None else _prepare(names, sensitive, folded, glyphs)
    decoder = io.IncrementalNewlineDecoder(codecs.getincrementaldecoder("utf-8")(), True)
    text_tail = ""
    name_tail = ""
    name_overlap = plan.name_overlap
    decoded_chars = 0
    sparse_supported = True
    tail_has_candidate = False
    byte_tail = b""
    byte_overlap = plan.byte_overlap
    pin_name = lineage = glyph = False
    line_base = kept_lines = 0
    parts: list[str] = []
    unsupported: UnicodeDecodeError | UnsupportedScanError | None = None
    with gzip.GzipFile(fileobj=io.BytesIO(blob), mode="rb") as source:
        while True:
            chunk = source.read(chunk_size)
            final = not chunk
            need_names = unsupported is None and bool(names) and (not pin_name or sparse_supported)
            if not lineage or (glyphs and not glyph) or need_names:
                window = byte_tail + chunk
                window_isascii = window.isascii()
                if not lineage and plan.ascii_sensitive_groups:
                    lineage = any(
                        (not guard or guard in window) and any(needle in window for needle in group)
                        for guard, group in plan.ascii_sensitive_groups
                    )
                if not lineage and not window_isascii and plan.nonascii_sensitive:
                    lineage = any(needle in window for needle in plan.nonascii_sensitive)
                if glyphs and not glyph and not (plan.glyphs_require_nonascii and window_isascii):
                    glyph = any(needle in window for needle in glyphs)

                need_folded = not lineage and bool(folded)
                need_ascii_names = need_names and window_isascii
                names_hit = False
                if need_folded or need_ascii_names:
                    if need_folded and plan.folded_has_empty:
                        lineage = True
                        need_folded = False
                    if need_folded or need_ascii_names:
                        low_bytes = window.lower()
                        if (need_folded and need_ascii_names and plan.combined_trie is not None
                                and plan.folded_trie is not None and plan.names_trie is not None):
                            if plan.combined_trie.search(low_bytes) is not None:
                                lineage = plan.folded_trie.search(low_bytes) is not None
                                names_hit = plan.names_trie.search(low_bytes) is not None
                        else:
                            if need_folded:
                                if plan.folded_trie is not None:
                                    lineage = plan.folded_trie.search(low_bytes) is not None
                                else:
                                    lineage = any(needle in low_bytes for needle in folded)
                            if need_ascii_names:
                                if plan.names_trie is not None:
                                    names_hit = plan.names_trie.search(low_bytes) is not None
                                else:
                                    names_hit = any(needle in low_bytes for needle in plan.minimal_names_bytes)
                byte_tail = window[-byte_overlap:] if byte_overlap else b""
            else:
                window_isascii = False
                names_hit = False
                byte_tail = b""

            if need_names:
                if (not final and window_isascii and not names_hit and not tail_has_candidate
                        and b"\r" not in chunk and decoder.getstate() == (b"", 0)):
                    decoded_chars += len(chunk)
                    if len(chunk) >= name_overlap:
                        name_tail = chunk[-name_overlap:].decode("ascii")
                    else:
                        name_tail = (name_tail + chunk.decode("ascii"))[-name_overlap:]
                    if sparse_supported:
                        if b"\n" in chunk:
                            line_base += chunk.count(b"\n")
                            text_tail = chunk[chunk.rfind(b"\n") + 1:].decode("ascii")
                        else:
                            text_tail += chunk.decode("ascii")
                        if len(text_tail) > 1024 * 1024:
                            sparse_supported = False
                            parts.clear()
                            text_tail = ""
                else:
                    try:
                        addition = decoder.decode(chunk, final=final)
                        if not pin_name:
                            window_text = name_tail + addition
                            pin_name = _bounded_name(window_text, plan.name_patterns or (),
                                                     first=decoded_chars == len(name_tail), final=final,
                                                     matcher=plan.name_matcher, names=names)
                            name_tail = window_text[-name_overlap:]
                        decoded_chars += len(addition)
                        if sparse_supported:
                            text = text_tail + addition
                            end = len(text) if final else text.rfind("\n") + 1
                            complete, text_tail = text[:end], text[end:]
                            low = ""
                            if not pin_name and complete.isascii():
                                if len(text_tail) > 1024 * 1024:
                                    sparse_supported = False
                                    parts.clear()
                                    text_tail = ""
                                    tail_has_candidate = False
                                low = complete
                            else:
                                try:
                                    low = _streamable(complete, text_tail)
                                except UnsupportedScanError:
                                    # A huge line disables sparse text, not the bounded
                                    # streaming proof that every pin spelling is absent.
                                    sparse_supported = False
                                    parts.clear()
                                    text_tail = ""
                                    tail_has_candidate = False
                            if sparse_supported:
                                # The complete streaming name scan covers every prior
                                # chunk and this one. With no name so far, completed
                                # source cannot carry a pin site; keep its line count
                                # and unfinished tail without searching it again.
                                if pin_name:
                                    for index, start, finish in pins.candidate_lines(
                                        complete, names, lowered=low,
                                        patterns=plan.name_patterns,
                                        matcher=plan.name_matcher,
                                    ):
                                        line = complete[start:finish]
                                        if pins.ID_RE.search(line) is None:
                                            continue
                                        at = line_base + index
                                        parts.extend(("\n" * (at - kept_lines), line, "\n"))
                                        kept_lines = at + 1
                                line_base += complete.count("\n")
                                if not text_tail:
                                    tail_has_candidate = False
                                elif not text_tail.isascii():
                                    tail_has_candidate = True
                                elif plan.names_trie is not None:
                                    tail_has_candidate = (
                                        plan.names_trie.search(text_tail.encode("ascii").lower())
                                        is not None
                                    )
                                else:
                                    low_tail = text_tail.lower()
                                    tail_has_candidate = any(name in low_tail for name in names)
                    except (UnicodeDecodeError, UnsupportedScanError) as err:
                        # Still consume the entire stream: a late gzip error must not
                        # disappear behind an earlier unsupported text representation.
                        unsupported = err
                        parts.clear()
                        text_tail = ""
                        tail_has_candidate = False
            if final:
                break
    # Pin parsing can fall back independently of complete byte-level facts. A huge
    # or unsupported text representation must not cause every consumer to inflate
    # the same archive again, nor may it authorize a cached pin absence.
    return Facts(pin_name or unsupported is not None, lineage,
                 "".join(parts) if names and unsupported is None and sparse_supported else None,
                 glyph if glyphs else None)


class Cache:
    """One run's compact facts, never a persistent or path-authorized verdict."""

    def __init__(self) -> None:
        self._entries: dict[str, _Entry] = {}
        self._plans: dict[tuple[tuple[str, ...], tuple[bytes, ...], tuple[bytes, ...], tuple[bytes, ...]],
                          _Prepared] = {}

    def scan(self, path: str, blob: bytes, names: tuple[str, ...],
             sensitive: tuple[bytes, ...], folded: tuple[bytes, ...], *,
             glyphs: tuple[bytes, ...] = ()) -> Facts:
        old = self._entries.get(path)
        if (old is not None and old.blob == blob and old.sensitive == sensitive
                and old.folded == folded and (not names or old.names == names)
                and (not glyphs or old.glyphs == glyphs)):
            return old.facts
        key = (names, sensitive, folded, glyphs)
        plan = self._plans.get(key)
        if plan is None:
            plan = _prepare(names, sensitive, folded, glyphs)
            self._plans[key] = plan
        facts = prescan(blob, names, sensitive, folded, glyphs=glyphs, _prepared=plan)
        self._entries[path] = _Entry(blob, names, sensitive, folded, glyphs, facts)
        return facts

    def prescan_many(self, items: Sequence[tuple[str, bytes]], names: tuple[str, ...],
                     sensitive: tuple[bytes, ...], folded: tuple[bytes, ...], *,
                     glyphs: tuple[bytes, ...] = ()) -> None:
        """Warm the cache across many archives in one worker pool, skipping failures."""
        workers = _parallel_workers()
        if len(items) <= 1 or workers < 2:
            return
        key = (names, sensitive, folded, glyphs)
        plan = self._plans.get(key)
        if plan is None:
            try:
                plan = _prepare(names, sensitive, folded, glyphs)
            except UnsupportedScanError:
                return
            self._plans[key] = plan
        if plan.folded_has_empty:
            return
        pending: list[tuple[str, bytes]] = []
        for rel, blob in items:
            old = self._entries.get(rel)
            if (old is not None and old.blob == blob and old.sensitive == sensitive
                    and old.folded == folded and (not names or old.names == names)
                    and (not glyphs or old.glyphs == glyphs)):
                continue
            if blob.startswith(b"\x1f\x8b"):
                pending.append((rel, blob))
        if not pending:
            return
        small = [(rel, blob) for rel, blob in pending if len(blob) < _PARALLEL_MIN_BYTES]
        large = [(rel, blob) for rel, blob in pending if len(blob) >= _PARALLEL_MIN_BYTES]
        ctx = multiprocessing.get_context("spawn")
        cfg = _worker_config(plan, names, sensitive, folded, glyphs)
        with ProcessPoolExecutor(max_workers=workers, mp_context=ctx,
                                 initializer=_worker_init, initargs=(cfg,)) as pool:
            if small:
                small_map = dict(small)
                for rel, facts in pool.map(_worker_prescan_small, small, chunksize=8):
                    if facts is not None:
                        self._entries[rel] = _Entry(
                            small_map[rel], names, sensitive, folded, glyphs, facts,
                        )
            for rel, blob in large:
                try:
                    facts = _prescan_parallel(
                        blob, names, sensitive, folded, glyphs, plan, pool, workers,
                    )
                except (OSError, EOFError, ValueError, zlib.error, UnsupportedScanError):
                    continue
                self._entries[rel] = _Entry(blob, names, sensitive, folded, glyphs, facts)
