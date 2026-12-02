"""Materialize a pinned requirements lock for advisory database lookups."""

from pathlib import Path
from urllib.parse import unquote, urlsplit

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name, parse_wheel_filename


def audit_packages(lock: Path):
    for line in lock.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith(("#", " ", "\t")):
            continue
        req = Requirement(line.removesuffix("\\").strip())
        if req.url:
            url = urlsplit(req.url)
            name, version, _, _ = parse_wheel_filename(
                unquote(url.path.rsplit("/", 1)[-1])
            )
            if name != canonicalize_name(req.name) or not url.fragment.startswith(
                "sha256="
            ):
                raise ValueError(f"Unverified wheel identity for {req.name}")
            # Advisory databases index the upstream release, including CPU-only builds.
            yield f"{req.name}=={version.public}"
        else:
            pins = list(req.specifier)
            if len(pins) != 1 or pins[0].operator != "==":
                raise ValueError(f"Expected an exact version for {req.name}")
            yield f"{req.name}{req.specifier}"


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument(
        "--lock",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "requirements-linux.lock",
        help="Pinned requirements file to audit (defaults to the Linux runtime lock)",
    )
    args = parser.parse_args()
    args.destination.write_text(
        "\n".join(audit_packages(args.lock)) + "\n", encoding="utf-8"
    )
