"""Tests for the Parquet-plugin build scripts in `ci/parquet-plugin/`.

These scripts decide what goes into a published wheel and whether it can load, so they are
tested rather than trusted. The riskiest of them is `soname.py`: it parses ELF by hand, and
getting it wrong yields a plugin that fails at `dlopen` time in a user's environment rather than
in CI.

No large binary fixture is committed. `_elf()` synthesises an ELF64 object carrying exactly the
program headers and dynamic entries a case needs. It is structurally well-formed and parseable,
but it is deliberately not a *loadable* library: it has no section headers, no code and no real
segments. That is the point -- it lets the error paths (truncated file, wrong class, wrong
endianness, two dynamic sections, a string index past the table) be exercised at all, which a
real `libgdal` cannot express.

Because the fixture is built from the same ELF64 offsets the parser reads, agreement between the
two proves only self-consistency. `TestAgainstARealLibrary` therefore cross-checks `soname()`
against the system's own tooling on a real shared object, and is skipped where neither exists.

The scripts live under `ci/`, which is not an importable package (the directory name has a
hyphen), so they are loaded from their paths.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import urllib.error
import zipfile
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

pytestmark = pytest.mark.core

CI_DIR = Path(__file__).resolve().parents[2] / "ci" / "parquet-plugin"


def _load(name: str) -> ModuleType:
    """Import one of the build scripts from its path.

    Args:
        name: File name, e.g. `"soname.py"`.

    Returns:
        ModuleType: The loaded module.
    """
    path = CI_DIR / name
    # Registered under a prefixed key, not the bare stem: `verify` and `soname` are generic
    # enough to shadow a real installed module for the rest of the session.
    key = f"_ci_parquet_plugin_{path.stem}"
    spec = importlib.util.spec_from_file_location(key, path)
    assert spec is not None and spec.loader is not None, f"cannot load {path}"
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    spec.loader.exec_module(module)
    return module


soname_mod = _load("soname.py")
verify = _load("verify.py")
fetch_cpl = _load("fetch_cpl_config.py")


def _exec_fresh(name: str) -> ModuleType:
    """Execute one of the build scripts again, without registering it in `sys.modules`.

    The module-level loads above already put `CI_DIR` on `sys.path`, so a script's own
    bootstrap is a no-op by the time the second one runs. Re-executing a script against a
    `sys.path` the test controls is the only way to observe that bootstrap at all.

    Args:
        name: File name, e.g. `"verify.py"`.

    Returns:
        ModuleType: A freshly executed module object.
    """
    path = CI_DIR / name
    spec = importlib.util.spec_from_file_location(f"_fresh_{path.stem}", path)
    assert spec is not None and spec.loader is not None, f"cannot load {path}"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run_under_oo(script: str, *args: str) -> subprocess.CompletedProcess[str]:
    """Run one of the scripts in a real `python -OO`, where `__doc__` is None.

    Args:
        script: File name, e.g. `"verify.py"`.
        *args: Arguments to pass after the script path.

    Returns:
        subprocess.CompletedProcess: The finished process, with text streams.
    """
    return subprocess.run(
        [sys.executable, "-OO", str(CI_DIR / script), *args],
        capture_output=True,
        text=True,
        check=False,
    )


_PT_LOAD, _PT_DYNAMIC, _PT_NOTE = 1, 2, 4
_DT_NULL, _DT_NEEDED, _DT_STRTAB, _DT_STRSZ, _DT_SONAME, _DT_DEBUG = 0, 1, 5, 10, 14, 21


def _elf(
    *,
    so_name: str | None = None,
    needed: tuple[str, ...] = (),
    elf_class: int = 2,
    elf_data: int = 1,
    magic: bytes = b"\x7fELF",
    with_dynamic: bool = True,
    with_strtab: bool = True,
    with_strsz: bool = True,
    strtab_vaddr: int | None = None,
    strtab_size: int | None = None,
    extra_dynamic: bool = False,
) -> bytes:
    """Build a minimal ELF64 shared object carrying the given dynamic entries.

    `PT_LOAD` is mapped with `vaddr == offset`, so virtual-address translation is the identity
    and the fixture stays readable. The keyword switches exist to express the malformed cases.

    Args:
        so_name: Value for `DT_SONAME`, or `None` to omit it.
        needed: Values for `DT_NEEDED`, in order.
        elf_class: `2` for ELF64; anything else makes the parser reject the file.
        elf_data: `EI_DATA`; `1` is little-endian, `2` forges a big-endian object.
        magic: Leading bytes; override to forge a non-ELF file.
        with_dynamic: Emit the `PT_DYNAMIC` segment.
        with_strtab: Emit `DT_STRTAB`.
        with_strsz: Emit `DT_STRSZ`, which bounds the string table.
        strtab_vaddr: Override the string-table address, to point it outside every `PT_LOAD`.
        strtab_size: Override `DT_STRSZ`, to shrink the table below an index that is in use.
        extra_dynamic: Emit a second `PT_DYNAMIC`, which an object may not have.

    Returns:
        bytes: The synthetic object.
    """
    strings = bytearray(b"\x00")

    def add(text: str) -> int:
        offset = len(strings)
        strings.extend(text.encode() + b"\x00")
        return offset

    needed_offsets = [add(entry) for entry in needed]
    soname_offset = add(so_name) if so_name is not None else None

    phoff, phentsize = 64, 56
    phnum = 1 + (1 if with_dynamic else 0) + (1 if extra_dynamic else 0)
    dynoff = phoff + phnum * phentsize
    count = (
        len(needed)
        + (1 if soname_offset is not None else 0)
        + (1 if with_strtab else 0)
        + (1 if with_strsz else 0)
        + 1
    )
    dynsz = count * 16
    strtab_off = dynoff + dynsz

    entries: list[tuple[int, int]] = []
    if with_strtab:
        entries.append(
            (_DT_STRTAB, strtab_off if strtab_vaddr is None else strtab_vaddr)
        )
    if with_strsz:
        entries.append(
            (_DT_STRSZ, len(strings) if strtab_size is None else strtab_size)
        )
    if soname_offset is not None:
        entries.append((_DT_SONAME, soname_offset))
    entries.extend((_DT_NEEDED, off) for off in needed_offsets)
    entries.append((_DT_NULL, 0))

    total = strtab_off + len(strings)
    out = bytearray(total)
    out[0:4] = magic
    out[4] = elf_class
    out[5] = elf_data
    out[6] = 1
    struct.pack_into("<HHI", out, 16, 3, 0x3E, 1)
    struct.pack_into("<Q", out, 0x20, phoff)
    struct.pack_into("<H", out, 0x34, 64)
    struct.pack_into("<HH", out, 0x36, phentsize, phnum)

    struct.pack_into("<I", out, phoff, _PT_LOAD)
    struct.pack_into("<QQ", out, phoff + 0x08, 0, 0)
    struct.pack_into("<QQ", out, phoff + 0x20, total, total)
    struct.pack_into("<Q", out, phoff + 0x30, 0x1000)
    dynamic_slots = []
    if with_dynamic:
        dynamic_slots.append(phoff + phentsize)
    if extra_dynamic:
        dynamic_slots.append(phoff + phentsize * (2 if with_dynamic else 1))
    for base in dynamic_slots:
        struct.pack_into("<I", out, base, _PT_DYNAMIC)
        struct.pack_into("<QQ", out, base + 0x08, dynoff, dynoff)
        struct.pack_into("<QQ", out, base + 0x20, dynsz, dynsz)

    for index, (tag, value) in enumerate(entries):
        struct.pack_into("<Qq", out, dynoff + index * 16, tag, value)
    out[strtab_off : strtab_off + len(strings)] = strings
    return bytes(out)


def _retype_program_header(blob: bytes, index: int, p_type: int) -> bytes:
    """Rewrite one program header's `p_type`, leaving the layout untouched.

    Args:
        blob: An object built by `_elf`.
        index: Which program header to rewrite, counting from zero.
        p_type: The segment type to stamp on it.

    Returns:
        bytes: The object with that header retyped.
    """
    (phoff,) = struct.unpack_from("<Q", blob, 0x20)
    (phentsize,) = struct.unpack_from("<H", blob, 0x36)
    out = bytearray(blob)
    struct.pack_into("<I", out, phoff + index * phentsize, p_type)
    return bytes(out)


def _without_dt_null(blob: bytes) -> bytes:
    """Retag the terminating `DT_NULL`, so the dynamic section runs to its declared end.

    Args:
        blob: An object built by `_elf`, whose last dynamic entry is `DT_NULL`.

    Returns:
        bytes: The object with that entry turned into a `DT_DEBUG` the parser ignores.
    """
    (phoff,) = struct.unpack_from("<Q", blob, 0x20)
    phentsize, phnum = struct.unpack_from("<HH", blob, 0x36)
    out = bytearray(blob)
    for index in range(phnum):
        base = phoff + index * phentsize
        (p_type,) = struct.unpack_from("<I", blob, base)
        if p_type == _PT_DYNAMIC:
            (offset,) = struct.unpack_from("<Q", blob, base + 0x08)
            (size,) = struct.unpack_from("<Q", blob, base + 0x20)
            struct.pack_into("<Q", out, offset + size - 16, _DT_DEBUG)
    return bytes(out)


def _set_dynamic_value(blob: bytes, tag: int, value: int) -> bytes:
    """Overwrite the value of the first dynamic entry carrying `tag`.

    `_elf` computes its string-table indices from the strings it lays out, so a corrupt one
    cannot be expressed through its keywords; this stamps the value directly.

    Args:
        blob: An object built by `_elf`.
        tag: The `DT_*` tag whose value is replaced.
        value: The signed value to stamp on it.

    Returns:
        bytes: The object with that entry rewritten.
    """
    (phoff,) = struct.unpack_from("<Q", blob, 0x20)
    phentsize, phnum = struct.unpack_from("<HH", blob, 0x36)
    out = bytearray(blob)
    for index in range(phnum):
        base = phoff + index * phentsize
        (p_type,) = struct.unpack_from("<I", blob, base)
        if p_type != _PT_DYNAMIC:
            continue
        (offset,) = struct.unpack_from("<Q", blob, base + 0x08)
        (size,) = struct.unpack_from("<Q", blob, base + 0x20)
        for pos in range(offset, offset + size, 16):
            (found,) = struct.unpack_from("<Q", blob, pos)
            if found == tag:
                struct.pack_into("<q", out, pos + 8, value)
                return bytes(out)
    raise AssertionError(f"the fixture carries no dynamic entry with tag {tag}")


@pytest.fixture
def elf_file(tmp_path: Path):
    """Write a synthetic ELF and return its path.

    Returns:
        Callable[..., Path]: Takes the same keywords as `_elf`, plus `name`.
    """

    def _make(name: str = "x.so", **kwargs) -> Path:
        path = tmp_path / name
        path.write_bytes(_elf(**kwargs))
        return path

    return _make


class TestSoname:
    """Reading `DT_SONAME`, the value the plugin must link against."""

    def test_the_declared_soname_is_returned(self, elf_file):
        """The hashed name `auditwheel` writes is what comes back.

        Test scenario:
            This is the value the whole pipeline hinges on — the plugin's `DT_NEEDED` must equal
            it, or the plugin cannot resolve libgdal at load time.
        """
        path = elf_file(so_name="libgdal-58beb45a.so.39.3.13.3")

        assert soname_mod.soname(str(path)) == "libgdal-58beb45a.so.39.3.13.3"

    def test_an_object_without_a_soname_returns_none(self, elf_file):
        """A GDAL plugin declares none, and that must not be confused with an error."""
        assert soname_mod.soname(str(elf_file(needed=("libgdal.so.39",)))) is None

    def test_a_decoy_string_in_the_body_is_not_mistaken_for_the_soname(
        self, tmp_path: Path
    ):
        """The regression that cost a wrong conclusion during the spike.

        Test scenario:
            A real `libgdal` contains the literal text `libgdal.so.39` as unrelated payload while
            its `DT_SONAME` is the hashed name. Grep reports the decoy; the parser must report
            the dynamic entry. Here the decoy is appended after the string table.
        """
        path = tmp_path / "decoy.so"
        path.write_bytes(
            _elf(so_name="libgdal-58beb45a.so.39.3.13.3") + b"libgdal.so.39\x00"
        )

        assert soname_mod.soname(str(path)) == "libgdal-58beb45a.so.39.3.13.3", (
            "a text decoy in the body must not win over DT_SONAME"
        )

    def test_a_segment_of_an_unrelated_type_is_walked_past(self, tmp_path: Path):
        """A real library carries `PT_NOTE` / `PT_GNU_STACK` headers the parser must ignore.

        Test scenario:
            The program headers are `PT_LOAD`, `PT_DYNAMIC`, `PT_NOTE` in that order, so the
            scan has to step over a header it recognises as neither and keep going.
        """
        path = tmp_path / "noted.so"
        path.write_bytes(
            _retype_program_header(
                _elf(so_name="libgdal-abc.so.39", extra_dynamic=True), 2, _PT_NOTE
            )
        )

        assert soname_mod.soname(str(path)) == "libgdal-abc.so.39"

    def test_a_dynamic_section_with_no_terminator_is_read_to_its_declared_end(
        self, tmp_path: Path
    ):
        """Without `DT_NULL`, the segment's own `p_filesz` has to bound the walk.

        Test scenario:
            The terminating entry is retagged `DT_DEBUG`, so the loop runs out of segment
            instead of breaking; it must still report the soname rather than read past it.
        """
        path = tmp_path / "unterminated_dynamic.so"
        path.write_bytes(_without_dt_null(_elf(so_name="libgdal-abc.so.39")))

        assert soname_mod.soname(str(path)) == "libgdal-abc.so.39"

    def test_an_object_declaring_no_string_table_size_is_still_read(self, elf_file):
        """`DT_STRSZ` is optional, so the file's own length has to bound the table instead.

        Test scenario:
            Without this the `strtab_size is None` arm of `_string` is never taken by any
            test, and an object that omits `DT_STRSZ` would be rejected or misread unnoticed.
        """
        path = elf_file(so_name="libgdal-abc.so.39", with_strsz=False)

        assert soname_mod.soname(str(path)) == "libgdal-abc.so.39"

    def test_dependencies_are_read_without_a_string_table_size(self, elf_file):
        """`needed` shares the same bound, so it must cope with an absent `DT_STRSZ` too."""
        path = elf_file(
            needed=("libgdal-abc.so.39", "libarrow.so.2600"), with_strsz=False
        )

        assert soname_mod.needed(str(path)) == [
            "libgdal-abc.so.39",
            "libarrow.so.2600",
        ]


class TestNeeded:
    """Reading `DT_NEEDED`, used to find the Arrow libraries and to reject `libpython`."""

    def test_dependencies_come_back_in_declaration_order(self, elf_file):
        """Order matters only for readability, but a reordering would signal a parse bug."""
        deps = (
            "libgdal-58beb45a.so.39.3.13.3",
            "libarrow.so.2600",
            "libparquet.so.2600",
        )

        assert soname_mod.needed(str(elf_file(needed=deps))) == list(deps)

    def test_an_object_with_no_dependencies_yields_an_empty_list(self, elf_file):
        """Not an error — just nothing to stage."""
        assert soname_mod.needed(str(elf_file(so_name="libx.so.1"))) == []


class TestMalformedInput:
    """Every rejection path, which a real library cannot exercise."""

    def test_a_non_elf_file_is_rejected(self, elf_file):
        """A truncated download or an HTML error page must not parse as a library."""
        with pytest.raises(ValueError, match="not an ELF file"):
            soname_mod.soname(str(elf_file(magic=b"MZ\x00\x00")))

    def test_a_32_bit_object_is_rejected(self, elf_file):
        """The offsets this parser uses are ELF64-specific."""
        with pytest.raises(ValueError, match="not ELF64"):
            soname_mod.soname(str(elf_file(elf_class=1)))

    def test_an_object_without_a_dynamic_section_is_rejected(self, elf_file):
        """A static archive or object file has no dynamic section to read."""
        with pytest.raises(ValueError, match="no PT_DYNAMIC"):
            soname_mod.soname(str(elf_file(with_dynamic=False)))

    def test_a_missing_string_table_is_rejected(self, elf_file):
        """Without `DT_STRTAB` no name can be resolved."""
        path = str(elf_file(with_strtab=False))
        with pytest.raises(ValueError, match="no DT_STRTAB"):
            soname_mod.soname(path)

    def test_a_well_formed_object_without_a_soname_returns_none(self, elf_file):
        """A driver plugin declares no `DT_SONAME`; that is an answer, not an error."""
        assert soname_mod.soname(str(elf_file(so_name=None))) is None

    def test_a_string_table_outside_every_load_segment_is_rejected(self, elf_file):
        """A corrupt address must raise rather than silently read the wrong bytes."""
        with pytest.raises(ValueError, match="no PT_LOAD"):
            soname_mod.soname(str(elf_file(so_name="libx.so", strtab_vaddr=1 << 40)))

    @pytest.mark.parametrize("keep", [8, 16, 0x25, 0x37, 64, 96])
    def test_a_truncated_object_is_rejected_as_a_value_error(self, tmp_path, keep):
        """A short read must arrive as `ValueError`, not the `struct.error` it used to raise.

        `struct.error` does not subclass `ValueError`, so it bypassed the CLI's own handler and
        surfaced as a traceback with exit 1 from the interpreter rather than a diagnosis.
        """
        path = tmp_path / "cut.so"
        path.write_bytes(_elf(so_name="libx.so")[:keep])
        with pytest.raises(ValueError):
            soname_mod.soname(str(path))

    @pytest.mark.parametrize("keep, message", [(4, "not ELF64"), (5, "little-endian")])
    def test_a_file_too_short_to_identify_itself_is_rejected(
        self, tmp_path, keep, message
    ):
        """`data[4]` and `data[5]` are read before any length is known.

        Test scenario:
            A 4- or 5-byte file carries valid ELF magic and nothing else. Indexing past it
            raises `IndexError`, which is neither a `ValueError` nor a diagnosis, so the
            length guards in front of the class and endianness checks are what is pinned
            here -- the shortest truncation any other test exercises is 8 bytes.
        """
        path = tmp_path / "stub.so"
        path.write_bytes(_elf(so_name="libx.so")[:keep])

        with pytest.raises(ValueError, match=message):
            soname_mod.soname(str(path))

    def test_a_negative_string_index_is_rejected(self, tmp_path):
        """A corrupt offset must be refused, not read backwards out of the dynamic section.

        Test scenario:
            `DT_SONAME`'s value is signed, and `-1` lands on the final byte of the
            terminating `DT_NULL` -- a zero. Without the `index < 0` guard the reader finds
            its terminator immediately and reports an empty soname as a successful answer.
        """
        path = tmp_path / "negative.so"
        path.write_bytes(
            _set_dynamic_value(_elf(so_name="libgdal.so.39"), _DT_SONAME, -1)
        )

        with pytest.raises(ValueError, match="outside the"):
            soname_mod.soname(str(path))

    def test_a_big_endian_object_is_rejected(self, elf_file):
        """Every offset is unpacked little-endian, so a big-endian object must be refused."""
        with pytest.raises(ValueError, match="little-endian"):
            soname_mod.soname(str(elf_file(so_name="libx.so", elf_data=2)))

    def test_a_second_dynamic_section_is_rejected(self, elf_file):
        """Two `PT_DYNAMIC` segments made the result depend on program-header order."""
        with pytest.raises(ValueError, match="more than one PT_DYNAMIC"):
            soname_mod.soname(str(elf_file(so_name="libx.so", extra_dynamic=True)))

    def test_a_string_index_past_the_table_is_rejected(self, elf_file):
        """Reading past `DT_STRSZ` yielded a plausible but wrong name -- the worst outcome."""
        with pytest.raises(ValueError, match="outside the"):
            soname_mod.soname(str(elf_file(so_name="libgdal.so.39", strtab_size=1)))

    def test_a_name_running_past_the_declared_table_is_rejected(self, elf_file):
        """An index inside `DT_STRSZ` whose string is cut off by it must also be refused."""
        with pytest.raises(ValueError, match="unterminated"):
            soname_mod.soname(str(elf_file(so_name="libgdal.so.39", strtab_size=4)))

    def test_a_string_table_declared_past_the_end_of_the_file_is_rejected(
        self, elf_file
    ):
        """`DT_STRSZ` may promise more bytes than the file holds, with the index inside them.

        Test scenario:
            The table starts one byte before EOF and declares itself 4 KiB long, so the index
            clears the `DT_STRSZ` bound and still points past the last byte on disk -- the one
            place a plausible-looking name could be invented from unrelated memory.
        """
        length = len(_elf(so_name="libgdal.so.39"))
        path = elf_file(
            so_name="libgdal.so.39", strtab_size=4096, strtab_vaddr=length - 1
        )

        with pytest.raises(ValueError, match=r"index 1 is outside the string table"):
            soname_mod.soname(str(path))

    def test_an_unterminated_string_is_rejected(self, tmp_path):
        """A table whose last string has no NUL must raise rather than run off the end."""
        blob = bytearray(_elf(so_name="libgdal.so.39"))
        while blob and blob[-1] == 0:
            del blob[-1]
        path = tmp_path / "unterminated.so"
        path.write_bytes(bytes(blob))
        with pytest.raises(ValueError):
            soname_mod.soname(str(path))


class TestProgramHeaderSanity:
    """A garbage program-header table must be rejected, not half-believed."""

    @staticmethod
    def _with_ph_fields(blob: bytes, phentsize: int, phnum: int) -> bytes:
        """Return `blob` with e_phentsize and e_phnum overwritten."""
        out = bytearray(blob)
        struct.pack_into("<HH", out, 0x36, phentsize, phnum)
        return bytes(out)

    def test_an_implausible_entry_size_is_rejected(self, tmp_path):
        """A zero e_phentsize re-reads one header N times, inventing or hiding PT_DYNAMIC.

        Test scenario:
            Before the check this produced a confident wrong answer -- with the dynamic
            segment first it reported "more than one PT_DYNAMIC", and otherwise "no
            PT_DYNAMIC", neither of which is what is wrong with the file.
        """
        path = tmp_path / "bad_entsize.so"
        path.write_bytes(self._with_ph_fields(_elf(so_name="libx.so"), 0, 2))

        with pytest.raises(ValueError, match="implausible e_phentsize"):
            soname_mod.soname(str(path))

    def test_the_pn_xnum_escape_is_rejected(self, tmp_path):
        """With e_phnum == 0xffff the real count lives in a section header this parser skips."""
        path = tmp_path / "xnum.so"
        path.write_bytes(self._with_ph_fields(_elf(so_name="libx.so"), 56, 0xFFFF))

        with pytest.raises(ValueError, match="PN_XNUM"):
            soname_mod.soname(str(path))

    def test_an_object_with_no_program_headers_is_rejected(self, tmp_path):
        """Zero headers cannot carry a dynamic section; say that rather than looping zero times."""
        path = tmp_path / "noph.so"
        path.write_bytes(self._with_ph_fields(_elf(so_name="libx.so"), 56, 0))

        with pytest.raises(ValueError, match="no program headers"):
            soname_mod.soname(str(path))


class TestAgainstARealLibrary:
    """Cross-check the hand-rolled parser against an independent reader.

    `_elf()` is built from the same ELF64 offsets `soname.py` reads, so the two agreeing proves
    only that they agree. These tests parse a real shared object instead, and compare against the
    system's own tooling where it exists. Skipped off Linux and where no `.so` or reader is
    available, which is why the synthetic cases above carry the error-path coverage.
    """

    @staticmethod
    def _a_real_shared_object() -> Path | None:
        """Return some real ELF shared object from the running environment, or None."""
        found = None
        for root in sys.path:
            if not root:
                continue
            candidates = (
                sorted(Path(root).glob("**/*.so"))[:1] if Path(root).is_dir() else []
            )
            for candidate in candidates:
                if candidate.is_file() and candidate.read_bytes()[:4] == b"\x7fELF":
                    found = candidate
                    break
            if found is not None:
                break
        return found

    @pytest.mark.skipif(
        not sys.platform.startswith("linux"), reason="ELF is Linux-only here"
    )
    def test_the_parser_reads_a_real_object(self):
        """A real `.so` must parse, and report dependencies that look like libraries."""
        target = self._a_real_shared_object()
        if target is None:
            pytest.skip("no ELF shared object found on sys.path")
        entries = soname_mod.needed(str(target))
        assert all(entry and "\x00" not in entry for entry in entries)
        declared = soname_mod.soname(str(target))
        assert declared is None or declared.strip() == declared

    @pytest.mark.skipif(
        not sys.platform.startswith("linux"), reason="ELF is Linux-only here"
    )
    def test_the_parser_agrees_with_readelf(self):
        """Independent confirmation: `readelf -d` must report the same soname and needs."""
        target = self._a_real_shared_object()
        if target is None:
            pytest.skip("no ELF shared object found on sys.path")
        if shutil.which("readelf") is None:
            pytest.skip("readelf unavailable on this machine")
        dump = subprocess.run(
            ["readelf", "-d", str(target)],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        expected_needed = re.findall(r"\(NEEDED\).*?\[([^\]]+)\]", dump)
        assert soname_mod.needed(str(target)) == expected_needed
        expected_soname = re.findall(r"\(SONAME\).*?\[([^\]]+)\]", dump)
        assert soname_mod.soname(str(target)) == (
            expected_soname[0] if expected_soname else None
        )


class TestUsageWithoutDocstrings:
    """`python -OO` strips docstrings, which the scripts must not depend on.

    The literal-attribute checks below cannot see the bug they describe: under an ordinary
    interpreter `_SUMMARY = __doc__.splitlines()[0]` is a perfectly good non-empty string, so
    reverting the fix leaves them green while `python -OO <script> --help` raises
    `AttributeError: 'NoneType' object has no attribute 'splitlines'`. The subprocess tests
    are the ones that prove it; the attribute checks only pin that the name still exists.
    """

    @pytest.mark.parametrize("module", ["verify.py"])
    def test_each_script_describes_itself_without_its_docstring(self, module):
        """The summary is a module attribute, which the -OO tests below then exercise."""
        loaded = _load(module)
        assert isinstance(loaded._SUMMARY, str)
        assert loaded._SUMMARY.strip()

    def test_the_soname_usage_line_is_a_literal(self):
        """`soname.py`'s usage text is needed on the exit-2 path, where -OO must not break it."""
        assert "soname.py" in soname_mod._USAGE

    @pytest.mark.parametrize(
        "script, summary",
        [
            ("verify.py", verify._SUMMARY),
        ],
    )
    def test_each_script_prints_its_summary_under_oo(self, script, summary):
        """Run for real under -OO: `--help` must reach argparse and name the script's job.

        Test scenario:
            With `__doc__` stripped to None, deriving the summary from it raises at import --
            before argparse exists -- so the script dies on `--help` instead of describing
            itself. A green exit plus the summary in stdout is the only proof the literal
            survived optimisation.
        """
        result = _run_under_oo(script, "--help")

        assert result.returncode == 0, f"-OO --help failed: {result.stderr}"
        assert summary in result.stdout, (
            f"the summary is missing from -OO --help output: {result.stdout!r}"
        )

    def test_the_soname_usage_line_survives_oo(self):
        """`soname.py` has no argparse, so its exit-2 path prints `_USAGE` itself."""
        result = _run_under_oo("soname.py")

        assert result.returncode == 2, f"expected the usage exit code: {result.stderr}"
        assert soname_mod._USAGE in result.stderr, (
            f"the usage line is missing from -OO stderr: {result.stderr!r}"
        )


