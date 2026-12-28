#!/bin/bash
# Runs inside a container, started by the start script. The first time it
# builds __PRODUCT__ with the SPLENT CLI and leaves it in the product folder.
# Every time, it checks that the product has the settings it needs.
#
# Exit codes: 0 ready to start, 3 a setting is missing, anything else failed.
set -eu -o pipefail
export PIP_ROOT_USER_ACTION=ignore PIP_DISABLE_PIP_VERSION_CHECK=1

NAME=__PRODUCT__
OUT=/out/product
ENV_FILE="$OUT/deploy/.env"

if [ ! -f "$OUT/deploy/docker-compose.yml" ]; then
    echo
    echo "  [1/3] Building $NAME. This happens only the first time."
    echo
    pip install --quiet uv
    echo 'python-sat>=1.8.dev19' > /tmp/overrides.txt
    uv pip install --system --quiet --overrides /tmp/overrides.txt \
        "splent_cli[uvl]" splent_framework

    export WORKING_DIR=/workspace SPLENT_CLONE_TRANSPORT=https
    mkdir -p "$WORKING_DIR"
    cd "$WORKING_DIR"
__COMMANDS__

    # Put in place whole, so a build cut short is never taken for a good one.
    rm -rf /out/.product-new "$OUT"
    cp -r "$WORKING_DIR/$NAME" /out/.product-new
    rm -rf /out/.product-new/features
    mv /out/.product-new "$OUT"
fi

# The settings. A password anybody can choose is made up here, on this
# computer. One that somebody else issues, such as an API key, is asked for.
missing=$(python3 - "$OUT/deploy/.env.example" "$ENV_FILE" <<'PY'
import os
import secrets
import sys

example, target = sys.argv[1:]
first = not os.path.exists(target)
with open(example if first else target, encoding="utf-8") as f:
    lines = f.read().splitlines()

out, required, missing = [], None, []
for line in lines:
    # Unset, it takes two processes per CPU and one more, for a server that
    # does nothing else. That is gigabytes on a computer somebody is using.
    if first and line.startswith("# GUNICORN_WORKERS="):
        line = "GUNICORN_WORKERS=2"
    if line.startswith("#"):
        if line.lstrip("# ").lower().startswith("required"):
            required = line
        out.append(line)
        continue
    key, sep, value = line.partition("=")
    if sep and required and not value.strip().strip("\"'"):
        if "random string" in required:
            line = f"{key}={secrets.token_hex(32)}"
        else:
            missing.append(key)
    if sep:
        required = None
    out.append(line)

with open(target, "w", encoding="utf-8", newline="\n") as f:
    f.write("\n".join(out) + "\n")
os.chmod(target, 0o600)
print(" ".join(missing))
PY
)

# On Linux what root writes here is root's. Give it to the folder's owner.
chown -R "$(stat -c '%u:%g' /out)" "$OUT" 2>/dev/null || true

if [ -n "$missing" ]; then
    echo
    echo "  $NAME needs something only you can give it."
    echo "  Open this file with a text editor:  product/deploy/.env"
    echo "  Write a value after the = of each of these, save it, and start again:"
    echo
    for key in $missing; do echo "      $key"; done
    echo
    exit 3
fi
