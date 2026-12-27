# ClackBoard

A split-flap message board for smart TVs, driven by Home Assistant. Every flip clacks.

[![ClackBoard flipping to the Toronto weather](docs/demo.gif)](docs/demo.mp4)

*Click for the [video with sound](docs/demo.mp4).*

## Features

- A board of flapping modules, 6 x 22 like a Vestaboard or any size up to 24 x 64, with letters, digits, punctuation, colour tiles and emoji
- Each module flips forward through its drum, with synthesised clacks panned across the room
- A Home Assistant integration with a message queue, priorities, rotating content (weather, calendar, now playing, sports, countdowns, quotes), presence and timers
- Transitions: classic, wave, curtain and drift
- Runs on Samsung Tizen TVs, Google TV and Android TV, Apple TV, and any browser
- Talks to Home Assistant directly over its WebSocket API, with no MQTT or extra services

## Getting started

1. **Install the integration.** In HACS, open the menu, choose **Custom repositories**, and add `https://github.com/paulmona/ClackBoard` as an **Integration**. Install **ClackBoard** and restart Home Assistant. (Without HACS, copy `custom_components/clackboard` into `config/custom_components/`.)
2. **Add a board.** Go to **Settings > Devices & services > Add integration**, add **ClackBoard**, and name the board after its room. Add ClackBoard again for each TV in another room: every board has its own queue, content, timer and presence settings.
3. **Create a token.** Create a long-lived access token (your profile, **Security** tab). A regular user is enough. Consider a dedicated user for the board with **Can only log in from the local network** turned on, so you can revoke it on its own.
4. **Install the app on the TV.**

   | TV | Guide |
   |---|---|
   | Samsung (Tizen, 2018 and later) | [docs/install-samsung.md](docs/install-samsung.md) |
   | Google TV and Android TV | [docs/install-android.md](docs/install-android.md) |
   | Apple TV (tvOS 17 and later) | [docs/install-apple-tv.md](docs/install-apple-tv.md) |
   | Any browser | Serve `dist/` after `npm install && npm run build` |

5. **Connect.** The first time ClackBoard opens, it shows a setup screen. Enter your Home Assistant address (for example `http://homeassistant.local:8123`), the token, and the board's sensor, for example `sensor.kitchen_board` (check **Settings > Devices & services > ClackBoard** for the exact name). ClackBoard checks the connection before saving.

A token is long to type with a remote. Typing with your phone is easier: the Google TV app's keyboard works on Google TV and Android TV, and the SmartThings app's remote has a keyboard for Samsung TVs. Both let you paste. Press **OK** on the remote (or tap the board on a phone or tablet) to change the settings later.

## Home Assistant integration

### Sending messages

```yaml
action: clackboard.post
target:
  entity_id: sensor.kitchen_board
data:
  message: "DINNER IS READY"
```

| Priority | Behaviour | Default duration |
|---|---|---|
| `alert` | Shows at once, interrupting anything else; the newest alert wins | 1 minute |
| `normal` | Shows once, in turn, after any alerts (the default) | 2 minutes |
| `ambient` | Rotates with the content sources whenever nothing else is queued | Until cleared or replaced |

