#!/bin/sh
# Runs ON THE DEPLOY HOST (streamed there by .github/workflows/deploy.yml).
# usage: install-units.sh SRC_DIR APP IMAGE
# Installs quadlet units for rootless podman and reloads the user manager.
# Can also be used by hand from a repository checkout:
#   sh deploy/install-units.sh deploy mydaemon ghcr.io/<owner>/mydaemon:latest
set -eu

src="$1"
app="$2"
image="$3"

quadlet_dir="$HOME/.config/containers/systemd"
user_dir="$HOME/.config/systemd/user"
mkdir -p "$quadlet_dir" "$user_dir"

# Pin the unit to the image that was just pulled.
sed "s|^Image=.*|Image=$image|" "$src/$app.container" > "$quadlet_dir/$app.container"
chmod 0644 "$quadlet_dir/$app.container"
install -m 0644 "$src/$app-data.volume" "$quadlet_dir/"
install -m 0644 "$src/$app.timer" "$user_dir/"

export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
systemctl --user daemon-reload
echo "installed $app units (image $image)"
