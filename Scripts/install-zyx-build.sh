#!/bin/bash
# Sign the fork's release build with a local Developer ID and install it for
# the current user as "vChewing-zyx.app", next to any official vChewing.app.
#
# Usage: Scripts/install-zyx-build.sh [path/to/vChewing.app]
# Run after `make release`. Set NOTARY_KEY, NOTARY_KEY_ID and NOTARY_ISSUER to notarize. Needs an unlocked login keychain (run it from a
# GUI session, not plain ssh) because codesign reads the signing key.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
SRC_APP="${1:-${SCRIPT_DIR}/Build/Products/Release/vChewing.app}"
BUNDLE_ID="tw.zyx.inputmethod.vChewing"
DEST_DIR="${HOME}/Library/Input Methods"
DEST_APP="${DEST_DIR}/vChewing-zyx.app"
STAGING="$(mktemp -d)"
trap 'rm -rf "${STAGING}"' EXIT

IDENTITY=$(security find-identity -v -p codesigning | awk -F'"' '/Developer ID Application/{print $2; exit}')
[ -n "${IDENTITY}" ] || { echo "No Developer ID Application identity found." >&2; exit 1; }
TEAM_ID=$(security find-certificate -c "${IDENTITY}" -p | openssl x509 -noout -subject -nameopt multiline | awk -F' = ' '/organizationalUnitName/{print $2; exit}')
[ -n "${TEAM_ID}" ] || { echo "Cannot read the Team ID of ${IDENTITY}." >&2; exit 1; }

APP="${STAGING}/vChewing-zyx.app"
cp -R "${SRC_APP}" "${APP}"

/bin/bash "${SCRIPT_DIR}/Scripts/stamp-lexicon-metadata.sh" --path "${APP}" --vendor "${TEAM_ID}" --upgrade-vendor

ENTITLEMENTS="${STAGING}/vChewing.entitlements"
sed -e "s/\$(PRODUCT_BUNDLE_IDENTIFIER)/${BUNDLE_ID}/g" \
    "${SCRIPT_DIR}/Sources/vChewingIME_macOS/Resources/vChewing.entitlements" > "${ENTITLEMENTS}"
for key in com.apple.security.app-sandbox com.apple.security.network.client com.apple.security.files.user-selected.read-write; do
    /usr/libexec/PlistBuddy -c "Add :${key} bool true" "${ENTITLEMENTS}" 2>/dev/null || true
done

codesign --force --deep --sign "${IDENTITY}" --entitlements "${ENTITLEMENTS}" --options runtime --timestamp "${APP}"
codesign --verify --strict --verbose=1 "${APP}"

# Notarize: System Settings hides input methods that Gatekeeper rejects, so an
# unnotarized build never shows up in the "add input source" list.
# Set NOTARY_KEY (path to an App Store Connect .p8), NOTARY_KEY_ID and NOTARY_ISSUER.
if [ -n "${NOTARY_KEY:-}" ]; then
    ditto -c -k --keepParent "${APP}" "${STAGING}/notarize.zip"
    xcrun notarytool submit "${STAGING}/notarize.zip" --key "${NOTARY_KEY}" \
        --key-id "${NOTARY_KEY_ID}" --issuer "${NOTARY_ISSUER}" --wait
    xcrun stapler staple "${APP}"
    spctl -a -vv -t execute "${APP}"
else
    echo "NOTARY_KEY is not set: the build is not notarized and will not appear in System Settings." >&2
fi

# Stop the running copy so IMK picks up the new bundle.
pkill -f "${DEST_APP}/Contents/MacOS/" 2>/dev/null || true
mkdir -p "${DEST_DIR}"
rm -rf "${DEST_APP}"
ditto "${APP}" "${DEST_APP}"
# The input menu caches names and icons; restart it so they refresh.
killall TextInputMenuAgent 2>/dev/null || true
sleep 1
"${DEST_APP}/Contents/MacOS/vChewing" install || true
echo "Installed ${DEST_APP} (team ${TEAM_ID})."
