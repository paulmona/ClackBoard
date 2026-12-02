# Install on Apple TV

tvOS has no web view, so the Apple TV version is a native Swift app in `tvos/` that behaves the same as the web app: same layout, drum order, timing, sound and Home Assistant connection.

The Apple TV app does not have the setup screen yet. It reads its settings from `Config.plist`, which is built into the app.

You need a Mac with Xcode, an Apple TV on the same network, and an Apple ID.

1. **Configure.** Copy `tvos/Config.example.plist` to `tvos/Config.plist` and fill in your Home Assistant URL, long-lived access token and entity (the board's sensor, for example `sensor.kitchen_board`). `Config.plist` is gitignored. Plain `http://` works for addresses on your local network.
2. **Open the project.** Open `tvos/ClackBoard.xcodeproj` in Xcode.
3. **Set up signing.** Select the **ClackBoard** target, open **Signing & Capabilities**, choose your team (sign in to your Apple ID under **Xcode > Settings > Accounts** if it is not listed), and change the bundle identifier to one of your own, such as `com.yourname.clackboard`. To keep these settings out of the project file, put them in `tvos/Local.xcconfig` (gitignored) instead:
   ```
   DEVELOPMENT_TEAM = ABCDE12345
   PRODUCT_BUNDLE_IDENTIFIER = com.yourname.clackboard
   ```
4. **Pair the Apple TV with Xcode.** On the Apple TV, open **Settings > Remotes and Devices > Remote App and Devices**. In Xcode, open **Window > Devices and Simulators**, select the Apple TV when it appears, click **Pair**, and enter the code shown on the TV.
5. **Run.** Choose the Apple TV as the run destination and press **Run** (Cmd-R). The first time, Xcode prepares the device, which can take a few minutes.

ClackBoard then stays on the Apple TV's home screen. The app keeps the screen awake while it is open.

Notes:

- **App expiry:** with a free Apple ID, apps you install this way stop launching after 7 days, and you need to run them from Xcode again. With a paid Apple Developer Program membership, they last a year.
- The app asks for local network access the first time it connects to Home Assistant. Allow it.
- [Timers](../README.md#timers) work the same as in the web app. To silence the bell, press the centre of the Siri Remote's clickpad (the remote's OK).
- The built app contains your token. Do not share it.
- The default transition and speed come from the `Transition` and `Speed` keys in `Config.plist`.

To build from the command line, or to try it in the Apple TV simulator:

```sh
cd tvos
xcodebuild -project ClackBoard.xcodeproj -scheme ClackBoard -sdk appletvsimulator \
  -derivedDataPath build CODE_SIGNING_ALLOWED=NO build
```

In the simulator, launch arguments override `Config.plist`, like the web app's URL parameters: `-ha <url> -token <token> -entity <id> -message <text> -demo 1 -mute 1 -transition <style> -speed <speed>`. For example, against the mock Home Assistant:

```sh
node ../tools/mock-ha.mjs   # in a second terminal, from tvos/
xcrun simctl install booted build/Build/Products/Debug-appletvsimulator/ClackBoard.app
xcrun simctl launch booted com.example.clackboard -ha http://localhost:8123 -token dev
```
