#!/bin/sh
# Linux 本机启动。先按 README 建好 backend/.venv，脚本不会自行下载任何东西。
set -eu
cd "$(dirname "$0")/.."
py=backend/.venv/bin/python
if [ ! -x "$py" ]; then
    echo "请按 backend/README.md 准备 Python 3.12 虚拟环境。" >&2
    exit 1
fi
case "${1:-}" in
    check) exec "$py" -E -s -B -X utf8 -m backend.selfcheck ;;
    student-check) exec "$py" -E -s -B -X utf8 -m backend.student.check ;;
    student) exec "$py" -E -s -B -X utf8 -m backend.student.launch ;;
    classroom) shift; exec "$py" -E -s -B -X utf8 -m backend.classroom "$@" ;;
    classroom-check) exec "$py" -E -s -B -X utf8 -m backend.classroom.check ;;
    campus) shift; exec "$py" -E -s -B -X utf8 -m backend.campus "$@" ;;
    campus-check) exec "$py" -E -s -B -X utf8 -m backend.campus.check ;;
    test)  exec "$py" -E -s -B -X utf8 -m pytest -q backend/tests --tb=short ;;
    *)     exec "$py" -E -s -B -X utf8 -m backend "$@" ;;
esac
