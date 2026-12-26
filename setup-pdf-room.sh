#!/bin/sh
# Build the sealed Sprite that opens PDFs. Run it once, or again after
# changing pdf.py or sealed.py (destroy pdf-room first).
#
# pdf-room-builder is prepared with internet access, locked, then forked into
# pdf-room, whose disk is rebuilt from that clean copy at every cold start.
# The name must not start with "who-pays", or the connectors would trust it.
set -e
cd "$(dirname "$0")"
builder=pdf-room-builder

fly sprites create $builder --skip-console --max-cpus 1 --max-ram-gb 1 --idle-timeout 30s
tar czf - whopays/__init__.py whopays/pdf.py whopays/sealed.py requirements.txt |
  fly sprites exec -s $builder --stdin -- sh -c 'mkdir -p ~/room && tar xzf - -C ~/room &&
    python3 -m venv ~/venv && ~/venv/bin/pip install -q --disable-pip-version-check -r ~/room/requirements.txt'
fly sprites services register $builder read --port 8080 --cwd /home/sprite/room \
  -- /home/sprite/venv/bin/python -m whopays.sealed
echo '{"rules":[{"domain":"*","action":"deny"}]}' | fly sprites network-policy set $builder --yes --file -
fly sprites fork -s $builder --name pdf-room --ephemeral-disk --yes
fly sprites spend-limit set pdf-room 0.15

# The main Sprite may send it a file and may stop it. Nothing else.
fly sprites grants create pdf-read --source who-pays --target pdf-room/read --description 'Send a PDF to be read'
fly sprites grants create pdf-wipe --source who-pays --target pdf-room/sprite.stop --description 'Wipe the reader after each PDF'
fly sprites destroy $builder --yes
