#!/bin/bash
# One command for the TV: God Remote page, newest launcher, private settings (given as arguments), speed-up.
#   bash tv_update.sh <commit> [birthdays JSON list] [transit JSON list]
SHA=$1; DAYS=$2; STOPS=$3
TV=192.168.100.8
RAW=https://raw.githubusercontent.com/MostGo1/tvhome-releases/$SHA
stop() { echo "STOPPED: $1"; exit 1; }
KEY=$(sudo grep -oP '8766/agenda\?k=\K[A-Za-z0-9]+' /opt/hub/app.py | head -1)
[ -n "$KEY" ] || stop "the TV key was not found on this computer"
adb connect $TV:5555 >/dev/null 2>&1
[ "$(timeout 10 adb -s $TV:5555 get-state 2>/dev/null)" = device ] || stop "the TV is not connected. Is it on?"
WANT=$(curl -fsSL "$RAW/build.txt") || stop "no internet"
status() { curl -s -m 6 "http://$TV:8766/status?k=$KEY"; }
build() { status | grep -oP '"build":\K[0-9]+'; }
NOW=$(build)
if [ "${NOW:-0}" -lt "$WANT" ]; then
  echo "1. Launcher: installing build $WANT..."
  curl -fsSL -o /tmp/tvhome.apk "$RAW/app-debug.apk" || stop "download failed"
  adb -s $TV:5555 install -r /tmp/tvhome.apk 2>&1 | grep -q '^Success' || stop "the TV refused the install"
  adb -s $TV:5555 shell am start -n com.mostafa.tvhome/.MainActivity >/dev/null 2>&1
  for i in $(seq 1 30); do [ "$(build)" = "$WANT" ] && break; sleep 2; done
fi
[ "$(build)" = "$WANT" ] || stop "the launcher does not answer yet. Run the same command again"
echo "1. Launcher: build $WANT is on the TV"
send() { curl -s -m 10 -X POST --data-binary "{\"a\":\"$1\",\"list\":$2}" "http://$TV:8766/cmd?k=$KEY"; }
if [ -n "$DAYS" ]; then send birthdays "$DAYS" | grep -q '"ok":true' && echo "2. Birthdays: saved on the TV" || stop "birthdays were not saved"; fi
if [ -n "$STOPS" ]; then send transit "$STOPS" | grep -q '"ok":true' && echo "3. Bus and tram: saved on the TV" || stop "bus and tram were not saved"; fi
echo "4. God Remote:"
curl -fsSL -o /tmp/hub_tv_patch.py "$RAW/hub_tv_patch.py" && sudo python3 /tmp/hub_tv_patch.py "$KEY" $TV "$SHA" || stop "God Remote was not updated"
echo "5. Making the launcher fast (about a minute)..."
adb -s $TV:5555 shell cmd package compile -m speed -f com.mostafa.tvhome
echo "ALL DONE"
