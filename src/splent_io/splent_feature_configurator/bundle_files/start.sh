#!/bin/sh
# Starts __PRODUCT__. Builds it first when it is not built yet.
cd "$(dirname "$0")" || exit 1

if ! docker info >/dev/null 2>&1; then
    echo
    echo "  Docker is not running."
    echo "  Open Docker Desktop, wait until it says it is running, and try again."
    echo "  If you do not have it: https://docs.docker.com/get-docker/"
    echo
    exit 1
fi

docker run --rm -v "$(pwd):/out" python:3.13-trixie bash /out/setup/setup.sh
code=$?
[ "$code" -eq 3 ] && exit 3
if [ "$code" -ne 0 ]; then
    echo
    echo "  __PRODUCT__ could not be built. The reason is in the lines above."
    echo "  Check your internet connection and run this again: nothing is half done."
    echo
    exit 1
fi

echo
echo "  [2/3] Preparing its image. The first time takes several minutes."
echo
cd product/deploy || exit 1
if ! docker compose build; then
    echo
    echo "  The image could not be built. The reason is in the lines above."
    echo
    exit 1
fi

echo
echo "  [3/3] Starting __PRODUCT__."
echo
if ! docker compose up -d --wait; then
    docker compose logs --tail 15 __PRODUCT___web_deploy
    echo
    echo "  __PRODUCT__ did not start."
    echo
    echo "  If the lines above say that a port or an address is already in use,"
    echo "  another program has it. Open this file with a text editor:"
    echo "      product/deploy/.env"
    echo "  Add this line at the end, save it, and start again:"
    echo "      SPLENT_WEB_PORT=8080"
    echo
    exit 1
fi

port=$(docker compose port __PRODUCT___web_deploy 5000 | head -n 1 | sed 's/.*://')
url="http://localhost:$port"
echo
echo "  __PRODUCT__ is running at $url"
echo
[ -n "${SPLENT_NO_BROWSER:-}" ] && exit 0
(open "$url" || xdg-open "$url") >/dev/null 2>&1 || true