class TestScriptSysPathBootstrap:
    """Each packaging script puts its own directory on `sys.path` to reach `soname.py`.

    `verify.py` does `from soname import needed` -- a bare name, with no
    package to qualify it, because they run as loose scripts in a container where nothing is
    installed. That import resolves only because each script inserts its own directory at
    import time, and it must insert it exactly once: doing it per call grew `sys.path` without
    bound and registered repeated modules under that generic name.
    """

    def test_verify_adds_its_own_directory(self, monkeypatch):
        """Observable only against a `sys.path` the test has pruned first.

        Test scenario:
            The module-level loads at the top of this file already added `CI_DIR`, so the
            insertion in whichever script loads second is a no-op in an ordinary run.
        """
        monkeypatch.setattr(sys, "path", [p for p in sys.path if p != str(CI_DIR)])

        _exec_fresh("verify.py")

        assert sys.path.count(str(CI_DIR)) == 1, (
            f"CI_DIR was not inserted exactly once: {sys.path[:3]}"
        )

    def test_a_second_execution_does_not_duplicate_the_entry(self, monkeypatch):
        """The `not in sys.path` guard is what keeps a re-import from stacking duplicates."""
        monkeypatch.setattr(sys, "path", [p for p in sys.path if p != str(CI_DIR)])

        _exec_fresh("verify.py")
        _exec_fresh("verify.py")

        assert sys.path.count(str(CI_DIR)) == 1, (
            f"the entry was inserted twice: {sys.path[:3]}"
        )

    def test_the_inserted_directory_is_what_makes_the_bare_import_resolve(
        self, monkeypatch, elf_file
    ):
        """Proves the bootstrap is load-bearing rather than cosmetic.

        Test scenario:
            `soname` is dropped from `sys.modules` first, so a cached copy left behind by an
            earlier test cannot satisfy the import and make this pass for the wrong reason.
            `_parsed_needed` then has to find `soname.py` through the entry the script added.
        """
        monkeypatch.setattr(sys, "path", [p for p in sys.path if p != str(CI_DIR)])
        stale = sys.modules.pop("soname", None)
        try:
            fresh = _exec_fresh("verify.py")
            needs = fresh._parsed_needed(elf_file(needed=("libgdal-abc.so.39",)))
        finally:
            if stale is not None:
                sys.modules["soname"] = stale

        assert needs == ["libgdal-abc.so.39"], (
            f"the bare import did not resolve: {needs}"
        )


