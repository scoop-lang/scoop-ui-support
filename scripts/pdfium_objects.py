"""Validate relocatable members, independently of the host's object format."""

import struct


def objects(data):
    """Read System V, COFF and BSD ar files, excluding the archive indexes."""
    if data[:8] != b"!<arch>\n":
        raise ValueError("Expected a regular static archive")
    pos = 8
    while pos < len(data):
        header = data[pos : pos + 60]
        if header[58:] != b"`\n":
            raise ValueError("Invalid archive member header")
        size = int(header[48:58])
        pos += 60
        if size < 0 or size > len(data) - pos:
            raise ValueError("Invalid archive member size")
        body = data[pos : pos + size]
        pos += size + (size & 1)
        name = header[:16].rstrip()
        if name.startswith(b"#1/"):
            length = int(name[3:])
            if not 0 <= length <= size:
                raise ValueError("Invalid BSD extended filename")
            name, body = body[:length].rstrip(b"\0"), body[length:]
        if name not in (b"/", b"//", b"/SYM64/", b"/<ECSYMBOLS>/") and not name.startswith(
            b"__.SYMDEF"
        ):
            yield body
    if pos != len(data):
        raise ValueError("Missing archive alignment byte")


def apple(obj, target):
    magic, cpu, _, kind, commands, size = struct.unpack_from("<6I", obj)
    if (magic, cpu, kind) != (0xFEEDFACF, 0x100000C if target.arch == "aarch64" else 0x1000007, 1):
        return False
    platform = 1 if target.os == "darwin" else (7 if target.variant == "simulator" else 2)
    pos = 32
    for _ in range(commands):
        if pos + 8 > len(obj):
            return False
        cmd, length = struct.unpack_from("<II", obj, pos)
        if length < 8 or pos + length > min(32 + size, len(obj)):
            return False
        if cmd == 0x32 and length >= 24:  # LC_BUILD_VERSION
            return struct.unpack_from("<I", obj, pos + 8)[0] == platform
        pos += length
    return False


def matches(obj, target):
    if len(obj) < 20:
        return False
    if target.os in ("linux", "hmos", "android"):
        # 64-bit little endian ELF, ET_REL, EM_AARCH64 or EM_X86_64.
        return obj[:6] == b"\x7fELF\x02\x01" and struct.unpack_from("<HH", obj, 16) == (
            1,
            183 if target.arch == "aarch64" else 62,
        )
    if target.os == "windows":
        # An import object shares the first four bytes with bigobj but
        # does not have the bigobj class identifier and section table.
        if obj.startswith(b"\x00\x00\xff\xff"):
            return (
                len(obj) >= 56
                and obj[6:8] == b"\x64\x86"
                and obj[12:28] == bytes.fromhex("c7a1bad1eebaa94baf20faf66aa4dcb8")
            )
        machine, sections = struct.unpack_from("<HH", obj)
        return machine == 0x8664 and sections > 0 and len(obj) >= 20 + 40 * sections
    if target.os == "wasm":
        return obj.startswith(b"\x00asm\x01\x00\x00\x00") and b"\x07linking" in obj
    return len(obj) >= 32 and apple(obj, target)


def validate_library(data, target):
    count = 0
    for count, obj in enumerate(objects(data), start=1):
        if not matches(obj, target):
            raise ValueError(
                f"Object {count} format, architecture or platform mismatch for {target}"
            )
    if count == 0:
        raise ValueError("Empty static archive")
    for symbol in (
        b"FPDF_LoadMemDocument64",
        b"FPDFText_LoadPage",
        b"FPDF_RenderPageBitmapWithMatrix",
        b"scoop_pdfium_import_pages",
        b"scoop_pdfium_prepare_page_change",
        b"scoop_pdfium_visit_signatures",
        b"scoop_pdfium_add_signature",
    ):
        if symbol not in data:
            raise ValueError(f"Missing SDK symbol: {symbol.decode()}")


# COFF emits both ordinary functions and coalescible inline functions as T
# in llvm-nm. Follow the section definition auxiliary record, as Scoop does
# in compiler/linker/src/native_object/coff.rs. NODUPLICATES remains strong.
def coff_definitions(data):
    for obj in objects(data):
        big = obj.startswith(b"\0\0\xff\xff")
        if big:
            sections, offset, count = struct.unpack_from("<III", obj, 44)
            record = struct.Struct("<8sIiHBB")
        else:
            sections, _, offset, count = struct.unpack_from("<HIII", obj, 2)
            record = struct.Struct("<8sIhHBB")
        end = offset + count * record.size
        if end > len(obj):
            raise ValueError("Truncated COFF symbol table")
        index = 0
        mergeable, owners, definitions = set(), {}, []
        while index < count:
            pos = offset + index * record.size
            name, value, section, kind, storage, aux = record.unpack_from(obj, pos)
            index += 1 + aux
            if index > count or section > sections:
                raise ValueError("Invalid COFF symbol or section")
            if storage == 3 and section > 0 and not value and not kind and aux == 1:
                # IMAGE_SYM_CLASS_STATIC, section definition.
                low, selection, high = struct.unpack_from("<HBxH", obj, pos + record.size + 12)
                if selection == 5:  # IMAGE_COMDAT_SELECT_ASSOCIATIVE
                    owners[section] = low | (high << 16 if big else 0)
                elif selection in (2, 3, 4, 6, 7):
                    mergeable.add(section)
            elif storage == 2 and section:  # IMAGE_SYM_CLASS_EXTERNAL, defined
                definitions.append((section, name))
        for section, name in definitions:
            visited = set()
            while section in owners:
                if section in visited:
                    raise ValueError("Circular COFF associative COMDAT")
                visited.add(section)
                section = owners[section]
            if section in mergeable:
                continue
            if name.startswith(b"\0\0\0\0"):
                start = end + int.from_bytes(name[4:], "little")
                name = obj[start : obj.index(b"\0", start)]
            yield name.rstrip(b"\0").decode("utf-8")
