set -eu
umask 077
cd "$(dirname "$0")"
export TICKTANGLE_BROWSER="$1"
case "$1" in
webkit) export NODE_PATH="$HOME/.npm/_npx/db89d7302a373f10/node_modules";;
chromium) export NODE_PATH="$HOME/.npm/_npx/e41f203b7505f1fb/node_modules";;
*) exit 2;;
esac
shift
node browser.cjs "$@"
