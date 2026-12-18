#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
umask 022
name=nocturne-ubuntu-widget
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
chmod 0755 "$stage"
install -Dm644 packaging/control "$stage/DEBIAN/control"
install -Dm755 packaging/launcher "$stage/usr/bin/$name"
install -Dm644 packaging/$name.desktop "$stage/usr/share/applications/$name.desktop"
install -Dm644 app/nocturne-drop.svg "$stage/usr/share/icons/hicolor/scalable/apps/$name.svg"
for file in bands.py card.py connection.py i18n.py panel.py settings.py widget.py nocturne-drop.svg nocturne-drop-low.svg nocturne-drop-normal.svg nocturne-drop-high.svg nocturne-drop-very-low.svg nocturne-drop-very-high.svg nocturne-drop-unknown.svg; do
    install -Dm644 "app/$file" "$stage/usr/share/$name/$file"
done
install -Dm644 README.md "$stage/usr/share/doc/$name/README.md"
install -Dm644 README.ru.md "$stage/usr/share/doc/$name/README.ru.md"
if test -f LICENSE; then
    install -Dm644 LICENSE "$stage/usr/share/doc/$name/copyright"
fi
mkdir -p dist
# Reproducibility: fix every staged mtime and let dpkg-deb take the archive
# timestamp from the commit instead of the wall clock.
if source_date=$(git log -1 --format=%ct 2>/dev/null); then
    SOURCE_DATE_EPOCH=$source_date
    export SOURCE_DATE_EPOCH
    find "$stage" -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
fi
dpkg-deb --root-owner-group -Zxz --build "$stage" "dist/$name.deb"
(cd dist && sha256sum "$name.deb" > SHA256SUMS)
