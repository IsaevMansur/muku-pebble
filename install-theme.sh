#!/usr/bin/env bash
set -euo pipefail

project_dir=$(dirname -- "$(realpath -- "${BASH_SOURCE[0]}")")
theme_dir="$project_dir/muku_cursors"
icons_dir="/usr/share/icons"
destination="$icons_dir/muku_cursors"

if [[ ! -s "$theme_dir/index.theme" || ! -s "$theme_dir/cursors/default" ]]; then
    printf 'Готовая тема не найдена в %s\n' "$theme_dir" >&2
    exit 1
fi

mkdir -p -- "$icons_dir"

staging_dir=$(mktemp -d -- "$icons_dir/.muku_cursors.XXXXXXXX")
trap 'rm -rf -- "$staging_dir"' EXIT
staged_theme="$staging_dir/muku_cursors"
cp -a --no-preserve=ownership,context -- "$theme_dir" "$staged_theme"

if [[ -d "$destination" || -L "$destination" ]]; then
    mv --exchange --no-copy -T -- "$staged_theme" "$destination"
else
    mv --update=none-fail --no-copy -T -- "$staged_theme" "$destination"
fi

printf 'Тема установлена в %s\n' "$destination"
