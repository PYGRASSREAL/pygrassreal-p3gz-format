"""Unit tests for the .p3gz reference packer, validator, and safe unpacker."""

from __future__ import annotations

import hashlib
import io
import json
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path

from p3gz_tool import (
    MIMETYPE_BYTES,
    P3Z_MIMETYPE,
    P3Z_MIMETYPE_BYTES,
    P3gzError,
    pack_p3gz,
    unpack_p3gz,
    validate_p3gz,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
DEMO_SITE = REPO_ROOT / "examples" / "demo_site"


def _write_raw_zip(
    path: Path,
    entries: list[tuple[str, bytes, int, int, int]],
) -> None:
    """Write entries as (name, data, compress_type, flag_bits, external_attr)."""
    with zipfile.ZipFile(path, mode="w") as zf:
        for name, data, method, flags, ext_attr in entries:
            info = zipfile.ZipInfo(filename=name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = method
            info.extra = b""
            info.flag_bits = flags
            info.create_system = 3
            info.external_attr = ext_attr
            zf.writestr(info, data)


def _build_p3z_bytes(
    media_files: list[tuple[str, str, bytes]],
    *,
    tamper_sha256: bool = False,
) -> bytes:
    """Build an in-memory .p3z passive media pack as (path, category, data)."""
    buf = io.BytesIO()
    manifest_entries = []
    for rel_path, category, data in media_files:
        digest = hashlib.sha256(data).hexdigest()
        if tamper_sha256:
            digest = ("0" if digest[0] != "0" else "1") + digest[1:]
        manifest_entries.append(
            {
                "path": rel_path,
                "category": category,
                "bytes": len(data),
                "sha256": digest,
            }
        )
    manifest_bytes = json.dumps(
        {
            "format": "p3z",
            "version": "1.0",
            "mediaType": P3Z_MIMETYPE,
            "files": manifest_entries,
        },
        indent=2,
    ).encode("utf-8")

    with zipfile.ZipFile(buf, mode="w") as zf:
        for arcname, payload, method in (
            ("mimetype", P3Z_MIMETYPE_BYTES, zipfile.ZIP_STORED),
            ("manifest.json", manifest_bytes, zipfile.ZIP_DEFLATED),
        ):
            info = zipfile.ZipInfo(filename=arcname, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = method
            info.extra = b""
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            zf.writestr(info, payload)
        for rel_path, _category, payload in media_files:
            info = zipfile.ZipInfo(filename=rel_path, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.extra = b""
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            zf.writestr(info, payload)
    return buf.getvalue()


class P3gzToolTests(unittest.TestCase):
    def test_pack_validate_unpack_roundtrip_and_magic_header(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            bundle = tmp_path / "demo.p3gz"
            extracted = tmp_path / "out"

            summary = pack_p3gz(DEMO_SITE, bundle)
            self.assertEqual(summary["mimetype"], "application/vnd.pygrassreal.p3gz+zip")
            self.assertGreaterEqual(summary["entry_count"], 5)

            raw = bundle.read_bytes()
            self.assertEqual(raw[0:4], b"PK\x03\x04")
            self.assertEqual(int.from_bytes(raw[28:30], "little"), 0)
            self.assertEqual(raw[30:38], b"mimetype")
            self.assertEqual(raw[38:74], MIMETYPE_BYTES)

            check = validate_p3gz(bundle)
            self.assertEqual(check["manifest"]["format"], "p3gz")

            unpack_p3gz(bundle, extracted)
            self.assertTrue((extracted / "index.p3g").is_file())
            self.assertTrue((extracted / "assets" / "sample_model.py3s").is_file())
            self.assertEqual(
                (extracted / "index.p3g").read_bytes(),
                (DEMO_SITE / "index.p3g").read_bytes(),
            )

    def test_rejects_missing_or_invalid_mimetype(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bad.p3gz"
            # Missing mimetype
            _write_raw_zip(p, [("index.p3g", b"cam orbit\n", zipfile.ZIP_DEFLATED, 0, 0o100644 << 16)])
            with self.assertRaises(P3gzError):
                validate_p3gz(p)

            # Wrong order
            _write_raw_zip(
                p,
                [
                    ("index.p3g", b"cam orbit\n", zipfile.ZIP_DEFLATED, 0, 0o100644 << 16),
                    ("mimetype", MIMETYPE_BYTES, zipfile.ZIP_STORED, 0, 0o100644 << 16),
                ],
            )
            with self.assertRaises(P3gzError):
                validate_p3gz(p)

            # Wrong compression method
            _write_raw_zip(
                p,
                [
                    ("mimetype", MIMETYPE_BYTES, zipfile.ZIP_DEFLATED, 0, 0o100644 << 16),
                    ("index.p3g", b"cam orbit\n", zipfile.ZIP_DEFLATED, 0, 0o100644 << 16),
                ],
            )
            with self.assertRaises(P3gzError):
                validate_p3gz(p)

            # Wrong content
            _write_raw_zip(
                p,
                [
                    ("mimetype", b"application/octet-stream", zipfile.ZIP_STORED, 0, 0o100644 << 16),
                    ("index.p3g", b"cam orbit\n", zipfile.ZIP_DEFLATED, 0, 0o100644 << 16),
                ],
            )
            with self.assertRaises(P3gzError):
                validate_p3gz(p)

    def test_rejects_missing_or_invalid_index_p3g(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bad.p3gz"
            # Missing index.p3g
            _write_raw_zip(p, [("mimetype", MIMETYPE_BYTES, zipfile.ZIP_STORED, 0, 0o100644 << 16)])
            with self.assertRaises(P3gzError):
                validate_p3gz(p)

            # Control char in index.p3g
            _write_raw_zip(
                p,
                [
                    ("mimetype", MIMETYPE_BYTES, zipfile.ZIP_STORED, 0, 0o100644 << 16),
                    ("index.p3g", b"cam orbit\x00bad", zipfile.ZIP_DEFLATED, 0, 0o100644 << 16),
                ],
            )
            with self.assertRaises(P3gzError):
                validate_p3gz(p)

            # Binary P3G1 header disguised as index.p3g
            _write_raw_zip(
                p,
                [
                    ("mimetype", MIMETYPE_BYTES, zipfile.ZIP_STORED, 0, 0o100644 << 16),
                    ("index.p3g", b"P3G1\x01\x00\x00\x00", zipfile.ZIP_STORED, 0, 0o100644 << 16),
                ],
            )
            with self.assertRaises(P3gzError):
                validate_p3gz(p)

    def test_rejects_zip_slip_and_disallowed_extensions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bad.p3gz"
            for bad_name in (
                "../evil.p3g",
                "assets/diagram.svg",
                "assets/doc.pdf",
                "assets/payload.exe",
                "page.html",
                "app.js",
                "nested.zip",
                "bundle.p3gz",
            ):
                _write_raw_zip(
                    p,
                    [
                        ("mimetype", MIMETYPE_BYTES, zipfile.ZIP_STORED, 0, 0o100644 << 16),
                        ("index.p3g", b"cam orbit\n", zipfile.ZIP_DEFLATED, 0, 0o100644 << 16),
                        (bad_name, b"x", zipfile.ZIP_STORED, 0, 0o100644 << 16),
                    ],
                )
                with self.assertRaises(P3gzError, msg=f"Should reject {bad_name}"):
                    validate_p3gz(p)

    def test_rejects_duplicates_symlinks_and_encrypted_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bad.p3gz"
            # Duplicate entry
            _write_raw_zip(
                p,
                [
                    ("mimetype", MIMETYPE_BYTES, zipfile.ZIP_STORED, 0, 0o100644 << 16),
                    ("index.p3g", b"cam orbit\n", zipfile.ZIP_DEFLATED, 0, 0o100644 << 16),
                    ("index.p3g", b"cam top\n", zipfile.ZIP_DEFLATED, 0, 0o100644 << 16),
                ],
            )
            with self.assertRaises(P3gzError):
                validate_p3gz(p)

            # POSIX symlink entry
            _write_raw_zip(
                p,
                [
                    ("mimetype", MIMETYPE_BYTES, zipfile.ZIP_STORED, 0, 0o100644 << 16),
                    ("index.p3g", b"cam orbit\n", zipfile.ZIP_DEFLATED, 0, 0o100644 << 16),
                    ("assets/link.png", b"/etc/passwd", zipfile.ZIP_STORED, 0, (stat.S_IFLNK | 0o777) << 16),
                ],
            )
            with self.assertRaises(P3gzError):
                validate_p3gz(p)

            # Encrypted flag bit (set bit 0 directly in local & central headers of assets/secret.png)
            _write_raw_zip(
                p,
                [
                    ("mimetype", MIMETYPE_BYTES, zipfile.ZIP_STORED, 0, 0o100644 << 16),
                    ("index.p3g", b"cam orbit\n", zipfile.ZIP_DEFLATED, 0, 0o100644 << 16),
                    ("assets/secret.png", b"data", zipfile.ZIP_STORED, 0, 0o100644 << 16),
                ],
            )
            raw = bytearray(p.read_bytes())
            target_name = b"assets/secret.png"
            lh_name_pos = raw.index(target_name)
            lh_pos = lh_name_pos - 30
            self.assertEqual(raw[lh_pos : lh_pos + 4], b"PK\x03\x04")
            raw[lh_pos + 6] |= 0x01
            cd_name_pos = raw.index(target_name, lh_name_pos + 1)
            cd_pos = cd_name_pos - 46
            self.assertEqual(raw[cd_pos : cd_pos + 4], b"PK\x01\x02")
            raw[cd_pos + 8] |= 0x01
            p.write_bytes(bytes(raw))
            with self.assertRaises(P3gzError):
                validate_p3gz(p)

    def test_rejects_compression_ratio_zip_bomb(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bomb.p3gz"
            zeros = b"\x00" * (2 * 1024 * 1024)  # 2 MiB compresses > 100:1 with DEFLATE
            _write_raw_zip(
                p,
                [
                    ("mimetype", MIMETYPE_BYTES, zipfile.ZIP_STORED, 0, 0o100644 << 16),
                    ("index.p3g", b"cam orbit\n", zipfile.ZIP_DEFLATED, 0, 0o100644 << 16),
                    ("assets/bomb.wav", zeros, zipfile.ZIP_DEFLATED, 0, 0o100644 << 16),
                ],
            )
            with self.assertRaises(P3gzError):
                validate_p3gz(p)

    def test_validates_plain_text_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "txt.p3gz"
            _write_raw_zip(
                p,
                [
                    ("mimetype", MIMETYPE_BYTES, zipfile.ZIP_STORED, 0, 0o100644 << 16),
                    ("index.p3g", b"cam orbit\n", zipfile.ZIP_DEFLATED, 0, 0o100644 << 16),
                    ("assets/note.txt", "hello UTF-8\t\n".encode("utf-8"), zipfile.ZIP_DEFLATED, 0, 0o100644 << 16),
                ],
            )
            self.assertEqual(validate_p3gz(p)["entry_count"], 3)

            for bad_txt in (b"bad\x00byte", b"bad\x7Fbyte"):
                _write_raw_zip(
                    p,
                    [
                        ("mimetype", MIMETYPE_BYTES, zipfile.ZIP_STORED, 0, 0o100644 << 16),
                        ("index.p3g", b"cam orbit\n", zipfile.ZIP_DEFLATED, 0, 0o100644 << 16),
                        ("assets/note.txt", bad_txt, zipfile.ZIP_DEFLATED, 0, 0o100644 << 16),
                    ],
                )
                with self.assertRaises(P3gzError):
                    validate_p3gz(p)

    def test_allows_valid_embedded_p3z_and_roundtrips(self) -> None:
        valid_p3z = _build_p3z_bytes(
            [
                ("images/logo.qoi", "images", b"qoif\x00\x00\x00\x01\x00\x00\x00\x01\x04\x00"),
                ("text/caption.txt", "text", "caption UTF-8\n".encode("utf-8")),
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = tmp_path / "site"
            (src / "assets").mkdir(parents=True)
            (src / "index.p3g").write_text('cam orbit\nimage "assets/media.p3z"\n', encoding="utf-8")
            (src / "assets" / "media.p3z").write_bytes(valid_p3z)

            bundle = tmp_path / "site.p3gz"
            extracted = tmp_path / "out"
            summary = pack_p3gz(src, bundle)
            self.assertEqual(summary["entry_count"], 3)
            self.assertEqual(summary["total_entry_count"], 7)

            with zipfile.ZipFile(bundle, mode="r") as zf:
                media_info = zf.getinfo("assets/media.p3z")
                self.assertEqual(media_info.compress_type, zipfile.ZIP_STORED)

            validate_p3gz(bundle)
            unpack_p3gz(bundle, extracted)
            self.assertEqual((extracted / "assets" / "media.p3z").read_bytes(), valid_p3z)

    def test_rejects_invalid_or_compressed_embedded_p3z(self) -> None:
        valid_p3z = _build_p3z_bytes(
            [("images/logo.qoi", "images", b"qoif\x00\x00\x00\x01\x00\x00\x00\x01\x04\x00")]
        )
        tampered_p3z = _build_p3z_bytes(
            [("images/logo.qoi", "images", b"qoif\x00\x00\x00\x01\x00\x00\x00\x01\x04\x00")],
            tamper_sha256=True,
        )
        svg_p3z = _build_p3z_bytes([("images/bad.svg", "images", b"<svg/>")])
        pdf_p3z = _build_p3z_bytes([("text/bad.pdf", "text", b"%PDF-1.7")])
        nested_p3z = _build_p3z_bytes([("images/deep.p3z", "images", valid_p3z)])

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bad.p3gz"

            # (a) Embedded .p3z compressed with DEFLATE instead of STORED
            _write_raw_zip(
                p,
                [
                    ("mimetype", MIMETYPE_BYTES, zipfile.ZIP_STORED, 0, 0o100644 << 16),
                    ("index.p3g", b"cam orbit\n", zipfile.ZIP_DEFLATED, 0, 0o100644 << 16),
                    ("assets/media.p3z", valid_p3z, zipfile.ZIP_DEFLATED, 0, 0o100644 << 16),
                ],
            )
            with self.assertRaises(P3gzError):
                validate_p3gz(p)

            # (b) SHA-256 mismatch, (c) forbidden .svg/.pdf/nested .p3z inside .p3z
            for label, bad_payload in (
                ("tampered sha256", tampered_p3z),
                ("svg inside p3z", svg_p3z),
                ("pdf inside p3z", pdf_p3z),
                ("depth>1 p3z inside p3z", nested_p3z),
            ):
                _write_raw_zip(
                    p,
                    [
                        ("mimetype", MIMETYPE_BYTES, zipfile.ZIP_STORED, 0, 0o100644 << 16),
                        ("index.p3g", b"cam orbit\n", zipfile.ZIP_DEFLATED, 0, 0o100644 << 16),
                        ("assets/media.p3z", bad_payload, zipfile.ZIP_STORED, 0, 0o100644 << 16),
                    ],
                )
                with self.assertRaises(P3gzError, msg=f"Should reject {label}"):
                    validate_p3gz(p)

            # (d) Nested .zip and .p3gz remain forbidden inside .p3gz
            for forbidden_name in ("assets/sub.zip", "assets/sub.p3gz"):
                _write_raw_zip(
                    p,
                    [
                        ("mimetype", MIMETYPE_BYTES, zipfile.ZIP_STORED, 0, 0o100644 << 16),
                        ("index.p3g", b"cam orbit\n", zipfile.ZIP_DEFLATED, 0, 0o100644 << 16),
                        (forbidden_name, b"PK\x03\x04", zipfile.ZIP_STORED, 0, 0o100644 << 16),
                    ],
                )
                with self.assertRaises(P3gzError, msg=f"Should reject {forbidden_name}"):
                    validate_p3gz(p)


if __name__ == "__main__":
    unittest.main()
