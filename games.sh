#!/bin/bash
# One command for the kids games: installs the newest test builds on the TV and the phone.
#   ~/games       update what changed, then open the camera app on the phone
#   ~/games log   show the current numbers from the phone and the TV
TV=192.168.100.8:5555
PHONE=192.168.100.15:5555
REPO=MostGo1/tvhome-releases
DIR="$HOME/.games"; mkdir -p "$DIR"

on() {  # is this device connected? tries to connect first
  timeout 10 adb connect "$1" >/dev/null 2>&1
  [ "$(timeout 10 adb -s "$1" get-state 2>/dev/null)" = "device" ]
}
numbers() {
  echo "--- PHONE ---"; adb -s $PHONE logcat -d -s handcam 2>/dev/null | tail -n 8
  echo "--- TV ---";    adb -s $TV logcat -d -s tvgames 2>/dev/null | tail -n 4
}
put() {  # name, device, file: download and install, only if it is new for this device
  local name=$1 dev=$2 file=$3 sum try
  if ! on "$dev"; then echo "$name: NOT CONNECTED (is it on, and on the Wi-Fi?)"; bad=1; return 1; fi
  if ! curl -fsSL --retry 3 -o "$DIR/$file" "https://raw.githubusercontent.com/$REPO/$SHA/$file"; then echo "$name: DOWNLOAD FAILED"; bad=1; return 1; fi
  sum=$(sha256sum < "$DIR/$file" | cut -d' ' -f1)
  if [ "$sum" = "$(cat "$DIR/$file.done" 2>/dev/null)" ]; then echo "$name: already up to date"; return 2; fi
  for try in 1 2 3; do
    echo "$name: installing (say OK on its screen if it asks)..."
    if adb -s "$dev" install -r "$DIR/$file" 2>&1 | grep -q '^Success'; then echo "$sum" > "$DIR/$file.done"; echo "$name: OK"; return 0; fi
    sleep 2
  done
  echo "$name: INSTALL FAILED"; bad=1; return 1
}

on $PHONE; on $TV
if [ "$1" = "log" ]; then numbers; exit 0; fi
bad=0
SHA=$(curl -fsSL -H 'Accept: application/vnd.github.sha' "https://api.github.com/repos/$REPO/commits/main")
if ! [[ "$SHA" =~ ^[0-9a-f]{40}$ ]]; then echo "NO INTERNET, or GitHub did not answer. Try again in a minute."; exit 1; fi
put PHONE $PHONE handcam.apk && adb -s $PHONE shell pm grant com.mostafa.handcam android.permission.CAMERA
if put TV $TV games-test.apk; then echo "TV: making it fast (about a minute)..."; adb -s $TV shell cmd package compile -m speed -f com.mostafa.tvhome >/dev/null; fi
if on $PHONE; then
  adb -s $PHONE shell input keyevent KEYCODE_WAKEUP
  adb -s $PHONE shell am start -n com.mostafa.handcam/.MainActivity >/dev/null && echo "PHONE: camera app is open"
fi
[ $bad = 0 ] && echo "ALL DONE" || echo "NOT FINISHED: see the lines above"