class TestSonameCli:
    """The command-line surface `build.sh` depends on."""

    def test_the_needed_flag_is_accepted_after_the_path(self, elf_file, capsys):
        """`soname.py <file> --needed` used to treat the flag as a second path."""
        path = str(elf_file(needed=("libgdal-abc.so.39", "libarrow.so.2600")))

        code = soname_mod.main(["soname.py", path, "--needed"])

        out = capsys.readouterr().out
        assert code == 0
        assert out.split() == ["libgdal-abc.so.39", "libarrow.so.2600"]

    def test_printing_the_soname_succeeds(self, elf_file, capsys):
        """`build.sh` captures stdout into `core-soname.txt`."""
        code = soname_mod.main(
            ["soname.py", str(elf_file(so_name="libgdal-abc.so.39"))]
        )

        assert code == 0
        assert capsys.readouterr().out.strip() == "libgdal-abc.so.39"

    def test_printing_dependencies_succeeds(self, elf_file, capsys):
        """`--needed` is how the staging loop finds the Arrow libraries."""
        path = elf_file(needed=("libarrow.so.2600", "libparquet.so.2600"))

        code = soname_mod.main(["soname.py", "--needed", str(path)])

        assert code == 0
        assert capsys.readouterr().out.split() == [
            "libarrow.so.2600",
            "libparquet.so.2600",
        ]

    def test_a_missing_soname_exits_nonzero(self, elf_file, capsys):
        """`build.sh` runs under `set -e`, so the exit code is the signal."""
        code = soname_mod.main(["soname.py", str(elf_file(needed=("libc.so.6",)))])

        assert code == 1
        assert "no DT_SONAME" in capsys.readouterr().err

    def test_an_unreadable_path_exits_nonzero(self, tmp_path: Path, capsys):
        """A wheel that failed to extract must stop the build, not produce an empty name."""
        code = soname_mod.main(["soname.py", str(tmp_path / "absent.so")])

        assert code == 1
        assert "soname.py:" in capsys.readouterr().err

    def test_wrong_argument_count_exits_two(self, capsys):
        """Usage errors are distinct from parse failures."""
        assert soname_mod.main(["soname.py"]) == 2


class TestVerifyDiscovery:
    """`verify.py`'s locators, which must mirror how pyramids-core finds things."""

    def test_a_missing_plugin_package_is_reported(self, monkeypatch):
        """Running the verifier before installing the wheel should say so plainly."""
        monkeypatch.setattr(verify.importlib.util, "find_spec", lambda name: None)

        with pytest.raises(SystemExit, match="pyramids_lazy is not installed"):
            verify._plugin_dir()

    def test_the_plugin_directory_is_found_without_importing(
        self, monkeypatch, tmp_path: Path
    ):
        """Discovery uses `find_spec` only — the same contract pyramids-core honours.

        Test scenario:
            Importing the companion during discovery would drag its dependency tree into
            `import pyramids`, so the verifier must not do it either.
        """
        package = tmp_path / "pyramids_lazy"
        (package / "gdalplugins").mkdir(parents=True)

        class _Spec:
            submodule_search_locations = [str(package)]

        monkeypatch.setattr(verify.importlib.util, "find_spec", lambda name: _Spec())

        assert verify._plugin_dir() == package / "gdalplugins"


class TestVerifyNonElfObjects:
    """The ELF path rejects a non-ELF object; pinned to Linux so that branch is exercised."""

    @pytest.fixture(autouse=True)
    def _force_elf_path(self, monkeypatch):
        """check_link dispatches on sys.platform; these fixtures are ELF, so pin that branch."""
        monkeypatch.setattr(verify.sys, "platform", "linux")

    @staticmethod
    def _macho(path: Path) -> Path:
        """Write a file with 64-bit Mach-O magic rather than ELF."""
        path.write_bytes(bytes.fromhex("cffaedfe0c00000100000000") + b"\x00" * 200)
        return path

    def test_a_mach_o_plugin_is_refused_with_a_diagnosis(self, tmp_path):
        """The driver itself is globbed as `.so` or `.dylib`; a Mach-O object is rejected.

        Test scenario:
            `check_link` globs `ogr_Parquet.*`, so a Mach-O driver was handed straight to the ELF
            `soname()`/`needed()` parser, which answered `ValueError: not an ELF file` -- an
            unhandled traceback out of a script whose contract is to exit with a message.
        """
        plugins = tmp_path / "gdalplugins"
        plugins.mkdir()
        self._macho(plugins / "ogr_Parquet.dylib")

        with pytest.raises(SystemExit, match="not an ELF object"):
            verify.check_link(plugins)