- **`duration`** overrides how long the message stays.
- **`id`** names the message. Posting again with the same `id` replaces it in place, so an automation can update its own slot without checking what else is on the board. A normal message replaced with new text gets its full duration again; the same text keeps its remaining time. `clackboard.clear` removes a message by `id`, or everything without one.
- **`transition`, `speed`, `entrance`, `emoji`, `rows` and `cols`** change the look for that message (see [Look](#look)).
- **Target** a board's sensor, its device, or an area, floor or label it is in. Without a target, the action goes to every board.

```yaml
action: clackboard.post
data:
  id: doorbell
  priority: alert
  duration: 30
  message: "{red} SOMEONE AT THE DOOR {red}"
  transition: curtain
```

### Dashboard card

The integration adds a **ClackBoard** card to dashboards: edit a dashboard, **Add card**, and search for ClackBoard. Type a message and the card previews it as the board will lay it out, with the board's current size. With nothing typed, it shows what the board is showing now. The colour buttons insert colour tiles at the cursor. **Send** posts it with the chosen priority and, optionally, how many minutes it stays. A new message from the card replaces the card's last one straight away, and **Clear** removes the message showing now (content sources are left alone). With more than one board, the card has a menu to pick which one.

☆ saves the message as a favourite, and the card lists recent messages it sent. Tap one to edit it, or **Send** to send it again. Both are kept in Home Assistant, so every phone and dashboard shares them.

```yaml
type: custom:clackboard-card
entity: sensor.kitchen_board   # optional; defaults to the first board
```

### Message formats

| Input | Example |
|---|---|
| Plain text, word-wrapped and centred | `HAVE A GREAT DAY` |
| Line breaks | `LINE ONE\nLINE TWO` |
| Colour tiles | `{red}{orange}{yellow}{green}{blue}{violet}{white}{black}` |
| Emoji, one tile each | `PACKAGE 📦 AT THE DOOR` |
| Character codes | `{63}` |
| Character grid (the Vestaboard Read/Write API format), as a list | `[[0, 8, 5, ...], ...]` |

In a character grid, a cell can also be a string: an emoji or a character, e.g. `[["🎃", "A", 1]]`.

### Content sources

Ready-made content, added without YAML: open **Settings > Devices & services > ClackBoard** and use the **Add** buttons on the board you want it on. Each source keeps its own message in the queue up to date.

| Source | Shows | Needs |
|---|---|---|
| Weather | Title, condition, now, today's high and low, wind | Any `weather` entity |
| Now playing | Song (tidied, up to two rows) and artist while playing; leaves 30 seconds after playback stops | One or more `media_player` entities |
| Calendar | The next event with its day and time, or today's agenda | Any `calendar` entity |
| Sports | Score and game clock, or the start time before the game | The [Team Tracker](https://github.com/vasqued2/ha-teamtracker) integration from HACS |
| Quote of the day | A different short quote each day, from a list built into the integration | Nothing |
| Countdown | Days until a date; leaves the board after it | Nothing |

Every source also has:

- **Priority:** usually ambient, so it rotates with the rest. Normal shows once each time the content changes; alert interrupts.
- **Rotation weight:** how long it stays compared with other ambient content (2 shows twice as long).
- **Active from / until:** an optional daily window, for example weather only in the mornings.
- **Hide while on:** an optional entity, such as a guest mode switch. The source stays off the board while it is on.
- **Show an emoji:** puts an emoji in front of the first line: 🎵 for now playing, 📅 for calendars, 🏆 for sports, 💬 for quotes, ⏳ for countdowns. Weather follows the conditions (☀️, ☁️, 🌧️, ❄️ and so on) on its conditions line. **Emoji** sets your own instead.

Sources lay out for 6 x 22 (centred on a bigger board) and drop characters the board has no flap for, such as accents and emoji.

### Presence

A board can show content only while someone is in the room. Open the board under **Settings > Devices & services > ClackBoard**, choose **Configure**, and pick one or more motion, occupancy or presence sensors, plus a hold time (10 minutes by default).

- The room counts as occupied while any sensor is on, and for the hold time after the last one clears.
- While it is empty, the board is blank except for alerts, so a doorbell still shows. Normal messages wait until someone comes back; ambient content keeps updating in the background.
- Sensors that are unavailable are ignored, and if none of them report, the board stays on.

### Timers

`clackboard.timer_start` (with a `duration`), `clackboard.timer_pause`, `clackboard.timer_resume` and `clackboard.timer_cancel` drive a board's timer, and take a target like `post`.

While a timer runs, the board shows a live countdown, flipping one flap per second like a clock. When it runs out, a kitchen-timer bell rings and the board shows TIME'S UP for 30 seconds, then the last message returns. Press **OK** (or tap the screen) to silence it sooner. A TV that turns on mid-timer picks it up.

If the board has something else to show, such as now playing, the two take turns: each stays up for the rotation cadence, 15 seconds at most. An alert interrupts the timer, and the timer stays up for its last minute. The Apple TV app doesn't take turns yet: there a timer stays up until it ends.

This automation adds voice commands through Assist, such as "start a board timer for 10 minutes". The phrase says "board timer" so that it does not collide with Assist's built-in timers.

```yaml
automation:
  - alias: ClackBoard timer by voice
    triggers:
      - trigger: conversation
        command: "(start|set) [a] board timer for {minutes} minute[s]"
        id: start
      - trigger: conversation
        command: "(cancel|stop) [the] board timer"
        id: cancel
    actions:
      - choose:
          - conditions: "{{ trigger.id == 'start' }}"
            sequence:
              - action: clackboard.timer_start
                data:
                  duration: "{{ (trigger.slots.minutes | int(0)) * 60 }}"
        default:
          - action: clackboard.timer_cancel
      - set_conversation_response: "Done."
```

### Entities

Per board, named after it (shown here for a board called Kitchen):

| Entity | Does |
|---|---|
| `sensor.kitchen_board` | What the TV watches. Its state names what is showing (a source's title, a message's `id`, or `idle`); the message, timer, size and queue are attributes, kept out of history |
| `binary_sensor.kitchen_occupied` | On while the board shows content (see [Presence](#presence)); always on without presence sensors. Useful for switching a Frame TV between ClackBoard and Art Mode |
| `switch.kitchen_rotation` | Turns ambient rotation on or off |
| `number.kitchen_rotation_cadence` | Seconds each ambient message shows before the next |

The queue survives Home Assistant restarts.

## Look

### Transitions

How the board flips to a new message. Pick a default on the TV's setup screen; a message can override it.

| Transition | Looks like |
|---|---|
| `classic` | Every module starts at a slightly random moment (the default) |
| `wave` | A diagonal sweep from the top left |
| `curtain` | Opens from the centre outward |
| `drift` | Column by column, left to right, each column with its own lag |
| `random` | A different one of the above for each message |

`speed` is `slow`, `normal` or `fast`. Timer countdowns always flip digit by digit.

**Entrance** is how the first message arrives when the app starts, for example when an automation switches the TV from Art Mode back to the board: `flip` in from a blank board (the default), `instant`, as if it had been there all along, or `scramble` from random flaps.

### Board size

The board is 6 x 22 until a message with `rows` and `cols` changes it, up to 24 x 64. Tiles keep their shape and fill the screen. The size takes effect when that message shows, and the board keeps it until a message with a different size shows, across restarts too. A character grid carries its own size. The Apple TV app stays 6 x 22 for now.

### Emoji

Each emoji takes a tile: the module flips through a run of letters like its neighbours, then drops onto the emoji. Skin tones, flags, keycaps (1️⃣) and joined emoji (👨‍👩‍👧) count as one.

- `mono` (the default) draws them in one colour, like the letters painted on a flap, using the bundled Noto Emoji font.
- `colour` (or `color`) uses the TV's own colour emoji font, falling back to mono for any emoji it lacks.

Set a TV's default with `CLACKBOARD_EMOJI` in `.env` at build time. The Apple TV app does not draw emoji yet.

## Without the integration

The TV app can watch a **Text** helper instead of the integration's sensor, which is enough for a single automation. Create a helper named `clackboard_message` with a maximum length of 255, set the TV's entity to `input_text.clackboard_message`, and set its value:

```yaml
action: input_text.set_value
target:
  entity_id: input_text.clackboard_message
data:
  value: "GOOD MORNING"
```

The helper takes the same formats, plus JSON for per-message options: `{"text": "GOOD MORNING", "transition": "curtain", "rows": 10, "cols": 40}`. It holds at most 255 characters, so a full character grid will not fit, and there is no queue, rotation or presence. Timers need a token from an admin user and are started by firing a `clackboard_timer` event (`action: start` with a `duration`, or `action: pause`, `resume` or `cancel`).

## Platforms

| Platform | Status |
|---|---|
| Any modern browser | Works |
| Samsung Tizen (2018 and later) | Tested on a 2024 Frame |
| Google TV / Android TV | WebView app; tested on an Android phone, not yet on a TV |
| Apple TV (tvOS 17 and later) | Native app; tested in the simulator, not yet on a device |

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for development, checks and releases.

## License

MIT, see [LICENSE](LICENSE).

## Disclaimer

ClackBoard is an independent hobby project. It is not affiliated with, endorsed by, or sponsored by Vestaboard, Inc. Vestaboard is a trademark of its owner, mentioned here only to describe compatibility with its message format.
