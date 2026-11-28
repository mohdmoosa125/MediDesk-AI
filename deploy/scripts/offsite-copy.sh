#!/bin/sh
# Copy the ENCRYPTED backups (backups/offsite/*.dump.gpg) to off-server storage, e.g. a NAS
# share mounted at /mnt/medidesk-offsite or a removable disk. Unencrypted dumps never leave.
#   offsite-copy.sh /mnt/medidesk-offsite
. "$(dirname "$0")/_common.sh"
require_env_file
dest=${1:?usage: offsite-copy.sh <destination folder>}
src=$(env_value MEDIDESK_BACKUP_DIR); src=${src:-./backups}
case "$src" in /*) ;; *) src=$DEPLOY_DIR/${src#./} ;; esac
[ -d "$src/offsite" ] || { echo "No $src/offsite folder (is BACKUP_ENCRYPTION_PASSPHRASE set?)"; exit 1; }
mkdir -p "$dest"
# The backup folder belongs to uid 999 (container user): run with sudo if access is denied.
if command -v rsync >/dev/null 2>&1; then
  rsync -rt --include='*.gpg' --include='*.sha256' --include='*.manifest' --exclude='*' "$src/offsite/" "$dest/"
else
  cp -p "$src"/offsite/*.gpg "$src"/offsite/*.sha256 "$src"/offsite/*.manifest "$dest/"
fi
echo "Copied encrypted backups to $dest:"
ls -lt "$dest" | head -n 6