class TestDamagedElfObjects:
    """ELF magic is not enough: a truncated object must still exit with a diagnosis."""

    @pytest.fixture(autouse=True)
    def _force_elf_path(self, monkeypatch):
        """check_link dispatches on sys.platform; pin the ELF branch for these ELF fixtures."""
        monkeypatch.setattr(verify.sys, "platform", "linux")

    def test_a_truncated_staged_library_stops_the_link_check(self, tmp_path):
        """It escaped as `ValueError` past the libpython assertion it should have failed.

        Test scenario:
            `_require_elf` screens foreign formats by magic, so an object that is genuinely
            ELF but cut short sailed through it and raised out of the parser instead. The plugin
            itself carries no libgdal (host-resolution contract), so the check reaches the staged
            Arrow sibling, which is truncated.
        """
        plugins = tmp_path / "gdalplugins"
        plugins.mkdir()
        (plugins / "ogr_Parquet.so").write_bytes(_elf(needed=("libarrow.so.2600",)))
        (plugins / "libarrow.so.2600").write_bytes(
            _elf(so_name="libarrow.so.2600")[:0x30]
        )

        with pytest.raises(SystemExit, match="not a readable ELF object"):
            verify.check_link(plugins)


class TestCorePluginDirectory:
    """Core's own bundled plugins must survive PYRAMIDS_KEEP_GDAL_ENV."""

    def test_the_bundled_directory_is_found_when_the_wheel_ships_one(
        self, tmp_path, monkeypatch
    ):
        """Only the conda-extract and vcpkg wheels ship it; it must be picked up when present."""
        package = tmp_path / "pyramids"
        bundled = package / "_data" / "gdalplugins"
        bundled.mkdir(parents=True)
        monkeypatch.setattr(
            verify.importlib.util,
            "find_spec",
            lambda name: SimpleNamespace(submodule_search_locations=[str(package)]),
        )

        assert verify._core_plugin_dir() == bundled

    def test_its_absence_is_a_normal_answer(self, tmp_path, monkeypatch):
        """The from-source Linux wheels compile those drivers in, so there is no directory."""
        package = tmp_path / "pyramids"
        package.mkdir()
        monkeypatch.setattr(
            verify.importlib.util,
            "find_spec",
            lambda name: SimpleNamespace(submodule_search_locations=[str(package)]),
        )

        assert verify._core_plugin_dir() is None

    def test_an_uninstalled_core_is_a_normal_answer(self, monkeypatch):
        """`check_link` already reports a missing core; this must not raise instead."""
        monkeypatch.setattr(verify.importlib.util, "find_spec", lambda name: None)

        assert verify._core_plugin_dir() is None


class TestVerifyDriverPath:
    """Composing GDAL_DRIVER_PATH without discarding what is already there."""

    def test_the_plugin_directory_comes_first(self):
        """GDAL takes the first match, so the companion directory must lead."""
        plugins = Path("/site/companion/gdalplugins")

        composed = verify.driver_path(plugins, "")

        assert composed == str(plugins)

    def test_an_existing_value_is_kept(self):
        """Overwriting it drops core's own bundled plugins and any inherited directory.

        Test scenario:
            Assigning the variable outright made unrelated drivers disappear while this
            script still reported success, which is worse than failing.
        """
        existing = os.pathsep.join(["/site/pyramids/gdalplugins", "/opt/gdal/plugins"])

        composed = verify.driver_path(Path("/site/companion/gdalplugins"), existing)

        assert composed.split(os.pathsep) == [
            str(Path("/site/companion/gdalplugins")),
            "/site/pyramids/gdalplugins",
            "/opt/gdal/plugins",
        ]

    def test_empty_segments_are_dropped(self):
        """A trailing separator otherwise becomes an empty path GDAL scans as the cwd."""
        composed = verify.driver_path(Path("/a"), os.pathsep.join(["", "/b", ""]))

        assert composed.split(os.pathsep) == [str(Path("/a")), "/b"]

    def test_a_repeated_directory_appears_once(self):
        """Re-running must not grow the variable without bound."""
        composed = verify.driver_path(Path("/a"), os.pathsep.join(["/a", "/b"]))

        assert composed.split(os.pathsep) == [str(Path("/a")), "/b"]

    def test_a_directory_differing_only_by_a_trailing_separator_appears_once(self):
        """The de-duplication normalises paths, so `/a/` and `/a` are one directory.

        Test scenario:
            The test above is satisfied on Linux by plain string equality, because
            `str(Path("/a"))` is `/a` there -- so it cannot tell `os.path.normpath` from a
            `part in parts` check. A trailing separator distinguishes them on both platforms,
            and a duplicated directory makes GDAL scan it twice on every re-run.
        """
        existing = os.pathsep.join([f"/a{os.sep}", "/b"])

        composed = verify.driver_path(Path("/a"), existing)

        assert composed.split(os.pathsep) == [str(Path("/a")), "/b"], (
            f"a trailing separator was treated as a second directory: {composed!r}"
        )


class TestVerifyLinkCheck:
    """`verify.py`'s Linux link assertion — the host-resolution contract (#100).

    A GDAL plugin is `dlopen`-ed **by** libgdal, into a process where libgdal is already
    resident, so on Linux it must carry **no** libgdal `DT_NEEDED` of its own and resolve those
    symbols from the host (pyramids-lazy promotes them `RTLD_GLOBAL` via core's
    `promote_gdal_symbols()`). A plugin that still names core's hashed soname reaches a
    pip-wheel-only private file that a conda/source-GDAL core does not provide, so this now refuses
    any surviving libgdal link rather than requiring it. It is worth testing even though the rest
    of `verify.py` needs a real Linux install to exercise.
    """

    @pytest.fixture(autouse=True)
    def _force_elf_path(self, monkeypatch):
        """check_link dispatches on sys.platform; these fixtures are ELF, so pin that branch."""
        monkeypatch.setattr(verify.sys, "platform", "linux")

    @pytest.fixture
    def staged(self, tmp_path: Path):
        """Stage a plugin directory holding an `ogr_Parquet.so` with chosen dependencies.

        Returns:
            Callable[[tuple[str, ...]], Path]: Takes the plugin's `DT_NEEDED` entries and returns
                the plugin directory. No core library is faked: the host-resolution check never
                reads one, which is the whole point of #100 (it runs in a conda layout with none).
        """

        def _make(plugin_needs: tuple[str, ...]) -> Path:
            plugins = tmp_path / "gdalplugins"
            plugins.mkdir(exist_ok=True)
            (plugins / "ogr_Parquet.so").write_bytes(_elf(needed=plugin_needs))
            return plugins

        return _make

    def test_a_plugin_with_no_libgdal_dt_needed_passes(self, staged, capsys):
        """The host-resolution contract: the plugin links its Arrow siblings but no libgdal."""
        plugins = staged(("libarrow.so.2600", "libparquet.so.2600"))

        assert verify.check_link(plugins) == "libgdal resolved from host"
        assert "host-resolved" in capsys.readouterr().out

    def test_a_plugin_linking_the_hashed_core_soname_is_refused(self, staged):
        """The defect #100 removes: naming core's auditwheel soname a conda core cannot provide.

        Test scenario:
            The old build linked `libgdal-<hash>.so.39.3.13.3` directly, so the plugin could
            only ever load beside the one pip-wheel core it was built against. A surviving libgdal
            `DT_NEEDED` must now fail, because the fix is to carry none and host-resolve.
        """
        plugins = staged(("libgdal-58beb45a.so.39.3.13.3", "libarrow.so.2600"))

        with pytest.raises(SystemExit, match="no libgdal DT_NEEDED"):
            verify.check_link(plugins)

    def test_a_plugin_linking_plain_libgdal_is_also_refused(self, staged):
        """Any libgdal link fails, mangled or not — the contract is zero libgdal dependencies."""
        plugins = staged(("libgdal.so.39",))

        with pytest.raises(SystemExit, match="no libgdal DT_NEEDED"):
            verify.check_link(plugins)

    def test_a_libpython_dependency_is_refused(self, staged):
        """Re-checked after install, not only at packaging time."""
        plugins = staged(("libarrow.so.2600", "libpython3.12.so.1.0"))

        with pytest.raises(SystemExit, match="py3-none tag is a lie"):
            verify.check_link(plugins)

    def test_a_directory_holding_no_loadable_driver_is_refused(self, staged):
        """A debug stub is not a driver: only `.so` and `.dylib` count as one.

        Test scenario:
            `ogr_Parquet.so.debug` matches the `ogr_Parquet.*` glob, so without the suffix
            filter the verifier would read dependencies out of a symbol file and report on it.
        """
        plugins = staged(("libarrow.so.2600",))
        (plugins / "ogr_Parquet.so").rename(plugins / "ogr_Parquet.so.debug")

        with pytest.raises(SystemExit, match="no ogr_Parquet"):
            verify.check_link(plugins)


class TestVerifyLinkCheckMacho:
    """check_link's macOS branch under the host-resolution contract (``_macho_deps`` mocked).

    A GDAL plugin must carry no libgdal load command of its own: the
    ``@loader_path/../../pyramids/.dylibs/libgdal.<ver>.dylib`` hop a delocate layout records is
    now a failure, not a requirement. The load-command reader is mocked so the logic runs on any
    host; a real otool read is covered separately where a dylib exists.
    """

    @pytest.fixture(autouse=True)
    def _force_macos(self, monkeypatch):
        """Pin the darwin branch regardless of the host the suite runs on."""
        monkeypatch.setattr(verify.sys, "platform", "darwin")

    @pytest.fixture
    def plugin_with(self, monkeypatch, tmp_path: Path):
        """Build a plugin directory and supply the load commands otool would report for it.

        Returns:
            Callable[[list[str]], Path]: Takes the plugin's load commands and returns the plugin
                directory. The core's own libraries are not created -- the macOS contract no
                longer reads them.
        """

        def _make(plugin_loads: list[str]) -> Path:
            plugins = tmp_path / "gdalplugins"
            plugins.mkdir(exist_ok=True)
            (plugins / "ogr_Parquet.so").write_bytes(b"\xcf\xfa\xed\xfe")
            monkeypatch.setattr(verify, "_macho_deps", lambda path: list(plugin_loads))
            return plugins

        return _make

    def test_a_plugin_with_no_libgdal_load_passes(self, plugin_with, capsys):
        """Host resolution: the plugin loads its Arrow siblings but records no libgdal."""
        plugins = plugin_with(["@rpath/libarrow.2600.dylib"])

        assert verify.check_link(plugins) == "libgdal resolved from host"
        assert "OK (libgdal host-resolved)" in capsys.readouterr().out

    def test_a_libgdal_load_command_is_refused(self, plugin_with):
        """The defect: the @loader_path hop into core's private .dylibs must be rejected."""
        plugins = plugin_with(
            [
                "@loader_path/../../pyramids/.dylibs/libgdal.39.3.13.3.dylib",
                "@rpath/libarrow.2600.dylib",
            ]
        )

        with pytest.raises(SystemExit, match="records a libgdal load command"):
            verify.check_link(plugins)

    def test_a_python_dependency_is_refused(self, plugin_with):
        """No staged object may load libpython; the py3-none tag promises it."""
        plugins = plugin_with(["@rpath/libpython3.12.dylib"])

        with pytest.raises(SystemExit, match="py3-none tag is a lie"):
            verify.check_link(plugins)

    def test_a_directory_holding_no_loadable_driver_is_refused(self, plugin_with):
        """Only ``.so``/``.dylib`` count as the driver; a debug sidecar is not one."""
        plugins = plugin_with([])
        (plugins / "ogr_Parquet.so").rename(plugins / "ogr_Parquet.so.debug")

        with pytest.raises(SystemExit, match="no ogr_Parquet"):
            verify.check_link(plugins)


