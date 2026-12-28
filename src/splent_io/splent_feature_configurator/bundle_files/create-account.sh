#!/bin/sh
# Creates an account that administers __PRODUCT__, which has to be running.
cd "$(dirname "$0")" || exit 1
echo
printf "  Your email: "
read -r email
docker exec -it __PRODUCT___web_deploy splent feature:auth create-user "$email" --role admin
