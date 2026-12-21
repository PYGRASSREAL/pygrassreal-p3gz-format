"""Reference zero-dependency packer, validator, and safe unpacker for .p3gz bundles."""

from __future__ import annotations

import hashlib
import io
import json
import stat
import sys
import zipfile
from pathlib import Path

MIMETYPE = "application/vnd.pygrassreal.p3gz+zip"
MIMETYPE_BYTES = MIMETYPE.encode("ascii")
P3Z_MIMETYPE = "application/vnd.pygrassreal.p3z+zip"
P3Z_MIMETYPE_BYTES = P3Z_MIMETYPE.encode("ascii")
ZIP_LOCAL_MAGIC = b"PK\x03\x04"

SPECIAL_ROOT_FILES = {"mimetype", "index.p3g", "manifest.json"}
P3Z_SPECIAL_ROOT_FILES = {"mimetype", "manifest.json"}
P3Z_CATEGORY_EXTS: dict[str, set[str]] = {
    "images": {".qoi", ".png", ".jpg", ".jpeg", ".webp"},
    "video": {".mp4", ".webm"},
    "audio": {".ogg", ".opus", ".mp3", ".wav", ".m4a"},
    "text": {".txt"},
}
ALLOWED_EXTS = {
    ".p3g",
    ".p3z",
    ".py3s",
    ".py4s",
    ".spz",
    ".splat",
    ".qoi",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".txt",
    ".mp4",
    ".webm",
    ".ogg",
    ".opus",
    ".mp3",
    ".wav",
    ".m4a",
}
PRECOMPRESSED_EXTS = {
    ".p3z",
    ".py3s",
    ".py4s",
    ".spz",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".mp4",
    ".webm",
    ".ogg",
    ".opus",
    ".mp3",
    ".m4a",
}

MAX_ENTRIES = 2500
MAX_ARCHIVE_BYTES = 256 * 1024 * 1024
MAX_UNCOMPRESSED_TOTAL_BYTES = 512 * 1024 * 1024
MAX_SINGLE_ENTRY_BYTES = 192 * 1024 * 1024
MAX_INDEX_P3G_BYTES = 64 * 1024
MAX_MANIFEST_JSON_BYTES = 64 * 1024
MAX_TEXT_ENTRY_BYTES = 2 * 1024 * 1024
MAX_COMPRESSION_RATIO = 100.0
RATIO_CHECK_MIN_BYTES = 1 * 1024 * 1024