class TestVerifyLinkCheckPE:
    """check_link's Windows branch under the delay-load contract (#99; both readers mocked).

    Host resolution on Windows is delay-load: GDAL must appear in the plugin's DELAY-load imports
    and must NOT be a direct bound import (a bound ``gdal-<hash>.dll`` pins one core build / the
    pip-wheel layout). The readers are mocked so the decision logic runs on any host; the real PE
    parsers are covered by ``TestPeImportParser`` / ``TestPeDelayImportParser``.
    """

    @pytest.fixture(autouse=True)
    def _force_windows(self, monkeypatch):
        """Pin the win32 branch regardless of the host the suite runs on."""
        monkeypatch.setattr(verify.sys, "platform", "win32")

    @pytest.fixture
    def plugin_with(self, monkeypatch, tmp_path: Path):
        """Build a plugin directory and supply its bound + delay-load import tables.

        Returns:
            Callable[[list[str], list[str]], Path]: Takes the driver's bound imports and its
                delay-load imports, and returns the plugin directory. The core's own DLL is not
                created -- the delay-load contract no longer reads it.
        """

        def _make(bound: list[str], delayed: list[str]) -> Path:
            plugins = tmp_path / "gdalplugins"
            plugins.mkdir(exist_ok=True)
            (plugins / "ogr_Parquet.dll").write_bytes(b"MZ")
            monkeypatch.setattr(verify, "_pe_imports", lambda path: list(bound))
            monkeypatch.setattr(verify, "_pe_delay_imports", lambda path: list(delayed))
            return plugins

        return _make

    def test_a_delay_loaded_gdal_passes(self, plugin_with, capsys):
        """Host resolution: gdal is delay-loaded, and bound imports carry no gdal."""
        plugins = plugin_with(["arrow.dll", "KERNEL32.dll"], ["gdal-2c0038e2.dll"])

        assert verify.check_link(plugins) == "gdal delay-load gdal-2c0038e2.dll"
        assert "OK (gdal delay-loaded, host-resolved)" in capsys.readouterr().out

    def test_an_unhashed_delay_loaded_gdal_passes(self, plugin_with):
        """The conda layout name (unhashed gdal.dll) is accepted the same way."""
        plugins = plugin_with(["arrow.dll"], ["gdal.dll"])

        assert verify.check_link(plugins) == "gdal delay-load gdal.dll"

    def test_a_directly_bound_gdal_is_refused(self, plugin_with):
        """The #99 defect: gdal bound in the normal import table pins one core build."""
        plugins = plugin_with(["gdal-2c0038e2.dll", "arrow.dll"], [])

        with pytest.raises(SystemExit, match="binds gdal directly"):
            verify.check_link(plugins)

    def test_a_bound_gdal_is_refused_even_when_also_delay_loaded(self, plugin_with):
        """A direct bind is the hazard regardless of a delay entry also being present."""
        plugins = plugin_with(["gdal-2c0038e2.dll"], ["gdal-2c0038e2.dll"])

        with pytest.raises(SystemExit, match="binds gdal directly"):
            verify.check_link(plugins)

    def test_no_gdal_at_all_is_refused(self, plugin_with):
        """Missing /DELAYLOAD wiring: gdal is neither bound nor delay-loaded."""
        plugins = plugin_with(["arrow.dll", "KERNEL32.dll"], ["arrow.dll"])

        with pytest.raises(SystemExit, match="delay-loads no gdal DLL"):
            verify.check_link(plugins)

    def test_a_python_dependency_is_refused(self, plugin_with):
        """No staged object may import a python3*.dll, bound or delay-loaded."""
        plugins = plugin_with([], ["gdal.dll", "python312.dll"])

        with pytest.raises(SystemExit, match="py3-none tag is a lie"):
            verify.check_link(plugins)

    def test_a_directory_holding_no_loadable_driver_is_refused(self, plugin_with):
        """Only ``.dll`` counts as the driver; a stray .pdb is not one."""
        plugins = plugin_with([], ["gdal.dll"])
        (plugins / "ogr_Parquet.dll").rename(plugins / "ogr_Parquet.pdb")

        with pytest.raises(SystemExit, match="no ogr_Parquet"):
            verify.check_link(plugins)


@pytest.mark.skipif(sys.platform != "darwin", reason="otool is macOS-only")
class TestMachoDepsAgainstARealLibrary:
    """`_macho_deps` must read a real dylib's load commands through otool."""

    def test_it_lists_the_load_commands_of_a_real_mach_o(self):
        """The interpreter is a real on-disk Mach-O; otool must list its load commands."""
        deps = verify._macho_deps(Path(sys.executable))

        assert isinstance(deps, list)
        assert deps, "a real executable loads at least libSystem"


@pytest.mark.skipif(
    not sys.platform.startswith("win"),
    reason="PE import parsing is exercised on Windows",
)
class TestPeImportsAgainstARealDll:
    """`_pe_imports` must read a real DLL's import table."""

    def test_it_reads_a_real_dll_import_table(self):
        """The interpreter's own DLL is a real PE with a non-trivial import table."""
        tag = f"python{sys.version_info.major}{sys.version_info.minor}.dll"
        candidates = [
            Path(sys.prefix) / tag,
            *sorted((Path(sys.prefix) / "DLLs").glob("*.dll")),
        ]
        target = next((c for c in candidates if c.is_file()), None)
        if target is None:
            pytest.skip("no DLL found beside the interpreter")

        imports = verify._pe_imports(target)

        assert isinstance(imports, list)
        assert all(name for name in imports)


#: Where _pe() lays its single section: RVAs 0x1000.. map to file offsets 0x400.., 0x400 long.
_PE_SECT_VADDR = 0x1000
_PE_SECT_RAW = 0x400
_PE_SECT_SIZE = 0x400


def _pe(
    *,
    dos: bytes = b"MZ",
    pe_sig: bytes = b"PE\x00\x00",
    opt_magic: int = 0x20B,
    import_rva: int = 0x1000,
    descriptors: tuple[int, ...] = (0x1200,),
    delay_rva: int = 0,
    delay_descriptors: tuple[int, ...] = (),
    names: dict[int, bytes] | None = None,
) -> bytes:
    """Build a minimal PE whose import table `_pe_imports` can walk.

    Enough of DOS header → PE header → optional header → data directory 1 → one section to drive
    every branch of the parser from bytes, the way `_elf()` does for the ELF reader. The keyword
    switches forge the malformed cases (foreign magic, no signature, an out-of-section RVA).

    Args:
        dos: Leading two bytes; override to forge a non-PE file.
        pe_sig: The four-byte PE signature; override to break it.
        opt_magic: ``0x20B`` (PE32+) or ``0x10B`` (PE32); anything else is the "unknown magic"
            case the parser rejects.
        import_rva: The import-directory RVA. ``0`` means "no imports"; a value outside the one
            section forces the no-section branch.
        descriptors: One name RVA per import descriptor; a null terminator is appended.
        delay_rva: The delay-import-directory RVA (data dir 13); ``0`` means "no delay imports".
        delay_descriptors: One name RVA per 32-byte delay descriptor; a null record is appended.
        names: Maps a name RVA to the DLL-name bytes written there.

    Returns:
        bytes: The synthetic PE image.
    """
    names = names if names is not None else {0x1200: b"gdal.dll"}
    fixed = 112 if opt_magic == 0x20B else 96
    opt_size = (
        fixed + 16 * 8
    )  # the 16 data directories follow the fixed optional header
    e_lfanew = 0x40
    coff = e_lfanew + 4
    opt_off = coff + 20
    sec_off = opt_off + opt_size
    blob = bytearray(_PE_SECT_RAW + _PE_SECT_SIZE)
    blob[0:2] = dos
    struct.pack_into("<I", blob, 0x3C, e_lfanew)
    blob[e_lfanew : e_lfanew + 4] = pe_sig
    struct.pack_into("<H", blob, coff + 0, 0x8664)  # machine
    struct.pack_into("<H", blob, coff + 2, 1)  # one section
    struct.pack_into("<H", blob, coff + 16, opt_size)  # size of the optional header
    struct.pack_into("<H", blob, opt_off, opt_magic)
    struct.pack_into(
        "<I", blob, opt_off + fixed + 8, import_rva
    )  # data dir 1 (imports) RVA
    struct.pack_into("<I", blob, opt_off + fixed + 12, 0x28)  # its size
    struct.pack_into(
        "<I", blob, opt_off + fixed + 13 * 8, delay_rva
    )  # data dir 13 (delay import) RVA
    struct.pack_into("<I", blob, opt_off + fixed + 13 * 8 + 4, 0x40)  # its size
    struct.pack_into("<I", blob, sec_off + 8, _PE_SECT_SIZE)  # virtual size
    struct.pack_into("<I", blob, sec_off + 12, _PE_SECT_VADDR)  # virtual address
    struct.pack_into("<I", blob, sec_off + 16, _PE_SECT_SIZE)  # raw size
    struct.pack_into("<I", blob, sec_off + 20, _PE_SECT_RAW)  # raw pointer

    def _in_section(rva: int) -> bool:
        return _PE_SECT_VADDR <= rva < _PE_SECT_VADDR + _PE_SECT_SIZE

    if _in_section(import_rva):
        off = _PE_SECT_RAW + (import_rva - _PE_SECT_VADDR)
        for name_rva in (*descriptors, 0):
            struct.pack_into(
                "<I", blob, off + 12, name_rva
            )  # IMAGE_IMPORT_DESCRIPTOR.Name
            off += 20
    if _in_section(delay_rva):
        off = _PE_SECT_RAW + (delay_rva - _PE_SECT_VADDR)
        for name_rva in (*delay_descriptors, 0):
            struct.pack_into("<I", blob, off + 4, name_rva)  # ImgDelayDescr.rvaDLLName
            off += 32
    for rva, raw in names.items():
        if _in_section(rva):
            start = _PE_SECT_RAW + (rva - _PE_SECT_VADDR)
            blob[start : start + len(raw)] = raw
    return bytes(blob)


