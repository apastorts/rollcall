"""Copy the shared code into the Android and iOS projects. Run this before building either."""
import os
import shutil
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CODE = [os.path.join(ROOT, f) for f in ("scanner.py", "rollcall.py", "demo.py")] + [os.path.join(HERE, "mobile.py")]


def fresh(*parts):
    folder = os.path.join(HERE, *parts)
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    return folder


android, ios = fresh("android", "app", "src", "main", "python"), fresh("ios", "app")
for path in CODE:
    shutil.copy(path, android)
    shutil.copy(path, ios)
shutil.copytree(os.path.join(ROOT, "web"), os.path.join(ios, "web"))
shutil.copytree(os.path.join(ROOT, "assets"), os.path.join(ios, "assets"))
with zipfile.ZipFile(os.path.join(fresh("android", "app", "src", "main", "assets"), "rollcall.zip"), "w", zipfile.ZIP_DEFLATED) as z:
    for top in ("web", "assets"):
        for folder, _, files in os.walk(os.path.join(ROOT, top)):
            for name in files:
                path = os.path.join(folder, name)
                z.write(path, os.path.relpath(path, ROOT))
print("Ready to build")
