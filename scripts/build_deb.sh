#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

version="$(node -p "require('./package.json').version")"
arch="$(dpkg --print-architecture)"
stage="$(mktemp -d)"
trap 'rm -rf -- "$stage"' EXIT

install -d "$stage/DEBIAN" "$stage/opt/infinance" dist/installer
cp -a dist/INFinance/. "$stage/opt/infinance/"
install -Dm644 installer/infinance.desktop "$stage/usr/share/applications/infinance.desktop"
install -Dm644 installer/infinance.png "$stage/usr/share/pixmaps/infinance.png"
install -Dm644 LICENSE "$stage/usr/share/doc/infinance/copyright"
cat > "$stage/DEBIAN/control" <<EOF
Package: infinance
Version: $version
Architecture: $arch
Maintainer: INformigados
Depends: libc6 (>= 2.39), libasound2t64, libdbus-1-3, libegl1, libfontconfig1, libfreetype6, libglib2.0-0t64, libgl1, libnss3, libx11-6, libx11-xcb1, libxcb-cursor0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1, libxcb-randr0, libxcb-render-util0, libxcb-shape0, libxcb-xfixes0, libxcb-xkb1, libxkbcommon-x11-0, libxkbcommon0, libxcomposite1, libxdamage1, libxext6, libxfixes3, libxrandr2, libxrender1, libxtst6
Section: office
Priority: optional
Description: INFinance — gestão financeira local
 Controle de receitas, despesas, clientes, serviços e relatórios.
EOF
dpkg-deb --root-owner-group --build "$stage" "dist/installer/INFinance-$version-$arch.deb"