class TestPeImportParser:
    """`_pe_imports` parsed from synthetic bytes, so every branch runs on every host."""

    def _write(self, tmp_path: Path, blob: bytes) -> Path:
        path = tmp_path / "x.dll"
        path.write_bytes(blob)
        return path

    def test_a_single_import_is_read(self, tmp_path):
        """The happy path: one descriptor naming one DLL."""
        assert verify._pe_imports(self._write(tmp_path, _pe())) == ["gdal.dll"]

    def test_several_imports_come_back_in_order(self, tmp_path):
        """The descriptor array is walked to its null terminator."""
        blob = _pe(
            descriptors=(0x1200, 0x1210),
            names={0x1200: b"a.dll", 0x1210: b"b.dll"},
        )

        assert verify._pe_imports(self._write(tmp_path, blob)) == ["a.dll", "b.dll"]

    def test_a_pe32_object_with_no_imports_is_empty(self, tmp_path):
        """PE32 (0x10B) shifts the data directories, and a zero import RVA means no imports."""
        blob = _pe(opt_magic=0x10B, import_rva=0)

        assert verify._pe_imports(self._write(tmp_path, blob)) == []

    def test_a_null_name_descriptor_ends_the_walk(self, tmp_path):
        """A descriptor that is not all-zero but names nothing (name RVA 0) still terminates.

        Test scenario:
            The common terminator is an all-zero descriptor, caught by the first guard. A
            descriptor carrying a stray non-zero field but a zero Name RVA must end the walk too,
            via the name-RVA check rather than the all-zero one.
        """
        blob = bytearray(
            _pe()
        )  # descriptor 0 names gdal.dll; descriptor 1 is the terminator
        term = _PE_SECT_RAW + 20
        struct.pack_into(
            "<I", blob, term + 0, 0x1234
        )  # a non-zero field, so not all-zero
        struct.pack_into("<I", blob, term + 12, 0)  # but a zero Name RVA -> terminator

        assert verify._pe_imports(self._write(tmp_path, bytes(blob))) == ["gdal.dll"]

    def test_a_non_pe_file_is_refused(self, tmp_path):
        """A file without the MZ magic is a diagnosis, not a traceback."""
        with pytest.raises(SystemExit, match="not a readable PE object"):
            verify._pe_imports(self._write(tmp_path, b"not a PE at all"))

    def test_a_missing_pe_signature_is_refused(self, tmp_path):
        """MZ alone is not enough; the PE signature must be present."""
        with pytest.raises(SystemExit, match="no PE signature"):
            verify._pe_imports(self._write(tmp_path, _pe(pe_sig=b"NOPE")))

    def test_an_unknown_optional_header_magic_is_refused(self, tmp_path):
        """Neither PE32 nor PE32+ -- the parser cannot place the data directories."""
        with pytest.raises(SystemExit, match="unknown optional header magic"):
            verify._pe_imports(self._write(tmp_path, _pe(opt_magic=0x9999)))

    def test_an_import_rva_outside_every_section_is_refused(self, tmp_path):
        """A directory RVA the section table cannot map is reported, not silently skipped."""
        with pytest.raises(SystemExit, match="not a readable PE object"):
            verify._pe_imports(self._write(tmp_path, _pe(import_rva=0x9999)))


class TestPeDelayImportParser:
    """`_pe_delay_imports` parsed from synthetic bytes (data directory 13), host-independent."""

    def _write(self, tmp_path: Path, blob: bytes) -> Path:
        path = tmp_path / "x.dll"
        path.write_bytes(blob)
        return path

    def test_a_single_delay_import_is_read(self, tmp_path):
        """One 32-byte delay descriptor naming one DLL, with no normal imports."""
        blob = _pe(
            import_rva=0,
            delay_rva=0x1000,
            delay_descriptors=(0x1200,),
            names={0x1200: b"gdal-2c0038e2.dll"},
        )

        assert verify._pe_delay_imports(self._write(tmp_path, blob)) == [
            "gdal-2c0038e2.dll"
        ]

    def test_several_delay_imports_are_read_in_order(self, tmp_path):
        """The 32-byte stride is honoured across multiple descriptors."""
        blob = _pe(
            import_rva=0,
            delay_rva=0x1000,
            delay_descriptors=(0x1200, 0x1240),
            names={0x1200: b"gdal.dll", 0x1240: b"arrow.dll"},
        )

        assert verify._pe_delay_imports(self._write(tmp_path, blob)) == [
            "gdal.dll",
            "arrow.dll",
        ]

    def test_no_delay_directory_reads_empty(self, tmp_path):
        """A zero delay-directory RVA (no /DELAYLOAD) is an empty list, not an error."""
        assert verify._pe_delay_imports(self._write(tmp_path, _pe(delay_rva=0))) == []

    def test_a_delay_rva_outside_every_section_is_refused(self, tmp_path):
        """A delay-directory RVA the section table cannot map is reported, not skipped."""
        with pytest.raises(SystemExit, match="not a readable PE object"):
            verify._pe_delay_imports(
                self._write(tmp_path, _pe(import_rva=0, delay_rva=0x9999))
            )

    def test_a_non_pe_object_is_refused(self, tmp_path):
        """The same magic guard as _pe_imports: a non-PE file is a diagnosis."""
        with pytest.raises(SystemExit, match="not a readable PE object"):
            verify._pe_delay_imports(self._write(tmp_path, _pe(dos=b"ZZ")))


class TestMachoDepsErrors:
    """`_macho_deps` must turn an otool failure into a diagnosis on any host.

    On macOS otool rejects a bogus path; off macOS otool is absent and the subprocess raises
    ``OSError``. Both land in the same guard, so this exercises it everywhere.
    """

    def test_an_unreadable_path_is_a_diagnosis(self, tmp_path):
        with pytest.raises(SystemExit, match="could not read the load commands"):
            verify._macho_deps(tmp_path / "does-not-exist.dylib")


class _FakeResponse:
    """A urlopen stand-in: readable like a response and usable as a context manager."""

    def __init__(self, data: bytes):
        self._data = data

    def read(self) -> bytes:
        return self._data

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *exc: object) -> bool:
        return False


class TestFetchCplConfig:
    """`fetch_cpl_config.py` resolves, downloads and extracts the header, all mocked.

    The script is pure stdlib over the network (conda-forge repodata + a package download); every
    test replaces ``urllib.request.urlopen`` so nothing leaves the machine.
    """

    _REPODATA = {
        "packages": {
            "libgdal-core-3.13.3-h0_0.tar.bz2": {
                "name": "libgdal-core",
                "version": "3.13.3",
                "build_number": 0,
            },
            "libgdal-core-3.13.3-h2_2.tar.bz2": {
                "name": "libgdal-core",
                "version": "3.13.3",
                "build_number": 2,
            },
            "gdal-3.13.3-h0_0.tar.bz2": {
                "name": "gdal",
                "version": "3.13.3",
                "build_number": 9,
            },
        },
        "packages.conda": {
            "libgdal-core-3.13.3-h1_1.conda": {
                "name": "libgdal-core",
                "version": "3.13.3",
                "build_number": 1,
            },
            "libgdal-core-3.12.0-h0_5.conda": {
                "name": "libgdal-core",
                "version": "3.12.0",
                "build_number": 5,
            },
        },
    }

    def _patch_urlopen(self, monkeypatch, payload=b"fake .conda payload"):
        """Route repodata reads to the fixture and any other URL to a package payload."""

        def _fake(url):
            if url.endswith("repodata.json"):
                return _FakeResponse(json.dumps(self._REPODATA).encode())
            return _FakeResponse(payload)

        monkeypatch.setattr(fetch_cpl.urllib.request, "urlopen", _fake)

    def test_resolve_picks_the_newest_matching_build(self, monkeypatch):
        """The highest build_number wins, across both packages and packages.conda, by version."""
        self._patch_urlopen(monkeypatch)

        url = fetch_cpl.resolve("3.13.3", "osx-arm64")

        assert url.endswith("osx-arm64/libgdal-core-3.13.3-h2_2.tar.bz2")

    def test_resolve_raises_when_no_build_matches(self, monkeypatch):
        """A version absent from the subdir is a diagnosis, not an empty pick."""
        self._patch_urlopen(monkeypatch)

        with pytest.raises(
            SystemExit, match="no libgdal-core 9.9.9 on conda-forge/win-64"
        ):
            fetch_cpl.resolve("9.9.9", "win-64")

    def test_load_extractor_exposes_extract(self):
        """The sibling module loads without a package context and offers `extract`."""
        assert hasattr(fetch_cpl._load_extractor(), "extract")

    def test_main_rejects_a_wrong_argument_count(self, capsys):
        """Too few arguments prints usage and exits 2 rather than tracing back."""
        assert fetch_cpl.main(["fetch_cpl_config.py"]) == 2
        assert "usage:" in capsys.readouterr().err

    def test_main_downloads_resolves_and_extracts(self, monkeypatch, tmp_path, capsys):
        """The happy path: resolve, download to a temp file, extract, then clean it up."""
        self._patch_urlopen(monkeypatch)
        seen = {}

        def _fake_extract(work, out):
            seen["work"] = Path(work)
            seen["out"] = Path(out)
            return Path(out) / "cpl_config.h"

        monkeypatch.setattr(
            fetch_cpl, "_load_extractor", lambda: SimpleNamespace(extract=_fake_extract)
        )

        code = fetch_cpl.main(
            ["fetch_cpl_config.py", "3.13.3", "osx-arm64", str(tmp_path)]
        )

        assert code == 0
        assert seen["work"] == tmp_path / "_libgdal_core.conda"
        assert seen["out"] == tmp_path
        assert not seen["work"].exists(), "the downloaded archive must be cleaned up"
        out = capsys.readouterr().out
        assert "resolved osx-arm64 libgdal-core" in out
        assert "extracted" in out


