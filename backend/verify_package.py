"""Offline verifier. Obtain the public key independently of the package."""

import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key


def verify(path, public_key, reference=None):
    key = load_pem_public_key(public_key)
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("Expected Ed25519 key")
    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        if len(infos) != len(set(z.namelist())) or any(
            f.compress_type != zipfile.ZIP_STORED for f in infos
        ):
            raise ValueError("Duplicate or compressed entries")
        if (
            z.getinfo("manifest.json").file_size > 128 * 1024**2
            or z.getinfo("manifest.sig").file_size != 64
        ):
            raise ValueError("Invalid manifest size")
        raw = z.read("manifest.json")
        key.verify(z.read("manifest.sig"), raw)
        data = json.loads(raw)
        if data["key_fingerprint"] != hashlib.sha256(public_key).hexdigest():
            raise ValueError("Public key fingerprint mismatch")
        if data["schema"] != "TraceVault/1" or not data["items"]:
            raise ValueError("Invalid schema or empty case")
        if reference is not None and (
            len(data["items"]) != 1 or not reference.is_file()
        ):
            raise ValueError(
                "Reference comparison requires one original and a regular reference file"
            )
        comparison = {}
        names = {"manifest.json", "manifest.sig"}
        for x in data["items"]:
            item = x["evidence"]
            job = x["acquisition"]
            if (
                job["id"] != item["job_id"]
                or job["case_id"] != item["case_id"]
                or job["device_id"] != item["device_id"]
                or job["status"] != "Complete"
                or job["method"] != item["method"]
                or any(note["item_id"] != item["id"] for note in x["notes"])
            ):
                raise ValueError("Inconsistent acquisition or note reference")
            name = "originals/" + item["id"]
            if (
                name != x["file"]
                or name in names
                or z.getinfo(name).file_size != item["size"]
                or item["case_id"] != data["case"]["id"]
            ):
                raise ValueError("Invalid evidence reference")
            names.add(name)
            with z.open(name) as f:
                if reference is None:
                    actual = hashlib.file_digest(f, "sha256").hexdigest()
                else:
                    digest = hashlib.sha256()
                    count = 0
                    with reference.open("rb") as trusted:
                        while chunk := f.read(1024 * 1024):
                            if chunk != trusted.read(len(chunk)):
                                raise ValueError("Reference content mismatch")
                            digest.update(chunk)
                            count += len(chunk)
                        if trusted.read(1):
                            raise ValueError("Reference length mismatch")
                    actual = digest.hexdigest()
                    comparison = dict(
                        reference_bytes_matched=count, reference_sha256=actual
                    )
            if actual != item["hash"] or actual != x["acquisition"]["result"]:
                raise ValueError("Digest mismatch")
            prev = "0" * 64
            if not x["custody"] or actual not in x["custody"][0]["action"]:
                raise ValueError("Missing acquisition record")
            for n, e in enumerate(x["custody"], 1):
                expected = e.pop("hash")
                if (
                    e["seq"] != n
                    or e["previous"] != prev
                    or e["item_id"] != item["id"]
                    or hashlib.sha256(
                        json.dumps(e, sort_keys=True).encode()
                    ).hexdigest()
                    != expected
                ):
                    raise ValueError("Invalid custody chain")
                prev = expected
        if set(z.namelist()) != names:
            raise ValueError("Unexpected files")
        return {
            **comparison,
            "case": data["case"]["code"],
            "items": len(data["items"]),
            "manifest_sha256": hashlib.sha256(raw).hexdigest(),
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("package", type=Path)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument(
        "--reference",
        type=Path,
        help="Compare a single original byte for byte against a trusted regular file",
    )
    args = parser.parse_args()
    try:
        print(
            json.dumps(
                verify(args.package, args.key.read_bytes(), args.reference), indent=2
            )
        )
    except Exception as exc:
        print("FAILED", type(exc).__name__, str(exc), file=sys.stderr)
        sys.exit(1)
