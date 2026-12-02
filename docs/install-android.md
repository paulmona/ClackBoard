# Install on Google TV or Android TV

> Tested on an Android phone, not yet on a TV. Menu names vary by model.

Works on Android TV 6.0 and later, including NVIDIA Shield, Chromecast with Google TV, and Google TV Streamer. You need a computer with [adb](https://developer.android.com/tools/releases/platform-tools) on the same network.

1. **Get the APK.** Download `ClackBoard-<version>.apk` from the [latest release](https://github.com/paulmona/ClackBoard/releases/latest), or build it yourself. Building requires JDK 17 and the Android SDK (`ANDROID_HOME` set).
   ```sh
   npm install
   npm run build:android     # writes ClackBoard.apk
   ```
2. **Enable developer options on the TV.** Go to **Settings → System → About** (Shield: **Settings → Device Preferences → About**) and select **Build** (or **Android TV OS build**) seven times.
3. **Turn on debugging over the network.**
   - **Shield and older Android TV:** in **Developer options**, turn on **Network debugging** (or **USB debugging**), then run `adb connect <TV_IP>:5555`.
   - **Google TV (Android 11+):** in **Developer options**, turn on **Wireless debugging**, choose **Pair device with pairing code**, then run `adb pair <TV_IP>:<PAIR_PORT>` with the code shown, followed by `adb connect <TV_IP>:<PORT>`.
4. **Install.** Accept the prompt on the TV the first time.
   ```sh
   adb install -r ClackBoard.apk
   ```

ClackBoard appears in the TV's apps row. To update it, get the new APK and repeat step 4.

Notes:

- Release APKs share one signing key, so each installs over the last. A build of your own is signed with your local debug key; switching between the two requires uninstalling first.
- If you built with a `.env`, the APK contains your Home Assistant token. Do not share it.
