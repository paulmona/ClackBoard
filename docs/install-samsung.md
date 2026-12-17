# Install on a Samsung TV (Tizen)

> Tested by a user on a 2024 Frame (QN75LS03D, Tizen 8). Menu names vary by model year.

You need a Samsung smart TV from 2018 or later, a computer on the same network, and a Samsung account.

1. **Enable Developer Mode on the TV.** The TV must be online and signed in to a Samsung account first, or the Developer Mode popup does not appear. Open the **Apps** panel and enter `1 2 3 4 5` on the remote (or on-screen number pad). On 2024 models, open **Apps**, scroll to the end, select the gear (**App Settings**), then enter `1 2 3 4 5` on the on-screen **123** keypad. Switch **Developer Mode** on and set **Host PC IP** to your computer's IP address.
2. **Reboot the TV for real.** Developer Mode, and the connection on port 26101, only start after a full boot. On The Frame the power button only switches to standby, even when held. To force a reboot, hold `KEY_POWER` for about 6 seconds over the TV's network remote API, for example with the [samsungtvws](https://github.com/xchwarze/samsung-tv-ws-api) Python library:
   ```python
   from samsungtvws import SamsungTVWS
   SamsungTVWS("<TV_IP>").hold_key("KEY_POWER", 6)
   ```
   If `sdb connect` in step 4 is refused on port 26101, the TV has not really rebooted.
3. **Install [Tizen Studio](https://developer.samsung.com/smarttv/develop/getting-started/setting-up-sdk/installing-tv-sdk.html)** (or the Tizen CLI) on your computer. In its Package Manager, add the **Samsung TV Extensions** and **Samsung Certificate Extension** one at a time; installing them together can fail. On an Apple silicon Mac, the tools need Rosetta, and the Package Manager needs the Java 8 bundled with Tizen Studio (it fails on Java 17).
4. **Connect to the TV.**
   ```sh
   sdb connect <TV_IP>
   ```
5. **Create a Samsung certificate.** In Tizen Studio, open **Tools → Certificate Manager**, create a new **Samsung** certificate profile (TV), and sign in with your Samsung account when asked. Sign in while Certificate Manager is waiting: the sign-in redirects to `localhost:4794`, and the callback fails otherwise. With the TV connected, its device ID (DUID) is added automatically. Before packaging, check the profile has both an **author** and a **distributor** certificate; the distributor certificate can be missing after the first attempt. Note the profile name.
6. **Build, package, and install.**
   ```sh
   npm install
   npm run build:tizen
   tizen package -t wgt -s <PROFILE_NAME> -- dist
   tizen install -n ClackBoard.wgt -s <TV_IP>:26101 -- dist
   tizen run -p ClckBrd001.ClackBoard -s <TV_IP>:26101
   ```

ClackBoard then appears in the TV's app list. To update it, rebuild and repeat step 6.

To skip typing the token on the TV, build with your settings baked in: set `CLACKBOARD_HA_URL` and `CLACKBOARD_HA_TOKEN` in `.env` (see `.env.example`) before `npm run build:tizen`.

Notes:

- The app runs only while open in normal TV mode. On The Frame it does not run in Art Mode.
- The certificate is tied to that TV. A different TV needs its device ID added to the certificate.
- If you built with a `.env`, the `.wgt` contains your Home Assistant token. Do not share it.
- If `tizen install` fails with `install failed[118, -12] ... Invalid format of certificate in signature` on a TV that took the same certificate before, check that the TV can reach the internet, then restart it (hold the remote's power button until the TV restarts) and install again. On a 2024 Frame kept offline, an install failed 11 days after the last good one; being online for 10 minutes did not fix it, and being online through a restart did. Afterwards, installs worked offline again. A 2022 Frame (Tizen 6.5) behaved the same way: a restart while offline did not help, and a restart while online did.

## The Frame: show messages, then go back to Art Mode

> Contributed by a user with a 2024 Frame. Replace `<tv>`, `<room>` and `<TV_IP>` with your own.

This uses the [SamsungTV Smart](https://github.com/ollo69/ha-samsungtv-smart) custom integration (HACS), which can switch Art Mode directly. Sending `KEY_POWER` is not a reliable way to do it.

`media_player.play_media` with type `app` launches ClackBoard, straight from Art Mode:

```yaml
action: media_player.play_media
target:
  entity_id: media_player.<tv>
data:
  media_content_type: app
  media_content_id: ClckBrd001.ClackBoard
```

The integration reports TV/HDMI as the source for every app, so Home Assistant cannot tell whether ClackBoard is still on screen. The TV can: `http://<TV_IP>:8001/api/v2/applications/ClckBrd001.ClackBoard` returns `"visible": true` while ClackBoard is showing. Poll it with a REST sensor:

```yaml
binary_sensor:
  - platform: rest
    name: ClackBoard visible
    resource: http://<TV_IP>:8001/api/v2/applications/ClckBrd001.ClackBoard
    value_template: "{{ value_json.visible }}"
    scan_interval: 30
```

Then show the board when someone comes into the room, and go back to Art Mode after five minutes, but only if ClackBoard is still showing (so you do not interrupt someone who switched to watching something). The trigger here is the board's **Occupied** sensor (see [Presence](../README.md#presence)); any trigger works, such as an alert being posted.

```yaml
alias: ClackBoard show, then Art Mode
mode: restart
triggers:
  - trigger: state
    entity_id: binary_sensor.<room>_occupied
    to: "on"
actions:
  - action: media_player.play_media
    target:
      entity_id: media_player.<tv>
    data:
      media_content_type: app
      media_content_id: ClckBrd001.ClackBoard
  - delay: "00:05:00"
  - condition: state
    entity_id: binary_sensor.clackboard_visible
    state: "on"
  - action: samsungtv_smart.set_art_mode
    target:
      entity_id: media_player.<tv>
```

### Or let ClackBoard go back to Art Mode by itself

Build with `CLACKBOARD_CLOSE=empty` in `.env` (or add `close=empty` to the URL when testing). Once the board has shown a message and then stays blank for three seconds, ClackBoard opens the Frame's art app and closes, so the TV goes back to Art Mode without Home Assistant doing anything. Give the alert a `duration` when you post it and that is the whole automation:

```yaml
actions:
  - action: clackboard.post
    target:
      entity_id: sensor.<room>_board
    data:
      message: SOMEONE AT THE DOOR
      priority: alert
      duration:
        minutes: 2
  - action: media_player.play_media
    target:
      entity_id: media_player.<tv>
    data:
      media_content_type: app
      media_content_id: ClckBrd001.ClackBoard
```

- A new message before then simply replaces the old one; the board closes after the last one ends.
- It acts only while ClackBoard is on screen. If someone switched to watching something, nothing happens.
- ClackBoard opened by hand stays up until a message has come and gone.
- Closing an app on a Frame lands on the TV input, not on the art, which is why it opens the art app (`org.tizen.art-app`, the 2024 Frame's; set `CLACKBOARD_ART_APP` if yours differs, or leave it empty to just close). If the art app won't open, ClackBoard stays up rather than dropping to the input.
- This needs the `application.launch` privilege, which the Tizen build includes.