class TestSourceDownloadRetry:
    """Every GDAL/Arrow source download must survive a transient reset, not die on it.

    Issue #67: the macOS leg of a wheel build died on a single connection reset (curl exit 56)
    while pulling the GDAL tarball, before any compilation. A mid-transfer reset is retryable
    only by re-invoking curl -- plain `--retry` does not cover exit 56 on any curl version, and
    `--retry-all-errors` (curl 7.71.0+) is *absent* on the manylinux_2_28 curl (7.61.1) that
    `build.sh` runs under, so it is not an option there. All three scripts therefore share one
    version-independent retry loop (`curl_retry` / `Invoke-CurlRetry`) that re-runs curl on any
    failure. Running the scripts end to end needs a full `Bundle PyPI Wheels` run, so the retry
    loop and the Windows throw-before-tar behaviour are pinned here as static assertions, where
    reverting the fix fails the check.
    """

    _SCRIPTS = ("build.sh", "build-macos.sh", "build-windows.ps1")
    _BASH_SCRIPTS = ("build.sh", "build-macos.sh")

    @staticmethod
    def _text(script: str) -> str:
        """Return a build script's source text."""
        return (CI_DIR / script).read_text(encoding="utf-8")

    @pytest.mark.parametrize("script", _SCRIPTS)
    def test_no_bare_curl_invocation_remains(self, script):
        """No `curl -fsSL` / `curl.exe -fsSL` that skips the retry loop survives.

        Test scenario:
            After the fix every download goes through the retry wrapper, and the only literal
            curl call is inside it (`curl "${CURL_OPTS[@]}"` / `curl.exe @CurlOpts`), so `-fsSL`
            lives in the option array, never adjacent to `curl`. A reverted script restores a
            literal `curl -fsSL` download and trips this.
        """
        assert not re.search(r"curl(?:\.exe)?\s+-fsSL", self._text(script)), (
            f"{script} still issues a bare curl -fsSL that skips the retry loop"
        )

    @pytest.mark.parametrize("script", _SCRIPTS)
    def test_no_script_uses_retry_all_errors(self, script):
        """`--retry-all-errors` is curl 7.71.0+; manylinux_2_28's curl (7.61.1) rejects it.

        Test scenario:
            `build.sh` runs inside manylinux_2_28, whose curl is 7.61.1 -- it exits immediately
            with `option --retry-all-errors: is unknown`, failing the Linux wheel legs every
            time. The loop replaces the flag, so no *code* line may pass it (a comment may still
            explain why it is gone).
        """
        code = [
            line
            for line in self._text(script).splitlines()
            if not line.lstrip().startswith("#")
        ]
        assert not any("--retry-all-errors" in line for line in code), (
            f"{script} passes --retry-all-errors, which manylinux's curl 7.61.1 does not support"
        )

    @pytest.mark.parametrize("script", _BASH_SCRIPTS)
    def test_bash_scripts_define_and_use_a_retry_loop(self, script):
        """Each bash script defines `curl_retry` and routes its downloads through it."""
        text = self._text(script)
        assert "curl_retry() {" in text, f"{script} defines no curl_retry function"
        assert "sleep 5" in text, (
            f"{script}'s curl_retry does not back off between attempts"
        )
        assert "curl_retry -o" in text, (
            f"{script} does not call curl_retry for its downloads"
        )

    def test_the_windows_script_defines_and_uses_a_retry_loop(self):
        """build-windows.ps1 defines `Invoke-CurlRetry` and routes both downloads through it."""
        text = self._text("build-windows.ps1")
        assert "function Invoke-CurlRetry" in text, (
            "no Invoke-CurlRetry function defined"
        )
        assert "Start-Sleep" in text, (
            "Invoke-CurlRetry does not back off between attempts"
        )
        assert text.count("Invoke-CurlRetry -ErrorMessage") == 2, (
            "both Windows downloads must go through Invoke-CurlRetry"
        )

    def test_the_windows_loop_throws_rather_than_falling_through_to_tar(self):
        """A download whose every attempt fails must throw, never reach `tar`.

        Test scenario:
            `$ErrorActionPreference = "Stop"` does not stop on a native non-zero exit under
            Windows PowerShell 5.1 (what `powershell -File` runs), so the retry loop itself must
            `throw` once the budget is exhausted. Both downloads call it before their `tar -xzf`,
            so a failed download aborts the script instead of unpacking a file curl never wrote.
        """
        text = self._text("build-windows.ps1")
        assert "throw $ErrorMessage" in text, (
            "Invoke-CurlRetry must throw when every attempt fails, not return to tar"
        )
        assert "curl.exe" not in text.split("function Invoke-CurlRetry", 1)[0], (
            "a curl.exe call precedes the retry function, bypassing its throw-before-tar guard"
        )

    @pytest.mark.parametrize("script", _BASH_SCRIPTS)
    def test_retry_connrefused_is_dropped(self, script):
        """The loop retries every error, so the narrower `--retry-connrefused` is gone."""
        assert "--retry-connrefused" not in self._text(script), (
            f"{script} keeps the now-redundant --retry-connrefused"
        )

    @pytest.mark.parametrize("script", _SCRIPTS)
    def test_arrow_source_comes_from_the_apache_archive(self, script):
        """Every build fetches the Arrow source from archive.apache.org, which keeps old releases.

        Test scenario:
            downloads.apache.org serves only current releases, so the pinned ARROW_VERSION 404s once
            a newer Arrow ships (serapeum-org/pyramids-lazy#142). archive.apache.org/dist keeps every
            release and is byte-identical, so the pinned sha256 still applies. Pin the archive host and
            the absence of the downloads host so a revert fails here.
        """
        text = self._text(script)
        assert "https://archive.apache.org/dist/arrow/" in text, (
            f"{script} must fetch the Arrow source from archive.apache.org/dist"
        )
        assert "downloads.apache.org/arrow/" not in text, (
            f"{script} still uses downloads.apache.org, which 404s once the release is archived"
        )


class TestSourceFetchRetries:
    """`fetch_cpl_config.py` retries a transient conda-forge fetch rather than dying on one.

    Its repodata and package downloads go through the same plain mirrors as the tarballs, with no
    retry of their own; issue #67 gives them a bounded retry (`_fetch`) so one reset does not fail
    the build. `time.sleep` is patched out so the tests never actually wait.
    """

    def test_a_transient_error_is_retried_then_succeeds(self, monkeypatch):
        """Two failures then a success must return the payload, not propagate the first error."""
        monkeypatch.setattr(fetch_cpl.time, "sleep", lambda _s: None)
        calls = {"n": 0}

        def _flaky(url):
            calls["n"] += 1
            if calls["n"] < 3:
                raise urllib.error.URLError("connection reset by peer")
            return _FakeResponse(b"payload")

        monkeypatch.setattr(fetch_cpl.urllib.request, "urlopen", _flaky)

        assert fetch_cpl._fetch("https://example.invalid/repodata.json") == b"payload"
        assert calls["n"] == 3, "the fetch must retry both transient failures"

    def test_the_retry_budget_is_bounded_then_raises(self, monkeypatch):
        """`retries=2` means three attempts in all, then the last error propagates."""
        monkeypatch.setattr(fetch_cpl.time, "sleep", lambda _s: None)
        calls = {"n": 0}

        def _always_fail(url):
            calls["n"] += 1
            raise urllib.error.URLError("down")

        monkeypatch.setattr(fetch_cpl.urllib.request, "urlopen", _always_fail)

        with pytest.raises(urllib.error.URLError):
            fetch_cpl._fetch("https://example.invalid/x", retries=2, delay=0)
        assert calls["n"] == 3, "retries=2 must make exactly three attempts"

    def test_resolve_reads_repodata_through_the_retrying_fetch(self, monkeypatch):
        """`resolve` must route repodata through `_fetch`, inheriting the retry."""
        monkeypatch.setattr(fetch_cpl.time, "sleep", lambda _s: None)
        seen = {"n": 0}

        def _flaky(url):
            seen["n"] += 1
            if seen["n"] == 1:
                raise urllib.error.URLError("reset")
            return _FakeResponse(json.dumps(TestFetchCplConfig._REPODATA).encode())

        monkeypatch.setattr(fetch_cpl.urllib.request, "urlopen", _flaky)

        url = fetch_cpl.resolve("3.13.3", "osx-arm64")

        assert url.endswith("libgdal-core-3.13.3-h2_2.tar.bz2")
        assert seen["n"] == 2, "resolve must retry the transient repodata failure"


class TestHostResolvedLibgdal:
    """The plugin host-resolves libgdal per platform; the build config is pinned here (#97, #99, #100).

    macOS (#97) resolves via flat-namespace `-undefined dynamic_lookup`; Windows (#99) resolves
    via delay-load + a preload hook; Linux (#100) drops the plugin's libgdal `DT_NEEDED` and
    resolves from the host after pyramids-lazy promotes the resident libgdal `RTLD_GLOBAL` with
    core's `promote_gdal_symbols()` (serapeum-org/pyramids-core#1831). Building the plugin needs a
    full `Bundle PyPI Wheels` run, so the link configuration is pinned here as static assertions,
    where reverting a fix fails the check.
    """

    @staticmethod
    def _text(script: str) -> str:
        """Return a build script's source text."""
        return (CI_DIR / script).read_text(encoding="utf-8")

    def test_macos_links_with_flat_namespace_dynamic_lookup(self):
        """macOS resolves the GDAL symbols from the host via -undefined dynamic_lookup."""
        text = self._text("build-macos.sh")

        assert "-Wl,-undefined,dynamic_lookup" in text

    def test_macos_records_no_loader_path_hop_into_cores_dylibs(self):
        """The defect is gone: no install_name rewrite into core's private .dylibs."""
        text = self._text("build-macos.sh")

        assert "@loader_path/../../$CORE_REL_DIR" not in text
        assert 'install_name_tool -change "$CORE_INSTALL_NAME"' not in text
        assert "LIBGDAL_REF=" not in text

    def test_macos_gates_on_a_surviving_libgdal_load_command(self):
        """If dynamic_lookup fails to drop the dependency, the build must die, not ship it."""
        text = self._text("build-macos.sh")

        assert "otool -L" in text
        assert "still records a libgdal load command" in text

    def test_macos_links_gdal_as_a_header_only_interface(self):
        """GDAL::GDAL is injected header-only so the MODULE links no libgdal (the real fix).

        Test scenario:
            dynamic_lookup alone left the libgdal load command in place, because GdalDriverHelper
            links GDAL::GDAL's IMPORTED_LOCATION unconditionally. The build injects a header-only
            INTERFACE GDAL::GDAL before find_package so nothing is linked; pin both the wiring and
            the injected target so reverting either brings the hop back.
        """
        build = self._text("build-macos.sh")
        assert "CMAKE_PROJECT_ogr_Parquet_INCLUDE" in build
        assert "macos-host-gdal.cmake" in build

        inject = (CI_DIR / "macos-host-gdal.cmake").read_text(encoding="utf-8")
        assert "add_library(GDAL::GDAL INTERFACE IMPORTED" in inject

    def test_windows_delay_loads_gdal_and_compiles_the_preload_hook(self):
        """Windows host-resolves GDAL via /DELAYLOAD + a preload hook (#99).

        Test scenario:
            The build injects windows-delayload.cmake, which (deferred to when the ogr_Parquet
            target exists) adds the hook source, links delayimp.lib, and converts the GDAL import to
            a delay import. Pin the wiring + the hook's resolve-by-export so reverting any of it
            brings back the name-bound gdal-<hash>.dll that conda cannot satisfy.
        """
        build = self._text("build-windows.ps1")
        assert "CMAKE_PROJECT_ogr_Parquet_INCLUDE" in build
        assert "windows-delayload.cmake" in build

        inject = (CI_DIR / "windows-delayload.cmake").read_text(encoding="utf-8")
        assert "cmake_language(DEFER" in inject
        assert "/DELAYLOAD:" in inject
        assert "delayimp.lib" in inject

        hook = (CI_DIR / "windows-delayload-hook.c").read_text(encoding="utf-8")
        assert "__pfnDliNotifyHook2" in hook
        assert 'GetProcAddress(modules[i], "GDALAllRegister")' in hook

    def test_linux_drops_the_plugin_libgdal_link_for_host_resolution(self):
        """Linux host-resolves: the build strips the libgdal DT_NEEDED and sets no core rpath (#100).

        Test scenario:
            The old build linked core's auditwheel-mangled libgdal soname and pointed an RPATH into
            core's private pyramids_core.libs/, so the plugin could only load beside the one pip-wheel
            core it was built against. Pin the removal + the inverted gate so reverting either brings
            the name-bound soname (which conda cannot satisfy) back.
        """
        build = self._text("build.sh")
        assert 'patchelf --remove-needed "$CORE_SONAME"' in build
        # The plugin no longer reaches into core's private lib dir via an RPATH.
        assert "rpath_for_core_libs" not in build
        assert "CORE_RPATH" not in build
        # The step-6 gate is inverted: a surviving libgdal DT_NEEDED now fails the build.
        assert "*libgdal*) die" in build

        lib = self._text("lib.sh")
        assert "rpath_for_core_libs()" not in lib

    def test_ci_verifies_the_conda_layout_on_every_platform_and_gates_the_release(self):
        """The conda layout is checked on all three OSes, and all three gate the release.

        Test scenario:
            The pip-wheel verify-* jobs could never see these failures: macOS (#97), Windows (#99)
            and Linux (#100) each broke only where core comes from conda-forge. Dropping a leg, or
            taking one out of the release job's `needs`, would let that regress unseen.
        """
        workflow = (
            CI_DIR.parents[1] / ".github" / "workflows" / "bundle-pypi-wheels.yml"
        ).read_text(encoding="utf-8")

        assert "verify-conda-macos:" in workflow
        assert "verify-conda-windows:" in workflow
        assert "verify-conda-linux:" in workflow
        # pyramids-core is on conda-forge under the name `pyramids` (not its PyPI name); all three
        # conda legs pin `pyramids>=0.90.0` -- the floor carrying the companion-plugin-dir %PATH% fix
        # (#134 / core #1842) and promote_gdal_symbols for the Linux plugin (#100 / core #1873).
        assert 'conda-forge python=3.12 "pyramids>=0.90.0" geopandas' in workflow
        # All three conda legs are in the release job's needs list (they gate the publish).
        assert (
            "verify-conda-macos, verify-conda-windows, verify-conda-linux" in workflow
        )
        # On Linux an exported plugin directory is loaded during `import pyramids`, before
        # libgdal is promoted, and the import fails. This leg must go through the entry point.
        linux_leg = workflow.split("  verify-conda-linux:")[1].split(
            "  test-native-wheel:"
        )[0]
        assert "verify.py --via-entry-point" in linux_leg


