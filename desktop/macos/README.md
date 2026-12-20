# TickTangle synthetic replay for macOS

Targets macOS 13 or newer on Apple silicon and Intel. Users need no additional runtime. The app runs the browser replay in system WebKit. It excludes the historical viewer, native benchmarks, saved-view database and private market data.

## Local build

Use Python 3.9+ and Apple Command Line Tools from the repository root. Move any existing output aside first. The builder refuses to replace it.

```sh
python3 -B desktop/macos/build.py
python3 -B desktop/macos/test_package.py
```

Extract build/TickTangle-1.0.5-macOS-local.zip and open TickTangle.app on the build Mac. Quit and remove the app to uninstall. Exported files remain where you saved them. The local signature is ad hoc. Do not distribute this ZIP or disable Gatekeeper.

The builder pins the complete synthetic HTML digest. Review any change to the generated content before updating PAGE. The package test checks both architectures, entitlements, application signature, replay stepping and altered resources. The sandbox permits user-selected files and network client access required by WebKit on the test Mac. WebKit uses a nonpersistent store, a remote URL block rule and the bundled content security policy. Local imports may be sensitive. Keep exports private.

## Public release gates

1. On a trusted signing machine run `python3 -B desktop/macos/build.py --identity "$DEVELOPER_ID_APPLICATION"` with the full certificate name. This requests an Apple timestamp. Only use a reviewed source checkout.
2. Review the signed ZIP inventory and verify the extracted signature and entitlements. With explicit authorization submit only the signed synthetic ZIP using Apple notarytool and a Keychain profile. Never include credentials in this repository.
3. After acceptance staple and validate the ticket on the extracted app. Repackage with ditto, extract again and validate Gatekeeper, signature, ticket and replay. Record the final ZIP checksum.
4. Before publication test a quarantined download on clean Intel and Apple silicon Macs, including minimum OS, launch without connectivity, session switching, keyboard navigation, import cancellation, malformed input, export, restart and removal. A successful self-test alone does not qualify distribution.