FORBIDDEN_BINARY_MAGICS = (b"P3G1", b"PY3S", b"PY4S")
ALLOWED_METHODS = {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
CHUNK_SIZE = 64 * 1024


class P3gzError(ValueError):
    """Raised when a .p3gz bundle or input violates specification rules."""


def _validate_path_segments(name: str, context: str = "") -> list[str]:
    prefix = f"{context}: " if context else ""
    if not name:
        raise P3gzError(f"{prefix}Empty entry path")
    if name.startswith("/") or "\\" in name or ":" in name:
        raise P3gzError(f"{prefix}Unsafe entry path: {name!r}")
    for ch in name:
        code = ord(ch)
        if code < 0x20 or code == 0x7F:
            raise P3gzError(f"{prefix}Control character in entry path: {name!r}")
    if name.endswith("/"):
        raise P3gzError(f"{prefix}Directory entry not allowed: {name!r}")

    parts = name.split("/")
    for seg in parts:
        if seg in ("", ".", ".."):
            raise P3gzError(f"{prefix}Invalid path segment in entry: {name!r}")
    return parts


def validate_entry_path(name: str) -> None:
    """Validate an archive entry path against Zip-Slip, control chars, and extension rules."""
    parts = _validate_path_segments(name)

    if name in SPECIAL_ROOT_FILES:
        return
    if parts[-1] in ("mimetype", "manifest.json"):
        raise P3gzError(f"Reserved filename outside root: {name!r}")

    ext = Path(parts[-1]).suffix.lower()
    if ext not in ALLOWED_EXTS:
        raise P3gzError(f"Disallowed file extension in entry: {name!r}")


def _validate_p3z_entry_path(name: str, label: str) -> str:
    """Validate an entry path inside an embedded .p3z passive media pack (depth-1 only)."""
    parts = _validate_path_segments(name, context=label)

    if len(parts) == 1:
        if name in P3Z_SPECIAL_ROOT_FILES:
            return "root"
        raise P3gzError(f"{label}: Disallowed root file inside .p3z: {name!r}")

    category = parts[0]
    if category not in P3Z_CATEGORY_EXTS:
        raise P3gzError(f"{label}: Disallowed top-level directory {category!r} inside .p3z: {name!r}")
    if parts[-1] in P3Z_SPECIAL_ROOT_FILES:
        raise P3gzError(f"{label}: Reserved filename outside root inside .p3z: {name!r}")

    ext = Path(parts[-1]).suffix.lower()
    if ext not in P3Z_CATEGORY_EXTS[category]:
        raise P3gzError(f"{label}: Disallowed extension {ext!r} in {category!r}/ inside .p3z: {name!r}")
    return category


def _is_valid_sha256_hex(val: object) -> bool:
    if not isinstance(val, str) or len(val) != 64:
        return False
    return all(c in "0123456789abcdef" for c in val)


def _validate_p3z_manifest(data: bytes, label: str) -> dict:
    parsed = _validate_manifest_json(data, label=f"{label}:manifest.json")
    if parsed.get("format") != "p3z":
        raise P3gzError(f"{label}: manifest.json 'format' must be 'p3z'")
    if parsed.get("version") != "1.0":
        raise P3gzError(f"{label}: manifest.json 'version' must be '1.0'")
    if parsed.get("mediaType") != P3Z_MIMETYPE:
        raise P3gzError(f"{label}: manifest.json 'mediaType' must be {P3Z_MIMETYPE!r}")
    files = parsed.get("files")
    if not isinstance(files, list):
        raise P3gzError(f"{label}: manifest.json 'files' must be a list")

    seen_paths: set[str] = set()
    for item in files:
        if not isinstance(item, dict):
            raise P3gzError(f"{label}: manifest.json 'files' items must be objects")
        p = item.get("path")
        cat = item.get("category")
        size = item.get("bytes")
        digest = item.get("sha256")
        if not isinstance(p, str):
            raise P3gzError(f"{label}: manifest.json file entry missing string 'path'")
        expected_cat = _validate_p3z_entry_path(p, label)
        if expected_cat == "root" or cat != expected_cat:
            raise P3gzError(f"{label}: manifest.json category mismatch for {p!r}")
        if p in seen_paths:
            raise P3gzError(f"{label}: Duplicate path in manifest.json: {p!r}")
        seen_paths.add(p)
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            raise P3gzError(f"{label}: manifest.json invalid 'bytes' for {p!r}")
        if not _is_valid_sha256_hex(digest):
            raise P3gzError(f"{label}: manifest.json invalid 'sha256' for {p!r}")
    return parsed


def _check_utf8_no_control(data: bytes, label: str) -> None:
    try:
        text = data.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise P3gzError(f"{label} is not valid UTF-8") from exc
    for ch in text:
        code = ord(ch)
        if code == 0x7F or (code < 0x20 and ch not in ("\t", "\n", "\r")):
            raise P3gzError(f"{label} contains forbidden control character 0x{code:02X}")


def validate_p3g_text(data: bytes, label: str = "index.p3g") -> None:
    """Validate a UTF-8 plain-text .p3g script."""
    if len(data) == 0:
        raise P3gzError(f"{label} is empty")
    if len(data) > MAX_INDEX_P3G_BYTES:
        raise P3gzError(f"{label} exceeds {MAX_INDEX_P3G_BYTES} bytes")
    if len(data) >= 4 and data[:4] in FORBIDDEN_BINARY_MAGICS:
        raise P3gzError(f"{label} must be plain text, not binary header {data[:4]!r}")
    _check_utf8_no_control(data, label)


def validate_plain_text(data: bytes, label: str) -> None:
    """Validate a UTF-8 plain-text (.txt) passive asset."""
    if len(data) > MAX_TEXT_ENTRY_BYTES:
        raise P3gzError(f"{label} exceeds {MAX_TEXT_ENTRY_BYTES} bytes")
    _check_utf8_no_control(data, label)


def _validate_manifest_json(data: bytes, label: str = "manifest.json") -> dict:
    if len(data) > MAX_MANIFEST_JSON_BYTES:
        raise P3gzError(f"{label} exceeds {MAX_MANIFEST_JSON_BYTES} bytes")
    try:
        parsed = json.loads(data.decode("utf-8", errors="strict"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise P3gzError(f"{label} is not valid UTF-8 JSON") from exc
    if not isinstance(parsed, dict):
        raise P3gzError(f"{label} root must be a JSON object")
    return parsed


def validate_embedded_p3z_bytes(
    data: bytes,
    label: str,
    *,
    remaining_entries: int,
    remaining_bytes: int,
) -> tuple[int, int]:
    """Recursively validate an embedded .p3z pack (depth-1 only, SHA-256 verified).

    Returns (entry_count, uncompressed_bytes) consumed by the embedded .p3z archive.
    """
    min_size = 30 + len("mimetype") + len(P3Z_MIMETYPE_BYTES)
    if len(data) < min_size:
        raise P3gzError(f"{label}: Embedded .p3z is too small")
    if data[:4] != ZIP_LOCAL_MAGIC:
        raise P3gzError(f"{label}: Embedded .p3z missing PKZIP local header magic at offset 0")
    extra_len = int.from_bytes(data[28:30], "little")
    if extra_len != 0:
        raise P3gzError(f"{label}: Embedded .p3z Entry 0 'mimetype' must not contain extra fields")
    if data[30:38] != b"mimetype" or data[38 : 38 + len(P3Z_MIMETYPE_BYTES)] != P3Z_MIMETYPE_BYTES:
        raise P3gzError(
            f"{label}: Embedded .p3z Entry 0 must be uncompressed 'mimetype' with exact {P3Z_MIMETYPE} bytes"
        )

    try:
        zf = zipfile.ZipFile(io.BytesIO(data), mode="r")
    except zipfile.BadZipFile as exc:
        raise P3gzError(f"{label}: Corrupt or invalid embedded .p3z archive") from exc

    with zf:
        infos = zf.infolist()
        if not infos:
            raise P3gzError(f"{label}: Embedded .p3z archive is empty")
        if len(infos) > remaining_entries:
            raise P3gzError(f"{label}: Cumulative archive entry count exceeds {MAX_ENTRIES}")

        first = infos[0]
        if first.filename != "mimetype" or first.compress_type != zipfile.ZIP_STORED:
            raise P3gzError(f"{label}: Embedded .p3z Entry 0 must be STORED 'mimetype'")

        seen: set[str] = set()
        nested_uncompressed = 0
        manifest: dict | None = None
        actual_media: dict[str, tuple[str, int, str]] = {}

        for info in infos:
            name = info.filename
            if name in seen:
                raise P3gzError(f"{label}: Duplicate entry inside .p3z: {name!r}")
            seen.add(name)

            category = _validate_p3z_entry_path(name, label)

            if info.flag_bits & 0x1:
                raise P3gzError(f"{label}: Encrypted entry not allowed inside .p3z: {name!r}")
            if info.compress_type not in ALLOWED_METHODS:
                raise P3gzError(
                    f"{label}: Unsupported compression method {info.compress_type} inside .p3z for {name!r}"
                )
            mode = (info.external_attr >> 16) & 0o170000
            if mode == stat.S_IFLNK:
                raise P3gzError(f"{label}: Symlink entry not allowed inside .p3z: {name!r}")
            if info.file_size > MAX_SINGLE_ENTRY_BYTES:
                raise P3gzError(f"{label}: Entry exceeds max single-entry size inside .p3z: {name!r}")

            read_total = 0
            hasher = hashlib.sha256()
            keep_bytes = name in P3Z_SPECIAL_ROOT_FILES or category == "text"
            chunks: list[bytes] = []

            with zf.open(info, "r") as stream:
                while True:
                    chunk = stream.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    read_total += len(chunk)
                    nested_uncompressed += len(chunk)
                    if read_total > MAX_SINGLE_ENTRY_BYTES:
                        raise P3gzError(f"{label}: Actual entry size exceeds limit inside .p3z: {name!r}")
                    if nested_uncompressed > remaining_bytes:
                        raise P3gzError(f"{label}: Cumulative uncompressed size exceeds {MAX_UNCOMPRESSED_TOTAL_BYTES} bytes")
                    if category == "text" and read_total > MAX_TEXT_ENTRY_BYTES:
                        raise P3gzError(f"{label}: Text entry exceeds {MAX_TEXT_ENTRY_BYTES} bytes inside .p3z: {name!r}")
                    hasher.update(chunk)
                    if keep_bytes:
                        chunks.append(chunk)

            if read_total > RATIO_CHECK_MIN_BYTES:
                if info.compress_size == 0 or (read_total / info.compress_size) > MAX_COMPRESSION_RATIO:
                    raise P3gzError(
                        f"{label}: Compression ratio exceeds {MAX_COMPRESSION_RATIO}:1 inside .p3z for {name!r}"
                    )

            payload = b"".join(chunks) if keep_bytes else b""
            if name == "mimetype":
                if payload != P3Z_MIMETYPE_BYTES:
                    raise P3gzError(f"{label}: Invalid 'mimetype' content inside .p3z")
            elif name == "manifest.json":
                manifest = _validate_p3z_manifest(payload, label)
            else:
                if category == "text":
                    validate_plain_text(payload, f"{label}:{name}")
                actual_media[name] = (category, read_total, hasher.hexdigest())

        if manifest is None:
            raise P3gzError(f"{label}: Embedded .p3z is missing required root 'manifest.json'")

        manifest_map = {
            item["path"]: (item["category"], item["bytes"], item["sha256"])
            for item in manifest["files"]
        }
        if set(manifest_map.keys()) != set(actual_media.keys()):
            missing = sorted(set(manifest_map.keys()) - set(actual_media.keys()))
            extra = sorted(set(actual_media.keys()) - set(manifest_map.keys()))
            raise P3gzError(f"{label}: Embedded .p3z manifest mismatch (missing={missing}, unlisted={extra})")

        for rel_path, expected in manifest_map.items():
            actual = actual_media[rel_path]
            if actual != expected:
                raise P3gzError(
                    f"{label}: Integrity check failed for {rel_path!r} inside .p3z: expected {expected}, got {actual}"
                )

        return (len(infos), nested_uncompressed)


def _make_zip_info(arcname: str, compress_type: int) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(filename=arcname, date_time=(2026, 1, 1, 0, 0, 0))
    info.compress_type = compress_type
    info.extra = b""
    info.create_system = 3  # POSIX
    info.external_attr = 0o100644 << 16
    return info


def pack_p3gz(source_dir: Path, output_path: Path) -> dict:
    """Pack a validated source directory containing index.p3g into a .p3gz archive."""
    src = source_dir.resolve()
    if not src.is_dir():
        raise P3gzError(f"Source directory does not exist: {src}")

    index_path = src / "index.p3g"
    if not index_path.is_file():
        raise P3gzError("Source directory must contain root 'index.p3g'")

    entries: list[tuple[str, Path]] = []
    for path in sorted(src.rglob("*")):
        if path.is_symlink():
            raise P3gzError(f"Symlink not allowed in source directory: {path}")
        if not path.is_file():
            continue
        rel = path.relative_to(src).as_posix()
        if rel == "mimetype":
            continue
        validate_entry_path(rel)
        entries.append((rel, path))

    if len(entries) + 1 > MAX_ENTRIES:
        raise P3gzError(f"Too many entries (max {MAX_ENTRIES})")

    index_bytes = index_path.read_bytes()
    validate_p3g_text(index_bytes, "index.p3g")

    manifest_path = src / "manifest.json"
    if manifest_path.is_file():
        _validate_manifest_json(manifest_path.read_bytes())

    ordered: list[tuple[str, Path]] = []
    for rel, path in entries:
        if rel == "index.p3g":
            ordered.insert(0, (rel, path))
        else:
            ordered.append((rel, path))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_path, mode="w", allowZip64=True) as zf:
        zf.writestr(_make_zip_info("mimetype", zipfile.ZIP_STORED), MIMETYPE_BYTES)
        for rel, path in ordered:
            data = path.read_bytes()
            lower_rel = rel.lower()
            if lower_rel.endswith(".p3g") and rel != "index.p3g":
                validate_p3g_text(data, rel)
            elif lower_rel.endswith(".txt"):
                validate_plain_text(data, rel)
            elif lower_rel.endswith(".p3z"):
                validate_embedded_p3z_bytes(
                    data,
                    rel,
                    remaining_entries=MAX_ENTRIES,
                    remaining_bytes=MAX_UNCOMPRESSED_TOTAL_BYTES,
                )
            ext = path.suffix.lower()
            method = zipfile.ZIP_STORED if ext in PRECOMPRESSED_EXTS else zipfile.ZIP_DEFLATED
            zf.writestr(_make_zip_info(rel, method), data)

    return validate_p3gz(output_path)


def validate_p3gz(archive_path: Path) -> dict:
    """Strictly validate a .p3gz archive against layout, magic, and anti-zip-bomb rules."""
    path = Path(archive_path)
    if not path.is_file():
        raise P3gzError(f"Archive not found: {path}")

    archive_size = path.stat().st_size
    if archive_size > MAX_ARCHIVE_BYTES:
        raise P3gzError(f"Archive exceeds {MAX_ARCHIVE_BYTES} bytes")
    if archive_size < 30 + len("mimetype") + len(MIMETYPE_BYTES):
        raise P3gzError("Archive is too small to be a valid .p3gz bundle")

    with path.open("rb") as raw_f:
        header = raw_f.read(30 + len("mimetype") + len(MIMETYPE_BYTES))
    if header[:4] != ZIP_LOCAL_MAGIC:
        raise P3gzError("Missing PKZIP local header magic at offset 0")
    extra_len = int.from_bytes(header[28:30], "little")
    if extra_len != 0:
        raise P3gzError("Entry 0 'mimetype' must not contain extra fields")
    if header[30:38] != b"mimetype" or header[38 : 38 + len(MIMETYPE_BYTES)] != MIMETYPE_BYTES:
        raise P3gzError("Entry 0 must be uncompressed 'mimetype' with exact application/vnd.pygrassreal.p3gz+zip bytes")

    try:
        zf = zipfile.ZipFile(path, mode="r")
    except zipfile.BadZipFile as exc:
        raise P3gzError("Corrupt or invalid ZIP archive") from exc

    with zf:
        infos = zf.infolist()
        if not infos:
            raise P3gzError("Archive is empty")
        if len(infos) > MAX_ENTRIES:
            raise P3gzError(f"Archive exceeds max entry count ({MAX_ENTRIES})")

        first = infos[0]
        if first.filename != "mimetype" or first.compress_type != zipfile.ZIP_STORED:
            raise P3gzError("Entry 0 must be STORED 'mimetype'")

        seen: set[str] = set()
        total_entries = len(infos)
        total_uncompressed = 0
        has_index = False
        manifest: dict | None = None

        for info in infos:
            name = info.filename
            if name in seen:
                raise P3gzError(f"Duplicate entry in archive: {name!r}")
            seen.add(name)

            validate_entry_path(name)

            if info.flag_bits & 0x1:
                raise P3gzError(f"Encrypted entry not allowed: {name!r}")
            if info.compress_type not in ALLOWED_METHODS:
                raise P3gzError(f"Unsupported compression method {info.compress_type} for {name!r}")
            mode = (info.external_attr >> 16) & 0o170000
            if mode == stat.S_IFLNK:
                raise P3gzError(f"Symlink entry not allowed: {name!r}")
            if info.file_size > MAX_SINGLE_ENTRY_BYTES:
                raise P3gzError(f"Entry exceeds max single-entry size: {name!r}")

            lower_name = name.lower()
            is_txt = lower_name.endswith(".txt")
            is_p3z = lower_name.endswith(".p3z")
            if is_p3z and info.compress_type != zipfile.ZIP_STORED:
                raise P3gzError(f"Embedded .p3z must use STORED (0) compression: {name!r}")

            read_total = 0
            chunks: list[bytes] = []
            keep_bytes = name in SPECIAL_ROOT_FILES or lower_name.endswith(".p3g") or is_txt or is_p3z
            with zf.open(info, "r") as stream:
                while True:
                    chunk = stream.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    read_total += len(chunk)
                    total_uncompressed += len(chunk)
                    if read_total > MAX_SINGLE_ENTRY_BYTES:
                        raise P3gzError(f"Actual entry size exceeds limit: {name!r}")
                    if total_uncompressed > MAX_UNCOMPRESSED_TOTAL_BYTES:
                        raise P3gzError("Total uncompressed size exceeds limit")
                    if is_txt and read_total > MAX_TEXT_ENTRY_BYTES:
                        raise P3gzError(f"Text entry exceeds {MAX_TEXT_ENTRY_BYTES} bytes: {name!r}")
                    if keep_bytes:
                        chunks.append(chunk)

            if read_total > RATIO_CHECK_MIN_BYTES:
                if info.compress_size == 0 or (read_total / info.compress_size) > MAX_COMPRESSION_RATIO:
                    raise P3gzError(f"Compression ratio exceeds {MAX_COMPRESSION_RATIO}:1 for {name!r}")

            payload = b"".join(chunks) if keep_bytes else b""
            if name == "mimetype":
                if payload != MIMETYPE_BYTES:
                    raise P3gzError("Invalid 'mimetype' content")
            elif name == "index.p3g":
                validate_p3g_text(payload, "index.p3g")
                has_index = True
            elif name == "manifest.json":
                manifest = _validate_manifest_json(payload)
            elif lower_name.endswith(".p3g"):
                validate_p3g_text(payload, name)
            elif is_txt:
                validate_plain_text(payload, name)
            elif is_p3z:
                nested_entries, nested_uncompressed = validate_embedded_p3z_bytes(
                    payload,
                    name,
                    remaining_entries=MAX_ENTRIES - total_entries,
                    remaining_bytes=MAX_UNCOMPRESSED_TOTAL_BYTES - total_uncompressed,
                )
                total_entries += nested_entries
                total_uncompressed += nested_uncompressed

        if not has_index:
            raise P3gzError("Archive is missing required root 'index.p3g'")

        return {
            "mimetype": MIMETYPE,
            "entry_count": len(infos),
            "total_entry_count": total_entries,
            "archive_bytes": archive_size,
            "uncompressed_bytes": total_uncompressed,
            "manifest": manifest,
        }


def unpack_p3gz(archive_path: Path, dest_dir: Path) -> dict:
    """Validate and safely extract a .p3gz archive into dest_dir."""
    summary = validate_p3gz(archive_path)
    dest_root = dest_dir.resolve()
    dest_root.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(archive_path, mode="r") as zf:
        for info in zf.infolist():
            target = (dest_root / info.filename).resolve()
            if not target.is_relative_to(dest_root):
                raise P3gzError(f"Refusing to extract outside destination: {info.filename!r}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, target.open("wb") as dst:
                while True:
                    chunk = src.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    dst.write(chunk)
    return summary


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) < 2:
        print("Usage: p3gz_tool.py <pack <src_dir> <out.p3gz> | validate <file.p3gz> | unpack <file.p3gz> <dest_dir>>")
        return 2
    cmd = args[0]
    try:
        if cmd == "pack" and len(args) == 3:
            res = pack_p3gz(Path(args[1]), Path(args[2]))
            print(json.dumps({"ok": True, "action": "pack", **res}, indent=2))
            return 0
        if cmd == "validate" and len(args) == 2:
            res = validate_p3gz(Path(args[1]))
            print(json.dumps({"ok": True, "action": "validate", **res}, indent=2))
            return 0
        if cmd == "unpack" and len(args) == 3:
            res = unpack_p3gz(Path(args[1]), Path(args[2]))
            print(json.dumps({"ok": True, "action": "unpack", **res}, indent=2))
            return 0
        raise P3gzError(f"Invalid arguments for command {cmd!r}")
    except P3gzError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
