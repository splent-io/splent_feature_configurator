#!/bin/sh
# Stops __PRODUCT__. Its data stays, and start brings it back as it was.
cd "$(dirname "$0")/product/deploy" 2>/dev/null || {
    echo "  __PRODUCT__ is not built yet, so there is nothing to stop."
    exit 0
}
docker compose stop
echo
echo "  __PRODUCT__ is stopped. Its data is kept."
echo
