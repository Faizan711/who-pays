#!/bin/sh
# Copy the code to the Sprite.
set -e
cd "$(dirname "$0")"
tar czf - --exclude=__pycache__ whopays samples tests requirements.txt |
  fly sprites exec -s who-pays --stdin -- sh -c 'mkdir -p ~/who-pays && tar xzf - -C ~/who-pays'
