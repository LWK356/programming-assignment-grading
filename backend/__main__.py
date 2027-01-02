"""唯一入口。"""

import sys


def main(argv=None):
    from .campus import __main__ as campus

    args = sys.argv[1:] if argv is None else argv
    if args and args[0] in ("teacher", "classroom", "student"):
        raise SystemExit("请在统一登录页使用师生或管理员账号。")
    return campus.main(args[1:] if args[:1] == ["campus"] else args)


if __name__ == "__main__":
    main()
