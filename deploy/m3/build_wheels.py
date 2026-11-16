"""Build the Linux CPython3.13 wheelhouse from the locked dependency graph."""

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

from packaging.requirements import Requirement


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pip-python", default=sys.executable)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    project = root / "devpilot-agent-engine"
    subprocess.run(["uv", "build", "--project", str(project), "--wheel"], check=True)
    exported = subprocess.check_output(
        [
            "uv",
            "export",
            "--project",
            str(project),
            "--locked",
            "--no-emit-project",
            "--format",
            "requirements-txt",
        ],
        text=True,
    )
    environment = {
        "sys_platform": "linux",
        "platform_system": "Linux",
        "os_name": "posix",
        "platform_machine": "x86_64",
        "python_version": "3.13",
        "python_full_version": "3.13.9",
        "implementation_name": "cpython",
        "platform_python_implementation": "CPython",
        "extra": "",
    }
    blocks = []
    for block in re.split(r"\n(?=[A-Za-z0-9])", exported):
        line = block.splitlines()[0].rstrip(" \\")
        if not line or line.startswith("#"):
            continue
        requirement = Requirement(line)
        if requirement.marker and not requirement.marker.evaluate(environment):
            continue
        blocks.append(re.sub(r"\s*;[^\\\n]*", " ", block, count=1))
    wheels = project / "dist/wheels"
    wheels.mkdir(parents=True, exist_ok=True)
    requirements = wheels / "requirements.txt"
    requirements.write_text("\n".join(blocks) + "\n")
    command = [
        args.pip_python,
        "-m",
        "pip",
        "download",
        "--no-deps",
        "--require-hashes",
        "-r",
        str(requirements),
        "--dest",
        str(wheels),
        "--python-version",
        "313",
        "--implementation",
        "cp",
        "--abi",
        "cp313",
        "--only-binary=:all:",
        "--disable-pip-version-check",
        "--quiet",
    ]
    for platform in [
        "manylinux_2_28_x86_64",
        "manylinux_2_27_x86_64",
        "manylinux_2_17_x86_64",
        "manylinux2014_x86_64",
        "manylinux_2_34_x86_64",
    ]:
        command += ["--platform", platform]
    subprocess.run(command, check=True)
    for wheel in (project / "dist").glob("*.whl"):
        shutil.copy2(wheel, wheels / wheel.name)
    print(f"Prepared {len(blocks)} locked Linux dependencies")


if __name__ == "__main__":
    main()
