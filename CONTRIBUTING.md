# Contributing

## Development

```sh
npm run dev                      # rebuild on change
node tools/mock-ha.mjs           # fake Home Assistant on :8123 (INTEGRATION=1 to act like the integration's sensor); type a message + Enter to push it,
                                 # or /timer 90, /pause, /resume, /cancel
# open http://localhost:8123/?ha=http://localhost:8123&token=dev
```

To hear a change to `src/sound.ts` without a TV, render it to a WAV file: `node tools/sound-render.mjs out.wav board 25` renders all modules changing at 25 fps; the scenes are `board`, `word` (one row) and `tick` (one module).

URL parameters override saved settings and `.env` for testing: `ha`, `token`, `entity`, `message`, `demo`, `mute`, `transition`, `speed`, `entrance`, `rows`, `cols`, `close`, `art`.

The dashboard card (`src/card.ts`) builds into `custom_components/clackboard/frontend/`, which is committed because HACS installs straight from the repository. Run `npm run build` and commit the result after changing it or `src/chars.ts`; CI fails if it is out of date.

Checks: `npm run typecheck` for the apps, and `pip install -r tests/requirements.txt && pytest` for the integration. Pull requests need the `web`, `android`, `tvos` and `integration` checks to pass.

To build with your own Home Assistant settings baked in, copy `.env.example` to `.env` and fill it in. `.env` ends up in `dist/app.js`, the APK and the `.wgt`, so never share a build made with it.

## Releases

HACS installs from GitHub releases, so a merge to `main` reaches nobody until it is released. One version covers the integration and every app.

1. Bump it on a branch and merge: `node tools/version.mjs set 0.3.0` (CI fails if the files disagree).
2. Run **Actions > Release > Run workflow**. It drafts release `v0.3.0` with notes from the merged pull requests and the Android APK attached.
3. Edit the notes so they say what changed for users and anything they must do, then publish. Home Assistant shows them in the update dialog.
