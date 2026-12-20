set -eu
umask 077

cd /backups

stamp=$(date -u +%Y%m%d%H%M%S)_$$

case "${1:-}" in
  backup)
    file=cafe_$stamp.dump

    trap 'rm -f "$file.tmp"' EXIT

    pg_dump \
      -U postgres \
      -Fc \
      -d "${APP_DB:-cafe}" \
      -f "$file.tmp"

    pg_restore -l "$file.tmp" >/dev/null

    mv "$file.tmp" "$file"

    echo "$file"
    ;;

  restore)
    case "${2:-}" in
      *[!a-zA-Z0-9_.]*|'')
        exit 2
        ;;
    esac

    test -f "./$2"

    target=restore_$stamp

    createdb \
      -U postgres \
      -O cafe \
      "$target"

    pg_restore \
      -U postgres \
      --role=cafe \
      -O \
      -x \
      -1 \
      -d "$target" \
      "./$2"

    psql \
      -U postgres \
      -d "$target" \
      -X \
      -v ON_ERROR_STOP=1 \
      -c 'SELECT version_num, (SELECT count(*) FROM orders) AS orders FROM alembic_version'

    echo "$target"
    ;;

  *)
    echo "Use backup or restore FILE.dump" >&2
    exit 2
    ;;
esac