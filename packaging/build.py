"""Build a type 2 AppImage on Ubuntu 24.04 x86-64."""

import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
APP_ID = "local.ew2790u.Controls"
LIB = Path("/usr/lib/x86_64-linux-gnu")
OUTPUT = HERE.parent / "dist" / "EW2790U-Controls-x86_64.AppImage"
RUNTIME_URL = "https://github.com/AppImage/type2-runtime/releases/download/continuous/runtime-x86_64"
RUNTIME_SHA = "617aa77314d57c8b8e4fae9c3f0b35af7b30d5529cb69e98f64f92510ed98a46"


def lines(*args):
    return subprocess.check_output(args, text=True).splitlines()


def copy(source, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(source, dest)


def bundle(app):
    def include(path):
        copy(path, app / path.relative_to("/"))

    packages = {
        "python3.12-minimal", "libpython3.12-minimal", "libpython3.12-stdlib", "python3-gi",
        "gir1.2-adw-1", "gir1.2-gtk-4.0", "gir1.2-glib-2.0", "gir1.2-gdkpixbuf-2.0",
        "gir1.2-graphene-1.0", "gir1.2-harfbuzz-0.0", "gir1.2-pango-1.0", "gir1.2-freedesktop",
        "libgtk-4-common", "adwaita-icon-theme",
    }
    for name in lines("dpkg-query", "-L", *sorted(packages)):
        path = Path(name)
        if name == "/usr/bin/python3.12" or (
            name.startswith(("/usr/lib/python3.12/", "/usr/lib/python3/dist-packages/gi/"))
            and path.suffix in (".so", ".py")
        ) or path.suffix == ".typelib" or name.startswith((
            "/usr/share/glib-2.0/schemas/org.gtk.gtk4.", "/usr/share/icons/Adwaita/symbolic/",
            "/usr/share/icons/Adwaita/index.theme",
        )):
            if path.is_file():
                include(path)
    subprocess.run(["glib-compile-schemas", app / "usr/share/glib-2.0/schemas"], check=True)

    # Include the GTK stack, but leave glibc and the graphics driver stack to the host.
    adw = LIB / "libadwaita-1.so.0"
    gi = next(Path("/usr/lib/python3/dist-packages/gi").glob("_gi.cpython-312-*.so"))
    libs = {adw}
    for line in lines("ldd", adw, gi, "/usr/bin/python3.12"):
        match = re.search(r"=> (/[^ ]+)", line)
        if match:
            path = Path(match[1])
            if not re.match(r"lib(c|m|dl|rt|pthread|resolv|vulkan|stdc\+\+|gcc_s)\.so\.", path.name):
                libs.add(path.parent.resolve() / path.name)
    for path in libs:
        include(path)
    # Ubuntu records some merged-/usr libraries under /lib rather than /usr/lib.
    owners = [f"*/lib/x86_64-linux-gnu/{path.name}" for path in sorted(libs)]
    for entry in lines("dpkg-query", "-S", *owners):
        packages.add(entry.split(":")[0])
    for package in packages:
        include(Path("/usr/share/doc") / package / "copyright")
    for license_file in Path("/usr/share/common-licenses").iterdir():
        include(license_file)
    versions = lines("dpkg-query", "-W", "-f=${source:Package} ${source:Version}\\n", *sorted(packages))
    (app / "usr/share/doc/sources.txt").write_text("\n".join(sorted(set(versions))) + "\n")

    for filename in ("ew2790u", "monitor.py", "window.py"):
        copy(HERE.parent / filename, app / "usr/bin" / filename)
    copy(HERE / "AppRun", app / "AppRun")
    desktop = HERE / f"{APP_ID}.desktop"
    icon = HERE / f"{APP_ID}.svg"
    copy(desktop, app / desktop.name)
    copy(desktop, app / "usr/share/applications" / desktop.name)
    copy(icon, app / icon.name)
    copy(icon, app / "usr/share/icons/hicolor/scalable/apps" / icon.name)
    (app / ".DirIcon").symlink_to(icon.name)


def download(url, path, digest):
    subprocess.run(["curl", "-fsSL", "--max-time", "60", url, "-o", path], check=True)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected SHA-256 for {url}")


def build():
    if os.uname().machine != "x86_64":
        raise SystemExit("Build on Ubuntu 24.04 x86-64")
    OUTPUT.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUTPUT.parent) as temp:
        app = Path(temp) / "AppDir"
        image = Path(temp) / OUTPUT.name
        bundle(app)
        download("https://raw.githubusercontent.com/AppImage/type2-runtime/fedfad5/LICENSE",
                 app / "usr/share/doc/AppImage-LICENSE",
                 "aa154fc9070614bbe7921f89db11efd1dba7a1f3a41685958110e2230f9c0ca1")
        download(RUNTIME_URL, image, RUNTIME_SHA)
        filesystem = Path(temp) / "app.squashfs"
        subprocess.run(["mksquashfs", app, filesystem, "-noappend", "-all-root",
                        "-comp", "zstd", "-no-progress", "-quiet"], check=True)
        with image.open("ab") as output, filesystem.open("rb") as source:
            shutil.copyfileobj(source, output)
        image.chmod(0o755)
        subprocess.run([image, "--appimage-extract-and-run", "--help"], check=True,
                       stdout=subprocess.DEVNULL)
        image.replace(OUTPUT)
    digest = hashlib.sha256(OUTPUT.read_bytes()).hexdigest()
    OUTPUT.with_suffix(".AppImage.sha256").write_text(f"{digest}  {OUTPUT.name}\n")
    print(OUTPUT)


if __name__ == "__main__":
    build()
