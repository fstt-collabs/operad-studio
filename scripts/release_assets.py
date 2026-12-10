"""Prepare and package the generated files used by build-release.sh."""

import base64
import hashlib
import shutil
import sys
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "apps/api"
PACKAGE = API / "src/operad_studio"
sys.path.insert(0, str(API / "src"))

from operad_studio.installer import (
    InstallError,
    atomic_text,
    directory,
    plain_dir,
    plain_file,
    remove_tree,
)


def main() -> None:
    command, output, *args = sys.argv[1:]
    out = directory(Path(output).absolute())
    generated = (PACKAGE / "static", API / "dist")
    if any(out.is_relative_to(path) for path in generated):
        raise InstallError(
            "The output directory must be outside the build staging directories."
        )
    if command == "clean":
        for path in generated:
            remove_tree(path, path.parent)
        return

    wheel, version = args
    source = Path(wheel)
    plain_dir(out)
    out.mkdir(parents=True, exist_ok=True)
    for name in (
        source.name,
        "version.txt",
        "SHA256SUMS",
        "install.sh",
        "install.ps1",
        "uninstall.sh",
    ):
        plain_file(out / name)
    payload = base64.b64encode(
        zlib.compress((PACKAGE / "installer.py").read_bytes(), 9)
    ).decode()
    for name in ("install.sh", "install.ps1", "uninstall.sh"):
        template = "install.sh" if name == "uninstall.sh" else name
        content = (ROOT / "scripts" / template).read_text(encoding="utf-8")
        if name == "uninstall.sh":
            content = content.replace('(main "$@")', '(main uninstall "$@")')
        atomic_text(out / name, content.replace("@INSTALLER_PAYLOAD@", payload), 0o755)
    atomic_text(out / "version.txt", version + "\n")
    with TemporaryDirectory(dir=out) as temp:
        wheel_copy = Path(temp) / source.name
        shutil.copyfile(source, wheel_copy)
        wheel_copy.replace(out / source.name)
    sums = []
    for name in (
        source.name,
        "version.txt",
        "install.sh",
        "install.ps1",
        "uninstall.sh",
    ):
        with (out / name).open("rb") as stream:
            sums.append(
                f"{hashlib.file_digest(stream, 'sha256').hexdigest()}  {name}\n"
            )
    atomic_text(out / "SHA256SUMS", "".join(sums))


if __name__ == "__main__":
    try:
        main()
    except (InstallError, OSError) as error:
        sys.exit(f"error: {error}")