class TestBundledArrowPrivateNames:
    """The bundled Arrow libraries must not keep pyarrow's own install name / soname (#137).

    pyarrow and the driver both ship `libarrow.2600` (and `libparquet`, `libarrow_acero`, ...); whichever
    loads first wins, so GDAL's resident copy breaks a later `import pyarrow`. On Linux and Windows the
    build gives them private `libpyramids_lazy_` / mangled names (#126, #138). macOS went further and
    ships NO bundled Arrow library at all: renaming could not stop the two copies sharing Arrow's weak
    `FileSystemFactoryRegistry` symbol, which dyld coalesces by symbol name whatever the file is called,
    so Arrow is linked statically into the module and every symbol but the driver entry point is hidden
    (#147). Both shapes run only in a full Bundle PyPI Wheels build, so they are pinned here as static
    assertions on the build scripts.
    """

    @staticmethod
    def _text(script: str) -> str:
        """Return a build script's source text."""
        return (CI_DIR / script).read_text(encoding="utf-8")

    def test_macos_links_arrow_statically_and_ships_no_arrow_dylib(self):
        """build-macos.sh builds Arrow static and no longer vendors or renames any Arrow dylib.

        Test scenario:
            A SHARED bundled libarrow exports Arrow's weak `FileSystemFactoryRegistry` symbol, which
            dyld coalesces with pyarrow's own copy process-wide -- the private `libpyramids_lazy_`
            name cannot prevent that (#147). Pin the static build, the static link, and the absence
            of the dylib-vendoring machinery the rename needed.
        """
        text = self._text("build-macos.sh")
        assert "-DARROW_BUILD_SHARED=OFF -DARROW_BUILD_STATIC=ON" in text, (
            "Arrow must be built static so its registry symbol is not in a shipped dylib"
        )
        assert "-DARROW_BUILD_SHARED=ON" not in text, (
            "a shared bundled Arrow puts the weak registry symbol back (#147)"
        )
        assert "-DARROW_USE_STATIC_LIBRARIES=ON" in text, (
            "GDAL's driver links Arrow::arrow_static only when this option is on"
        )
        assert 'install_name_tool -id "@rpath/$new"' not in text, (
            "there is no bundled dylib left to re-id"
        )
        assert "shared_arrow=(" in text and "Arrow built shared libraries" in text, (
            "the build must fail if Arrow produced dylibs despite the flags, rather than ship them"
        )

    def test_macos_exports_only_the_driver_entry_point_and_gates_both_halves(self):
        """The module exports only `_RegisterOGRParquet`, and nm gates prove it in the build.

        Test scenario:
            Hiding every other symbol is what keeps the statically linked Arrow registry out of the
            export trie, where dyld can no longer coalesce it (#147). The export list could also
            silently hide the entry point GDAL needs, so the build asserts both directions from the
            staged driver's own symbol table.
        """
        text = self._text("build-macos.sh")
        assert "-Wl,-exported_symbol,_RegisterOGRParquet" in text, (
            "every symbol but the driver entry point must be private-extern"
        )
        assert "nm -gU" in text, "the gates read the staged driver's exported symbols"
        # Match text that exists ONLY inside the gate. A bare "FileSystemFactoryRegistry" is also
        # in the step-4 comment and the success echo, so the whole gate could be deleted with this
        # test green.
        assert "staged-exports.txt" in text, (
            "the registry gate must capture the symbol table it greps"
        )
        assert "exports Arrow's FileSystemFactoryRegistry" in text, (
            "the build must fail if a staged object still exports the registry symbol (#147)"
        )
        assert '"$PKG_PLUGINS"/*.dylib' in text, (
            "the gate must cover every staged object: on 0.7.4/0.7.5 the symbol came from the "
            "bundled dylib, not from the module"
        )
        assert "*_RegisterOGRParquet*)" in text, (
            "the build must fail if the export list hid the entry point GDAL registers"
        )
        # Checked as a construct, not as a literal string anywhere in the file: a bare
        # `"| grep -q" not in text` is tripped by any comment that mentions the pipeline, and misses
        # `grep --quiet` / `grep -qm1`. Pin what matters -- no nm read is piped into a grep at all.
        piped = [
            line.strip()
            for line in text.splitlines()
            if "nm -gU" in line and "| grep" in line
        ]
        assert not piped, (
            "a match must not be able to read as no match under pipefail "
            f"(build.sh:413-418), but nm is piped into grep: {piped}"
        )

    def test_macos_prefetches_boost_with_retry_and_falls_back_quietly(self):
        """build-macos.sh pre-fetches Arrow's bundled Boost with curl_retry, and never dies doing it.

        Test scenario:
            Arrow resolves bundled Boost from a single github.com release asset with no mirror and
            no retry, so one dropped connection fails the whole macOS build -- it did on
            `macos arm64` in run 52538789819. The script pre-fetches it through the same
            `curl_retry` loop the Arrow and GDAL sources use, verifies the sha256 Arrow publishes
            beside the version, and passes the local file via `ARROW_BOOST_URL`. Every failure path
            must fall through to Arrow's own download rather than abort, which is why both
            `versions.txt` reads carry `|| true`: under `set -euo pipefail` a failing command
            substitution exits the script.
        """
        text = self._text("build-macos.sh")
        assert "ARROW_BOOST_URL" in text, (
            "Arrow's documented override is how the local file is used"
        )
        assert "curl_retry -o \"$boost_tar\"" in text, (
            "the pre-fetch must go through the retry loop, not a bare curl"
        )
        assert (
            "ARROW_BOOST_BUILD_SHA256_CHECKSUM" in text and "shasum -a 256 -c -" in text
        ), "the downloaded tarball must be checked against the sha256 Arrow publishes"
        block = text.split("boost_versions=")[1].split("mkdir -p \"$ARROW_SRC/build\"")[
            0
        ]
        assert "die " not in block, (
            "a failed pre-fetch must leave Arrow to download as before, never abort the build"
        )
        assert block.count("|| true") == 2, (
            "both versions.txt reads need `|| true`, or a moved file aborts under `set -e`"
        )

    def test_linux_renames_arrow_sos_to_private_sonames(self):
        """build.sh renames each staged Arrow .so to a libpyramids_lazy_ soname and rewrites DT_NEEDED.

        Test scenario:
            After staging the DT_NEEDED closure, the script renames the staged `libarrow*`/`libparquet*`
            files to `libpyramids_lazy_<soname>`, runs `patchelf --set-soname` on each, and
            `--replace-needed` on the plugin and every staged lib. libatomic (a system lib pyarrow does
            not ship) is left alone.
        """
        text = self._text("build.sh")
        assert "libpyramids_lazy_" in text, (
            "the staged Arrow libs must get private sonames"
        )
        assert "patchelf --set-soname" in text, "each renamed .so gets its soname set"
        assert "patchelf --replace-needed" in text, (
            "DT_NEEDED on the plugin + staged libs is rewritten"
        )
        assert 'for so in "$STAGE"/libarrow*.so* "$STAGE"/libparquet*.so*' in text

    def test_macos_and_linux_conda_legs_pin_pyarrow_to_the_plugin_arrow_major(self):
        """The macOS and Linux conda legs pin pyarrow to the plugin's Arrow MAJOR, read from the build.

        Test scenario:
            On Linux, `check_pyarrow_coexists` only sees the #137 clash when pyarrow's Arrow library
            name matches the bundled driver's, and that soname carries the Arrow major
            (libarrow.2600 vs libarrow.2700). An unpinned pyarrow drifts past the plugin's Arrow (26)
            to the newest major (27), so the oracle goes blind (#140). macOS links Arrow in statically
            (#147) and so has no such name to match, but keeps the pin for parity and determinism.
            Each leg must read ARROW_VERSION from its own build script and pin `pyarrow==<major>.*`,
            so the two cannot drift.
        """
        workflow = (
            CI_DIR.parents[1] / ".github" / "workflows" / "bundle-pypi-wheels.yml"
        ).read_text(encoding="utf-8")
        pinned = 'pip install "pyarrow==${arrow%%.*}.*" --only-binary=:all:'
        assert workflow.count(pinned) == 2, (
            "the macOS and Linux conda legs must pin pyarrow to the plugin's Arrow major"
        )
        # Each reads the major from its own build script, so changing ARROW_VERSION needs no second edit.
        assert "build-macos.sh)" in workflow, (
            "the macOS leg must read ARROW_VERSION from build-macos.sh"
        )
        assert (
            "s/^ARROW_VERSION=" in workflow
            and "ci/parquet-plugin/build.sh)" in workflow
        ), "the Linux leg must read ARROW_VERSION from build.sh"
        # Windows is unaffected (arrow.dll carries no version), so it keeps the plain install.
        assert workflow.count("pip install pyarrow --only-binary=:all:") == 1, (
            "only the Windows conda leg keeps the unpinned pyarrow install"
        )


class TestVerifyCli:
    """The verifier's own flow, with the runtime half stubbed.

    `check_driver` needs a real GDAL plus the compiled plugin, so it is exercised in CI rather
    than here; this pins that `main` runs both halves and reports success.
    """

    def test_main_runs_both_checks_and_reports(
        self, monkeypatch, tmp_path: Path, capsys
    ):
        """A green run must say so unambiguously — CI greps for it."""
        calls = []
        plugins = tmp_path / "gdalplugins"
        plugins.mkdir()
        monkeypatch.setattr(verify, "_plugin_dir", lambda: plugins)
        monkeypatch.setattr(
            verify, "check_link", lambda p: calls.append(("link", p)) or "so"
        )
        monkeypatch.setattr(
            verify, "check_driver", lambda p, e: calls.append(("driver", p, e))
        )
        # check_core_only_load spawns a real pyramids-only subprocess on Windows; stub it like
        # check_driver so this flow test does not need a built plugin.
        monkeypatch.setattr(verify, "check_core_only_load", lambda p: None)

        code = verify.main(["verify.py"])

        assert code == 0
        assert [c[0] for c in calls] == ["link", "driver"]
        assert calls[1][2] is False, "the env-var route is the default"
        assert "ALL CHECKS PASSED" in capsys.readouterr().out

    def test_the_entry_point_route_is_selectable(self, monkeypatch, tmp_path: Path):
        """`--via-entry-point` exercises core's seam once a release carries it."""
        seen = {}
        plugins = tmp_path / "gdalplugins"
        plugins.mkdir()
        monkeypatch.setattr(verify, "_plugin_dir", lambda: plugins)
        monkeypatch.setattr(verify, "check_link", lambda p: "so")
        monkeypatch.setattr(verify, "check_driver", lambda p, e: seen.update(via=e))
        monkeypatch.setattr(verify, "check_core_only_load", lambda p: None)

        verify.main(["verify.py", "--via-entry-point"])

        assert seen["via"] is True
