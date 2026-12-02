#!/usr/bin/env bash
set -eu

repo="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
bin="${CZN_BIN_DIR:-${PREFIX:+$PREFIX/bin}}"
bin="${bin:-$HOME/.local/bin}"
dry=0
case "${1:-}" in
    '') ;;
    --dry-run) dry=1 ;;
    *) printf '%s\n' 'Использование: bash install.sh [--dry-run]' >&2; exit 2 ;;
esac
(( $# <= 1 )) || exit 2
[[ -f "$repo/scripts/czn" ]] || { printf '%s\n' 'scripts/czn отсутствует.' >&2; exit 1; }
if [[ -e "$bin/czn" || -L "$bin/czn" ]]; then
    if [[ ! -f "$bin/czn.repo" || -L "$bin/czn" || -L "$bin/czn.repo" ]]; then
        printf '%s\n' 'В каталоге уже есть чужой czn; перезапись отменена.' >&2
        exit 1
    fi
fi
if [[ -e "$bin/czn.repo" || -L "$bin/czn.repo" ]]; then
    [[ -f "$bin/czn.repo" && ! -L "$bin/czn.repo" ]] || exit 1
    IFS= read -r previous < "$bin/czn.repo" || exit 1
    [[ "$previous" == "$repo" ]] || { printf '%s\n' 'CLI связан с другим репозиторием.' >&2; exit 1; }
fi
if (( dry )); then
    printf 'DRY-RUN: установка CLI в %s из %s\n' "$bin" "$repo"
    exit 0
fi
mkdir -p -- "$bin"
tmp="$(mktemp "$bin/.czn.XXXXXXXX")"
trap 'rm -f -- "$tmp" "${meta:-}"' EXIT
meta="$(mktemp "$bin/.czn-repo.XXXXXXXX")"
bash_path="$(command -v bash)"
[[ "$bash_path" == /* ]] || { printf 'Не найден абсолютный путь Bash.\n' >&2; exit 1; }
{ printf '#!%s\n' "$bash_path"; tail -n +2 "$repo/scripts/czn"; } > "$tmp"
chmod 755 "$tmp"
printf '%s\n' "$repo" > "$meta"
mv -f -- "$meta" "$bin/czn.repo"
mv -f -- "$tmp" "$bin/czn"
printf 'CLI установлен: %s/czn\n' "$bin"
printf '%s\n' 'Игровые файлы не изменены. Для диагностики выполните czn doctor.'
case ":$PATH:" in
    *":$bin:"*) ;;
    *) printf 'Добавьте в PATH каталог %s\n' "$bin" ;;
esac
