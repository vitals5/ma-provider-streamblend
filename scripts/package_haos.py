"""Package the provider with a local Home Assistant test app, without a second source tree."""

import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
APP = "streamblend_test"
TEMPLATE = ROOT / "packaging" / "haos"


def package(destination: Path) -> None:
    """Produce a folder ready to copy to Home Assistant OS's local_apps share."""
    with ZipFile(destination, "w", compression=ZIP_DEFLATED) as archive:
        for name in ("config.yaml", "Dockerfile"):
            archive.write(TEMPLATE / name, f"{APP}/{name}")
        archive.write(ROOT / "README.de.md", f"{APP}/DOCS.md")
        for name in ("README.md", "README.de.md", "CHANGELOG.md"):
            archive.write(ROOT / name, f"{APP}/{name}")
        for path in sorted((ROOT / "docs").iterdir()):
            if path.suffix in (".png", ".md", ".yaml"):
                archive.write(path, f"{APP}/docs/{path.name}")
        archive.write(ROOT / "LICENSE", f"{APP}/LICENSE")
        for pattern in ("*.py", "*.json", "*.svg", "translations/*.json"):
            for path in sorted((ROOT / "streamblend").glob(pattern)):
                archive.write(path, f"{APP}/{path.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    package(parser.parse_args().destination)
